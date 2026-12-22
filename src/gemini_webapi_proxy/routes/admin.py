"""Admin endpoints: probe models, hot-reload cookies, multi-account pool CRUD, inspect usage."""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends

from gemini_webapi_proxy.auth import require_api_key_if_configured
from gemini_webapi_proxy.client.pool import (
    delete_account,
    get_client,
    list_accounts,
    patch_account,
    probe_account,
    registry,
    update_cookies,
    upsert_account,
)
from gemini_webapi_proxy.config import get_settings
from gemini_webapi_proxy.routes._errors import error_json, map_api_error
from gemini_webapi_proxy.schemas import (
    PatchAccountRequest,
    UpdateCookiesRequest,
    UpsertAccountRequest,
)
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


@router.get("/accounts")
async def admin_list_accounts():
    """List all configured accounts in the multi-account cookie pool (cookies redacted)."""
    settings = get_settings()
    pool_summary = await list_accounts(settings)
    return {
        "status": "ok",
        "strategy": settings.account_strategy,
        "cooldown_seconds": settings.account_cooldown_seconds,
        "auth_cooldown_seconds": settings.account_auth_cooldown_seconds,
        **pool_summary,
    }


@router.post("/accounts")
async def admin_upsert_account(body: UpsertAccountRequest):
    """Add or update an account in the multi-account cookie pool."""
    settings = get_settings()
    try:
        result = await upsert_account(
            account_id=body.account_id,
            cookies=body.cookies,
            label=body.label,
            auth_user=body.auth_user,
            enabled=body.enabled,
            priority=body.priority,
            proxy=body.proxy,
            validate=body.validate_session,
            persist=body.persist,
            settings=settings,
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


@router.patch("/accounts/{account_id}")
async def admin_patch_account(account_id: str, body: PatchAccountRequest):
    """Toggle enabled, change priority/label/cookies, or reset cooldown for an account."""
    settings = get_settings()
    try:
        result = await patch_account(
            account_id,
            label=body.label,
            cookies=body.cookies,
            auth_user=body.auth_user,
            enabled=body.enabled,
            priority=body.priority,
            proxy=body.proxy,
            reset_cooldown=body.reset_cooldown,
            validate=body.validate_session,
            persist=body.persist,
            settings=settings,
        )
        return {
            "status": "ok",
            "updated_at": int(time.time()),
            **result,
        }
    except KeyError as exc:
        return error_json(str(exc), 404)
    except ValueError as exc:
        return error_json(str(exc), 400)
    except Exception as exc:
        return await map_api_error(exc, settings)


@router.delete("/accounts/{account_id}")
async def admin_delete_account(account_id: str):
    """Remove an account from the pool and close its active client."""
    settings = get_settings()
    try:
        result = await delete_account(account_id, persist=True, settings=settings)
        return {
            "status": "ok",
            "updated_at": int(time.time()),
            **result,
        }
    except KeyError as exc:
        return error_json(str(exc), 404)
    except Exception as exc:
        return await map_api_error(exc, settings)


@router.post("/accounts/{account_id}/probe")
async def admin_probe_account(account_id: str):
    """Re-initialize and verify one specific account slot."""
    settings = get_settings()
    try:
        result = await probe_account(account_id, settings=settings)
        return {
            "status": "ok" if result.get("ok") else "error",
            "checked_at": int(time.time()),
            **result,
        }
    except KeyError as exc:
        return error_json(str(exc), 404)
    except Exception as exc:
        return await map_api_error(exc, settings)


@router.get("/usage")
async def admin_usage():
    """Return upstream Gemini account status, usage info, active models, and pool summary."""
    settings = get_settings()
    try:
        pool_summary = await list_accounts(settings)
        client = await get_client(settings)
        usage = client.usage_info
        if usage is None:
            try:
                usage = await client.fetch_usage_info()
            except Exception:
                usage = None
        status = client.account_status
        status_name = getattr(status, "name", str(status))
        # In multi-account mode, refresh pool summary after get_client so slot status is current
        if pool_summary["total_accounts"] > 0:
            pool_summary = await list_accounts(settings)
        return {
            "status": "ok",
            "account_status": status_name,
            "abuse_status": client.abuse_status,
            "usage_info": usage,
            "extra_quota": client.extra_quota,
            "models": [m.name for m in client.list_models()],
            "pool": pool_summary,
        }
    except Exception as exc:
        return await map_api_error(exc, settings)
