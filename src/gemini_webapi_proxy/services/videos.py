"""Video generation service (Veo via Gemini Web ``tool="video"``)."""

from __future__ import annotations

import asyncio
import logging
import mimetypes
import re
import time
from pathlib import Path
from typing import Any

from gemini_webapi_proxy.client.pool import registry
from gemini_webapi_proxy.client.registry import parse_virtual_tool_model
from gemini_webapi_proxy.config import Settings
from gemini_webapi_proxy.schemas import VideoJobResponse
from gemini_webapi_proxy.services.jobs import (
    MediaJob,
    _is_incomplete_process_session_error,
    execute_with_failover,
    job_store,
    recover_async_generation,
    snapshot_chat_ids,
)
from gemini_webapi_proxy.utils.media import (
    cleanup_reference_images,
    download_gemini_media_with_polling,
    materialize_reference_images,
    normalize_image_field,
)

logger = logging.getLogger(__name__)


def resolve_video_aspect_ratio(size: str | None, aspect_ratio: str | None) -> str:
    """Resolve OpenAI ``size`` or explicit ``aspect_ratio`` to ``16:9`` or ``9:16``."""
    if aspect_ratio in {"16:9", "9:16"}:
        return aspect_ratio
    if size:
        cleaned = size.strip()
        if cleaned in {"16:9", "9:16"}:
            return cleaned
        m = re.fullmatch(r"(\d+)\s*[xX*:]\s*(\d+)", cleaned)
        if m:
            w, h = int(m.group(1)), int(m.group(2))
            if w > 0 and h > 0:
                return "9:16" if h > w else "16:9"
    return "16:9"


def job_to_video_response(job: MediaJob) -> VideoJobResponse:
    video_path = job.files.get("video")
    thumb_path = job.files.get("thumbnail")
    mime_type: str | None = None
    file_size: int | None = None
    if video_path and video_path.exists():
        file_size = video_path.stat().st_size
        guessed, _ = mimetypes.guess_type(str(video_path))
        mime_type = guessed or ("image/gif" if job.params.get("format") == "gif" else "video/mp4")
    return VideoJobResponse(
        id=job.id,
        status=job.status,  # type: ignore[arg-type]
        created_at=job.created_at,
        completed_at=job.completed_at,
        model=job.model,
        prompt=job.prompt,
        aspect_ratio=str(job.params.get("aspect_ratio", "16:9")),
        format=str(job.params.get("format", "video")),
        progress=job.progress,
        text=job.text,
        content_url=(f"/openai/v1/videos/{job.id}/content" if video_path else None),
        thumbnail_url=(
            f"/openai/v1/videos/{job.id}/content?variant=thumbnail" if thumb_path else None
        ),
        file_size_bytes=file_size,
        mime_type=mime_type,
        error=job.error,
    )


async def _run_video_job(
    job: MediaJob,
    settings: Settings,
    *,
    ref_paths: list[Path],
    timeout: float,
) -> None:
    job.status = "in_progress"
    job.progress = 15
    aspect_ratio = str(job.params.get("aspect_ratio", "16:9"))
    output_format = str(job.params.get("format", "video"))
    video_options = {"aspect_ratio": aspect_ratio, "format": output_format}
    base_model, _ = parse_virtual_tool_model(job.model)

    async def _execute_one(client: Any) -> tuple[Any, Any]:
        resolved = registry.resolve_id(base_model)
        runtime = registry.resolve_runtime(resolved)
        known_cids = snapshot_chat_ids(client)
        start_chat = getattr(client, "start_chat", None)
        chat_session = start_chat(model=runtime) if callable(start_chat) else None
        gen_kwargs: dict[str, Any] = {
            "files": ref_paths or None,
            "model": runtime,
            "tool": "video",
            "video_options": video_options,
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
                "video job %s processSession ended early; switching to server-side chat polling",
                job.id,
            )
            recovered = await recover_async_generation(
                client,
                known_cids,
                chat=chat_session,
                timeout=timeout,
                poll_interval=6.0,
                on_poll=lambda cid, pct: _update_video_progress(job, cid, pct),
            )
            if recovered is None:
                raise
            output = recovered

        videos = list(getattr(output, "videos", None) or [])
        if not videos:
            # Some GIF outputs may arrive in output.images
            images = list(getattr(output, "images", None) or [])
            if output_format == "gif" and images:
                return client, output
            text = (getattr(output, "text", "") or "").strip()
            raise RuntimeError(text or "Gemini returned no generated video")
        return client, output

    try:
        client, output = await execute_with_failover(
            settings,
            _execute_one,
            operation="video",
        )
        job.progress = 70
        job.text = (getattr(output, "text", "") or "").strip() or None
        dest_dir = job.artifact_dir or (settings.artifacts_dir / job.id)
        dest_dir.mkdir(parents=True, exist_ok=True)
        job.artifact_dir = dest_dir

        videos = list(getattr(output, "videos", None) or [])
        if videos:
            v = videos[0]
            default_ext = ".gif" if output_format == "gif" else ".mp4"
            video_path = await download_gemini_media_with_polling(
                v.url,
                dest_dir,
                "video",
                client=client,
                proxy=settings.http_proxy,
                default_ext=default_ext,
                timeout=max(60.0, timeout / 2),
            )
            job.files["video"] = video_path
            thumb_url = getattr(v, "thumbnail", None)
            if thumb_url:
                try:
                    thumb_path = await download_gemini_media_with_polling(
                        thumb_url,
                        dest_dir,
                        "thumbnail",
                        client=client,
                        proxy=settings.http_proxy,
                        default_ext=".jpg",
                        timeout=60.0,
                        poll_interval=3.0,
                    )
                    job.files["thumbnail"] = thumb_path
                except Exception as exc:
                    logger.warning("video thumbnail download skipped for %s: %s", job.id, exc)
        else:
            # Fallback for gif delivered via output.images
            img = output.images[0]
            gif_path = await download_gemini_media_with_polling(
                img.url,
                dest_dir,
                "video",
                client=client,
                proxy=settings.http_proxy,
                default_ext=".gif",
                timeout=120.0,
            )
            job.files["video"] = gif_path

        job.progress = 100
        job.status = "completed"
        job.completed_at = int(time.time())
    except Exception as exc:
        logger.warning("video job %s failed: %s", job.id, exc)
        job.status = "failed"
        job.completed_at = int(time.time())
        job.error = {"message": str(exc), "type": type(exc).__name__}
    finally:
        cleanup_reference_images(ref_paths)


def _update_video_progress(job: MediaJob, cid: str, pct: int) -> None:
    job.data["cid"] = cid
    job.progress = max(job.progress, pct)


async def create_video_job(
    settings: Settings,
    *,
    prompt: str,
    model: str = "gemini-veo",
    aspect_ratio: str | None = None,
    size: str | None = None,
    output_format: str = "video",
    reference_images: list[str] | str | None = None,
    uploaded_ref_paths: list[Path] | None = None,
    wait: bool = False,
    timeout: float | None = None,
) -> VideoJobResponse:
    job_store.prune_expired(settings.job_ttl_seconds)
    resolved_ar = resolve_video_aspect_ratio(size, aspect_ratio)
    fmt = "gif" if output_format == "gif" else "video"
    eff_timeout = timeout or settings.video_timeout

    ref_paths: list[Path] = list(uploaded_ref_paths or [])
    refs = normalize_image_field(reference_images)
    if refs:
        ref_paths.extend(await materialize_reference_images(refs, proxy=settings.http_proxy))

    job = job_store.create(
        kind="video",
        prefix="video",
        model=model,
        prompt=prompt,
        params={"aspect_ratio": resolved_ar, "format": fmt},
        artifacts_root=settings.artifacts_dir,
    )
    task = asyncio.create_task(
        _run_video_job(job, settings, ref_paths=ref_paths, timeout=eff_timeout)
    )
    job.task = task

    if wait:
        await task

    return job_to_video_response(job)


def get_video_job(video_id: str) -> MediaJob | None:
    return job_store.get(video_id, kind="video")


def list_video_jobs() -> list[VideoJobResponse]:
    return [job_to_video_response(j) for j in job_store.list(kind="video")]


def delete_video_job(video_id: str) -> bool:
    return job_store.delete(video_id, kind="video")
