"""Image generation & editing routes.

Endpoints:
  * ``POST /openai/v1/images/generations`` — text-to-image, reference images, GIF
  * ``POST /openai/v1/images/edits`` — OpenAI-compatible multipart/JSON image editing
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from gemini_webapi_proxy.auth import require_api_key_if_configured
from gemini_webapi_proxy.config import get_settings
from gemini_webapi_proxy.routes._errors import error_json, map_api_error
from gemini_webapi_proxy.schemas import ImageGenerationRequest, ImageGenerationResponse
from gemini_webapi_proxy.services.chat import create_image_generation
from gemini_webapi_proxy.utils.media import materialize_uploaded_bytes, normalize_image_field

router = APIRouter(
    prefix="/openai/v1",
    tags=["images"],
    dependencies=[Depends(require_api_key_if_configured)],
)


@router.post("/images/generations", response_model=ImageGenerationResponse)
async def image_generations(body: ImageGenerationRequest):
    settings = get_settings()
    refs = normalize_image_field(body.image)
    if not refs and body.extra_body:
        refs = normalize_image_field(body.extra_body.get("image"))
    aspect_ratio = body.aspect_ratio
    if not aspect_ratio and body.extra_body:
        raw_ar = body.extra_body.get("aspect_ratio")
        if isinstance(raw_ar, str) and raw_ar.strip():
            aspect_ratio = raw_ar.strip()
    output_format = body.output_format
    if not output_format and body.extra_body:
        raw_fmt = body.extra_body.get("output_format") or body.extra_body.get("format")
        if isinstance(raw_fmt, str) and raw_fmt.strip().lower() in {"image", "gif"}:
            output_format = raw_fmt.strip().lower()  # type: ignore[assignment]
    try:
        return await create_image_generation(
            settings,
            model=body.model,
            prompt=body.prompt,
            n=body.n,
            size=body.size,
            response_format=body.response_format,
            aspect_ratio=aspect_ratio,
            output_format=output_format,
            reference_images=refs or None,
        )
    except TimeoutError:
        return error_json("Image generation timed out", 504)
    except Exception as exc:
        return await map_api_error(exc, settings)


@router.post("/images/edits", response_model=ImageGenerationResponse)
async def image_edits(request: Request):
    """OpenAI-compatible image edit / image-to-image endpoint (multipart or JSON)."""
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
            model = str(form.get("model") or "gemini-2.5-flash-image").strip()
            n_raw = form.get("n")
            n = max(1, int(str(n_raw))) if n_raw else 1
            size = str(form.get("size") or "").strip() or None
            aspect_ratio = str(form.get("aspect_ratio") or "").strip() or None
            output_format = (
                str(form.get("output_format") or form.get("format") or "").strip().lower() or None
            )
            response_format = str(form.get("response_format") or "b64_json").strip()

            uploaded: list[tuple[str | None, str | None, bytes]] = []
            for key in ("image", "image[]", "mask", "file"):
                for item in form.getlist(key):
                    if hasattr(item, "read"):
                        raw = await item.read()
                        if raw:
                            uploaded.append(
                                (
                                    getattr(item, "filename", None),
                                    getattr(item, "content_type", None),
                                    raw,
                                )
                            )
            if not uploaded:
                return error_json(
                    "Missing required image file upload for /images/edits",
                    400,
                    error_type="invalid_request_error",
                )
            uploaded_paths = materialize_uploaded_bytes(uploaded)
            return await create_image_generation(
                settings,
                model=model,
                prompt=prompt,
                n=n,
                size=size,
                response_format=response_format,
                aspect_ratio=aspect_ratio,
                output_format=output_format,
                uploaded_ref_paths=uploaded_paths,
            )

        body = ImageGenerationRequest.model_validate(await request.json())
        refs = normalize_image_field(body.image)
        if not refs and body.extra_body:
            refs = normalize_image_field(body.extra_body.get("image"))
        if not refs:
            return error_json(
                "Missing required field: image (URL or data URL)",
                400,
                error_type="invalid_request_error",
            )
        return await create_image_generation(
            settings,
            model=body.model,
            prompt=body.prompt,
            n=body.n,
            size=body.size,
            response_format=body.response_format,
            aspect_ratio=body.aspect_ratio,
            output_format=body.output_format,
            reference_images=refs,
        )
    except TimeoutError:
        return error_json("Image edit timed out", 504)
    except ValueError as exc:
        return error_json(str(exc), 400, error_type="invalid_request_error")
    except Exception as exc:
        return await map_api_error(exc, settings)
