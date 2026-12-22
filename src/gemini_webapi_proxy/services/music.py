"""Music generation service (Lyria via Gemini Web ``tool="music"``)."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from gemini_webapi_proxy.client.pool import registry
from gemini_webapi_proxy.client.registry import parse_virtual_tool_model
from gemini_webapi_proxy.config import Settings
from gemini_webapi_proxy.schemas import MusicJobResponse
from gemini_webapi_proxy.services.jobs import (
    MediaJob,
    _is_incomplete_process_session_error,
    execute_with_failover,
    job_store,
    recover_async_generation,
    snapshot_chat_ids,
)
from gemini_webapi_proxy.utils.media import download_gemini_media_with_polling

logger = logging.getLogger(__name__)

VALID_GENRES: frozenset[str] = frozenset(
    {
        "pop",
        "hip_hop",
        "rock",
        "kpop",
        "latin",
        "electronic",
        "rnb",
        "country",
        "afrobeat",
        "reggae",
        "jazz_blues",
        "classical",
        "folk",
        "lofi",
        "acoustic",
        "cinematic",
        "ambient",
    }
)


def job_to_music_response(job: MediaJob) -> MusicJobResponse:
    audio_path = job.files.get("audio")
    video_path = job.files.get("video")
    thumb_path = job.files.get("thumbnail")
    return MusicJobResponse(
        id=job.id,
        status=job.status,  # type: ignore[arg-type]
        created_at=job.created_at,
        completed_at=job.completed_at,
        model=job.model,
        prompt=job.prompt,
        options=dict(job.params.get("music_options") or {}),
        progress=job.progress,
        text=job.text,
        audio_url=(
            f"/openai/v1/audio/music/{job.id}/content?variant=audio" if audio_path else None
        ),
        video_url=(
            f"/openai/v1/audio/music/{job.id}/content?variant=video" if video_path else None
        ),
        thumbnail_url=(
            f"/openai/v1/audio/music/{job.id}/content?variant=thumbnail" if thumb_path else None
        ),
        audio_size_bytes=(
            audio_path.stat().st_size if audio_path and audio_path.exists() else None
        ),
        video_size_bytes=(
            video_path.stat().st_size if video_path and video_path.exists() else None
        ),
        error=job.error,
    )


async def _run_music_job(
    job: MediaJob,
    settings: Settings,
    *,
    timeout: float,
) -> None:
    job.status = "in_progress"
    job.progress = 15
    music_options: dict[str, Any] = dict(job.params.get("music_options") or {})
    download_type = str(job.params.get("download_type", "both"))
    base_model, _ = parse_virtual_tool_model(job.model)

    async def _execute_one(client: Any) -> tuple[Any, Any]:
        resolved = registry.resolve_id(base_model)
        runtime = registry.resolve_runtime(resolved)
        known_cids = snapshot_chat_ids(client)
        start_chat = getattr(client, "start_chat", None)
        chat_session = start_chat(model=runtime) if callable(start_chat) else None
        gen_kwargs: dict[str, Any] = {
            "model": runtime,
            "tool": "music",
            "music_options": music_options or None,
        }
        if chat_session is not None:
            gen_kwargs["chat"] = chat_session
        try:
            output: Any = await asyncio.wait_for(
                client.generate_content(job.prompt, **gen_kwargs),
                timeout=timeout,
            )
        except Exception as exc:
            if not _is_incomplete_process_session_error(exc):
                raise
            logger.info(
                "music job %s processSession ended early; switching to server-side chat polling",
                job.id,
            )
            recovered = await recover_async_generation(
                client,
                known_cids,
                chat=chat_session,
                timeout=timeout,
                poll_interval=6.0,
                on_poll=lambda cid, pct: _update_music_progress(job, cid, pct),
            )
            if recovered is None:
                raise
            output = recovered

        media_list = list(getattr(output, "media", None) or [])
        video_list = list(getattr(output, "videos", None) or [])
        if not media_list and not video_list:
            text = (getattr(output, "text", "") or "").strip()
            raise RuntimeError(text or "Gemini returned no generated music")
        return client, output

    try:
        client, output = await execute_with_failover(
            settings,
            _execute_one,
            operation="music",
        )
        job.progress = 65
        job.text = (getattr(output, "text", "") or "").strip() or None
        dest_dir = job.artifact_dir or (settings.artifacts_dir / job.id)
        dest_dir.mkdir(parents=True, exist_ok=True)
        job.artifact_dir = dest_dir

        media_list = list(getattr(output, "media", None) or [])
        video_list = list(getattr(output, "videos", None) or [])
        item = media_list[0] if media_list else video_list[0]

        mp3_url = getattr(item, "mp3_url", "") or ""
        mp4_url = getattr(item, "url", "") or ""
        thumb_url = getattr(item, "mp3_thumbnail", "") or getattr(item, "thumbnail", "") or ""

        dl_tasks: list[tuple[str, Any]] = []
        if download_type in {"audio", "both"} and mp3_url:
            dl_tasks.append(
                (
                    "audio",
                    download_gemini_media_with_polling(
                        mp3_url,
                        dest_dir,
                        "track",
                        client=client,
                        proxy=settings.http_proxy,
                        default_ext=".mp3",
                        timeout=max(60.0, timeout / 2),
                    ),
                )
            )
        if download_type in {"video", "both"} and mp4_url:
            dl_tasks.append(
                (
                    "video",
                    download_gemini_media_with_polling(
                        mp4_url,
                        dest_dir,
                        "music_video",
                        client=client,
                        proxy=settings.http_proxy,
                        default_ext=".mp4",
                        timeout=max(60.0, timeout / 2),
                    ),
                )
            )
        # If caller asked for audio only and upstream only returned mp4, grab mp4 as fallback
        if not dl_tasks and mp4_url:
            dl_tasks.append(
                (
                    "video",
                    download_gemini_media_with_polling(
                        mp4_url,
                        dest_dir,
                        "music_video",
                        client=client,
                        proxy=settings.http_proxy,
                        default_ext=".mp4",
                        timeout=max(60.0, timeout / 2),
                    ),
                )
            )

        results = await asyncio.gather(*(coro for _, coro in dl_tasks))
        for (key, _), path in zip(dl_tasks, results, strict=True):
            job.files[key] = path

        if thumb_url:
            try:
                job.files["thumbnail"] = await download_gemini_media_with_polling(
                    thumb_url,
                    dest_dir,
                    "cover",
                    client=client,
                    proxy=settings.http_proxy,
                    default_ext=".jpg",
                    timeout=60.0,
                    poll_interval=3.0,
                )
            except Exception as exc:
                logger.warning("music thumbnail download skipped for %s: %s", job.id, exc)

        job.progress = 100
        job.status = "completed"
        job.completed_at = int(time.time())
    except Exception as exc:
        logger.warning("music job %s failed: %s", job.id, exc)
        job.status = "failed"
        job.completed_at = int(time.time())
        job.error = {"message": str(exc), "type": type(exc).__name__}


def _update_music_progress(job: MediaJob, cid: str, pct: int) -> None:
    job.data["cid"] = cid
    job.progress = max(job.progress, pct)


async def create_music_job(
    settings: Settings,
    *,
    prompt: str,
    model: str = "gemini-lyria",
    duration: str | None = None,
    vocals: str | None = None,
    genre: str | None = None,
    download_type: str = "both",
    wait: bool = False,
    timeout: float | None = None,
) -> MusicJobResponse:
    job_store.prune_expired(settings.job_ttl_seconds)
    music_options: dict[str, Any] = {}
    if duration:
        music_options["duration"] = duration
    if vocals:
        music_options["vocals"] = vocals
    if genre:
        cleaned_genre = genre.strip().lower().replace("-", "_").replace(" ", "_")
        if cleaned_genre not in VALID_GENRES:
            raise ValueError(
                f"Unsupported music genre {genre!r}; allowed: {', '.join(sorted(VALID_GENRES))}"
            )
        music_options["genre"] = cleaned_genre

    eff_timeout = timeout or settings.music_timeout
    job = job_store.create(
        kind="music",
        prefix="music",
        model=model,
        prompt=prompt,
        params={"music_options": music_options, "download_type": download_type},
        artifacts_root=settings.artifacts_dir,
    )
    task = asyncio.create_task(_run_music_job(job, settings, timeout=eff_timeout))
    job.task = task

    if wait:
        await task

    return job_to_music_response(job)


def get_music_job(job_id: str) -> MediaJob | None:
    return job_store.get(job_id, kind="music")


def list_music_jobs() -> list[MusicJobResponse]:
    return [job_to_music_response(j) for j in job_store.list(kind="music")]


def delete_music_job(job_id: str) -> bool:
    return job_store.delete(job_id, kind="music")
