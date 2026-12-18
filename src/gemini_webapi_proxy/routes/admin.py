"""Admin endpoints: probe models, hot-reload cookies, inspect usage/quota."""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends

from gemini_webapi_proxy.auth import require_api_key_if_configured
from gemini_webapi_proxy.client.pool import get_client, registry, update_cookies
from gemini_webapi_proxy.config import get_settings
from gemini_webapi_proxy.routes._errors import error_json, map_api_error
from gemini_webapi_proxy.schemas import UpdateCookiesRequest
from gemini_webapi_proxy.services.probe import probe_all_models

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_api_key_if_configured)],
)


@router.post("/probe-models")
async def admin_probe_models():
    settings = get_settings()
    await probe_all_models(settings)
    overrides = set(settings.image_model_overrides or [])
    return {
        "status": "ok",
        "models": registry.list_openai_models(image_overrides=overrides),
        "updated_at": int(time.time()),
    }


@router.post("/cookies")
async def admin_update_cookies(body: UpdateCookiesRequest):
    """Hot-reload Gemini cookies without restarting the proxy."""
    settings = get_settings()
    try:
        result = await update_cookies(
            body.cookies,
            settings=settings,
            auth_user=body.auth_user,
            persist=body.persist,
        )
        return {
            "status": "ok",
            "updated_at": int(time.time()),
            **result,
        }
    except ValueError as exc:
        return error_json(str(exc), 400)
    except Exception as exc:
        return await map_api_error(exc, settings)


@router.get("/usage")
async def admin_usage():
    """Return upstream Gemini account status, usage info, and active models."""
    settings = get_settings()
    try:
        client = await get_client(settings)
        usage = client.usage_info
        if usage is None:
            try:
                usage = await client.fetch_usage_info()
            except Exception:
                usage = None
        status = client.account_status
        return {
            "status": "ok",
            "account_status": getattr(status, "name", str(status)),
            "abuse_status": client.abuse_status,
            "usage_info": usage,
            "extra_quota": client.extra_quota,
            "models": [m.name for m in client.list_models()],
        }
    except Exception as exc:
        return await map_api_error(exc, settings)
