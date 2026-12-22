"""Music generation routes (Lyria via Gemini Web).

Endpoints:
  * ``POST /openai/v1/audio/music`` (alias ``POST /openai/v1/music/generations``)
  * ``GET /openai/v1/audio/music``
  * ``GET /openai/v1/audio/music/{job_id}``
  * ``GET /openai/v1/audio/music/{job_id}/content`` (``?variant=audio|video|thumbnail``)
  * ``DELETE /openai/v1/audio/music/{job_id}``
"""

from __future__ import annotations

import mimetypes
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse

from gemini_webapi_proxy.auth import require_api_key_if_configured
from gemini_webapi_proxy.config import get_settings
from gemini_webapi_proxy.routes._errors import error_json, map_api_error
from gemini_webapi_proxy.schemas import MusicCreateRequest, MusicJobResponse, MusicListResponse
from gemini_webapi_proxy.services.music import (
    create_music_job,
    delete_music_job,
    get_music_job,
    job_to_music_response,
    list_music_jobs,
)

router = APIRouter(
    prefix="/openai/v1",
    tags=["music"],
    dependencies=[Depends(require_api_key_if_configured)],
)


async def _create_music_impl(body: MusicCreateRequest):
    settings = get_settings()
    try:
        return await create_music_job(
            settings,
            prompt=body.prompt,
            model=body.model,
            duration=body.duration,
            vocals=body.vocals,
            genre=body.genre,
            download_type=body.download_type,
            wait=body.wait,
            timeout=body.timeout,
        )
    except ValueError as exc:
        return error_json(str(exc), 400, error_type="invalid_request_error")
    except Exception as exc:
        return await map_api_error(exc, settings)


@router.post("/audio/music", response_model=MusicJobResponse)
async def create_music(body: MusicCreateRequest):
    return await _create_music_impl(body)


@router.post("/music/generations", response_model=MusicJobResponse)
async def create_music_alias(body: MusicCreateRequest):
    return await _create_music_impl(body)


@router.get("/audio/music", response_model=MusicListResponse)
async def list_music() -> MusicListResponse:
    return MusicListResponse(data=list_music_jobs())


@router.get("/audio/music/{job_id}", response_model=MusicJobResponse)
async def retrieve_music(job_id: str):
    job = get_music_job(job_id)
    if job is None:
        return error_json(f"Music job '{job_id}' not found", 404, error_type="not_found_error")
    return job_to_music_response(job)


@router.get("/audio/music/{job_id}/content")
async def download_music_content(
    job_id: str,
    variant: Literal["audio", "video", "thumbnail"] = Query(default="audio"),
):
    job = get_music_job(job_id)
    if job is None:
        return error_json(f"Music job '{job_id}' not found", 404, error_type="not_found_error")
    if job.status in {"queued", "in_progress"}:
        return error_json(
            f"Music job '{job_id}' is still {job.status} (progress={job.progress}%)",
            409,
            error_type="job_not_ready",
        )
    if job.status == "failed":
        msg = (job.error or {}).get("message", "Music generation failed")
        return error_json(msg, 500)

    path = job.files.get(variant)
    # Fallback: if audio requested but only video/mp4 is present, serve video
    if path is None and variant == "audio":
        path = job.files.get("video")
    if path is None or not path.exists():
        return error_json(
            f"Variant '{variant}' not available for music job '{job_id}'",
            404,
            error_type="not_found_error",
        )
    media_type, _ = mimetypes.guess_type(str(path))
    if not media_type:
        media_type = (
            "image/jpeg"
            if variant == "thumbnail"
            else ("audio/mpeg" if path.suffix == ".mp3" else "video/mp4")
        )
    return FileResponse(
        path=path,
        media_type=media_type,
        filename=f"{job_id}{path.suffix}",
    )


@router.delete("/audio/music/{job_id}")
async def remove_music(job_id: str):
    deleted = delete_music_job(job_id)
    if not deleted:
        return error_json(f"Music job '{job_id}' not found", 404, error_type="not_found_error")
    return {"id": job_id, "object": "music.deleted", "deleted": True}
