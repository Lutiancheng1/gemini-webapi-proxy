"""OpenAI Videos API compatible routes (Veo text-to-video & image-to-video).

Endpoints:
  * ``POST /openai/v1/videos`` (JSON or multipart/form-data)
  * ``GET /openai/v1/videos``
  * ``GET /openai/v1/videos/{video_id}``
  * ``GET /openai/v1/videos/{video_id}/content`` (``?variant=video|thumbnail``)
  * ``DELETE /openai/v1/videos/{video_id}``
"""

from __future__ import annotations

import mimetypes
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse

from gemini_webapi_proxy.auth import require_api_key_if_configured
from gemini_webapi_proxy.config import get_settings
from gemini_webapi_proxy.routes._errors import error_json, map_api_error
from gemini_webapi_proxy.schemas import VideoCreateRequest, VideoJobResponse, VideoListResponse
from gemini_webapi_proxy.services.videos import (
    create_video_job,
    delete_video_job,
    get_video_job,
    job_to_video_response,
    list_video_jobs,
)
from gemini_webapi_proxy.utils.media import materialize_uploaded_bytes

router = APIRouter(
    prefix="/openai/v1",
    tags=["videos"],
    dependencies=[Depends(require_api_key_if_configured)],
)


def _as_bool(raw: object, default: bool = False) -> bool:
    if raw is None:
        return default
    if isinstance(raw, bool):
        return raw
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


@router.post("/videos", response_model=VideoJobResponse)
async def create_video(request: Request):
    settings = get_settings()
    content_type = (request.headers.get("content-type") or "").lower()
    try:
        if "multipart/form-data" in content_type:
            form = await request.form()
            prompt = str(form.get("prompt") or "").strip()
            if not prompt:
                return error_json(
                    "Missing required field: prompt", 400, error_type="invalid_request_error"
                )
            model = str(form.get("model") or "gemini-veo").strip() or "gemini-veo"
            aspect_ratio_raw = str(form.get("aspect_ratio") or "").strip() or None
            size_raw = str(form.get("size") or "").strip() or None
            fmt_raw = str(form.get("format") or form.get("output_format") or "video").strip()
            wait = _as_bool(form.get("wait"), default=False)
            timeout_raw = form.get("timeout")
            timeout = float(str(timeout_raw)) if timeout_raw else None

            uploaded: list[tuple[str | None, str | None, bytes]] = []
            for key in ("input_reference", "image", "file"):
                for item in form.getlist(key):
                    if hasattr(item, "read"):
                        data = await item.read()
                        if data:
                            uploaded.append(
                                (
                                    getattr(item, "filename", None),
                                    getattr(item, "content_type", None),
                                    data,
                                )
                            )
            uploaded_paths = materialize_uploaded_bytes(uploaded)
            return await create_video_job(
                settings,
                prompt=prompt,
                model=model,
                aspect_ratio=aspect_ratio_raw,
                size=size_raw,
                output_format=fmt_raw,
                uploaded_ref_paths=uploaded_paths or None,
                wait=wait,
                timeout=timeout,
            )

        body = VideoCreateRequest.model_validate(await request.json())
        return await create_video_job(
            settings,
            prompt=body.prompt,
            model=body.model,
            aspect_ratio=body.aspect_ratio,
            size=body.size,
            output_format=body.output_format,
            reference_images=body.image,
            wait=body.wait,
            timeout=body.timeout,
        )
    except ValueError as exc:
        return error_json(str(exc), 400, error_type="invalid_request_error")
    except Exception as exc:
        return await map_api_error(exc, settings)


@router.get("/videos", response_model=VideoListResponse)
async def list_videos() -> VideoListResponse:
    return VideoListResponse(data=list_video_jobs())


@router.get("/videos/{video_id}", response_model=VideoJobResponse)
async def retrieve_video(video_id: str):
    job = get_video_job(video_id)
    if job is None:
        return error_json(f"Video job '{video_id}' not found", 404, error_type="not_found_error")
    return job_to_video_response(job)


@router.get("/videos/{video_id}/content")
async def download_video_content(
    video_id: str,
    variant: Literal["video", "thumbnail"] = Query(default="video"),
):
    job = get_video_job(video_id)
    if job is None:
        return error_json(f"Video job '{video_id}' not found", 404, error_type="not_found_error")
    if job.status in {"queued", "in_progress"}:
        return error_json(
            f"Video job '{video_id}' is still {job.status} (progress={job.progress}%)",
            409,
            error_type="job_not_ready",
        )
    if job.status == "failed":
        msg = (job.error or {}).get("message", "Video generation failed")
        return error_json(msg, 500)

    path = job.files.get(variant)
    if path is None or not path.exists():
        return error_json(
            f"Variant '{variant}' not available for video job '{video_id}'",
            404,
            error_type="not_found_error",
        )
    media_type, _ = mimetypes.guess_type(str(path))
    if not media_type:
        media_type = "image/jpeg" if variant == "thumbnail" else "video/mp4"
    return FileResponse(
        path=path,
        media_type=media_type,
        filename=f"{video_id}{path.suffix}",
    )


@router.delete("/videos/{video_id}")
async def remove_video(video_id: str):
    deleted = delete_video_job(video_id)
    if not deleted:
        return error_json(f"Video job '{video_id}' not found", 404, error_type="not_found_error")
    return {"id": video_id, "object": "video.deleted", "deleted": True}
