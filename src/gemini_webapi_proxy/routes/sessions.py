"""Server-side Gemini Chats and Skills (Gems) management routes.

Endpoints:
  * ``GET /openai/v1/chats`` — list Gemini web chats
  * ``GET /openai/v1/chats/{cid}`` — read turns of a Gemini chat
  * ``DELETE /openai/v1/chats/{cid}`` — delete a Gemini chat
  * ``GET /openai/v1/skills`` — list Gemini Skills (Gems)
  * ``POST /openai/v1/skills`` — create a Gemini Skill
  * ``PATCH /openai/v1/skills/{skill_id}`` — update / toggle a Skill
  * ``DELETE /openai/v1/skills/{skill_id}`` — delete a Skill
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from gemini_webapi_proxy.auth import require_api_key_if_configured
from gemini_webapi_proxy.config import get_settings
from gemini_webapi_proxy.routes._errors import error_json, map_api_error
from gemini_webapi_proxy.schemas import SkillCreateRequest, SkillUpdateRequest
from gemini_webapi_proxy.services.jobs import execute_with_failover
from gemini_webapi_proxy.services.research import serialize_citations

router = APIRouter(
    prefix="/openai/v1",
    tags=["sessions"],
    dependencies=[Depends(require_api_key_if_configured)],
)

# Short-lived in-memory cache of recently created/updated skills so partial
# PATCH requests succeed even before Google's skill index reflects a new item.
_skill_cache: dict[str, dict[str, Any]] = {}


def _serialize_chat_info(c: Any) -> dict[str, Any]:
    return {
        "cid": getattr(c, "cid", ""),
        "title": getattr(c, "title", "") or "",
        "pinned": bool(getattr(c, "pinned", False)),
    }


def _serialize_chat_history(history: Any) -> dict[str, Any]:
    if history is None:
        return {"cid": "", "turns": []}
    turns_out: list[dict[str, Any]] = []
    for turn in getattr(history, "turns", None) or []:
        response = getattr(turn, "model_output", None) or getattr(turn, "response", None)
        doc = getattr(response, "deep_research_document", None) if response else None
        turns_out.append(
            {
                "role": getattr(turn, "role", None) or "model",
                "model_id": getattr(turn, "model_id", None),
                "text": (
                    (getattr(turn, "text", "") or "")
                    or ((getattr(response, "text", "") or "") if response else "")
                ),
                "thoughts": getattr(response, "thoughts", None) if response else None,
                "image_count": len(getattr(response, "images", None) or []) if response else 0,
                "video_count": len(getattr(response, "videos", None) or []) if response else 0,
                "media_count": len(getattr(response, "media", None) or []) if response else 0,
                "citations": (
                    [
                        c.model_dump()
                        for c in serialize_citations(getattr(response, "citations", None))
                    ]
                    if response
                    else []
                ),
                "has_deep_research_report": bool(doc and getattr(doc, "ready", False)),
                "deep_research_report": (
                    getattr(doc, "content", None)
                    if (doc and getattr(doc, "ready", False))
                    else None
                ),
            }
        )
    return {
        "cid": getattr(history, "cid", "") or "",
        "turns": turns_out,
    }


def _serialize_skill(s: Any) -> dict[str, Any]:
    return {
        "id": getattr(s, "id", ""),
        "name": getattr(s, "name", "") or "",
        "description": getattr(s, "description", None),
        "instructions": getattr(s, "instructions", None),
        "enabled": bool(getattr(s, "enabled", True)),
        "version_id": getattr(s, "version_id", None),
        "is_draft": bool(getattr(s, "is_draft", False)),
    }


@router.get("/chats")
async def list_chats():
    settings = get_settings()
    try:

        async def _run(client: Any) -> list[dict[str, Any]]:
            refresh = getattr(client, "refresh_chats", None)
            chats = await refresh() if callable(refresh) else client.list_chats()
            return [_serialize_chat_info(c) for c in (chats or [])]

        data = await execute_with_failover(settings, _run, operation="list_chats")
        return {"object": "list", "data": data}
    except Exception as exc:
        return await map_api_error(exc, settings)


@router.get("/chats/{cid}")
async def read_chat(cid: str, limit: int = Query(default=10, ge=1, le=50)):
    settings = get_settings()
    try:

        async def _run(client: Any) -> dict[str, Any] | None:
            history = await client.read_chat(cid, limit=limit)
            if history is None:
                return None
            return _serialize_chat_history(history)

        res = await execute_with_failover(settings, _run, operation="read_chat")
        if res is None:
            return error_json(
                f"Chat '{cid}' not found or still generating",
                404,
                error_type="not_found_error",
            )
        return res
    except Exception as exc:
        return await map_api_error(exc, settings)


@router.delete("/chats/{cid}")
async def delete_chat(cid: str):
    settings = get_settings()
    try:

        async def _run(client: Any) -> None:
            await client.delete_chat(cid)

        await execute_with_failover(settings, _run, operation="delete_chat")
        return {"cid": cid, "deleted": True}
    except Exception as exc:
        return await map_api_error(exc, settings)


@router.get("/skills")
async def list_skills():
    settings = get_settings()
    try:

        async def _run(client: Any) -> list[dict[str, Any]]:
            jar = await client.fetch_skills()
            items = list(jar.values()) if isinstance(jar, dict) else list(jar or [])
            return [_serialize_skill(s) for s in items]

        data = await execute_with_failover(settings, _run, operation="list_skills")
        return {"object": "list", "data": data}
    except Exception as exc:
        return await map_api_error(exc, settings)


@router.post("/skills")
async def create_skill(body: SkillCreateRequest):
    settings = get_settings()
    try:

        async def _run(client: Any) -> dict[str, Any]:
            skill = await client.create_skill(
                body.name,
                description=body.description,
                instructions=body.instructions,
                enabled=body.enabled,
            )
            data = _serialize_skill(skill)
            if data.get("id"):
                _skill_cache[str(data["id"])] = data
            return data

        return await execute_with_failover(settings, _run, operation="create_skill")
    except Exception as exc:
        return await map_api_error(exc, settings)


@router.patch("/skills/{skill_id}")
async def update_skill(skill_id: str, body: SkillUpdateRequest):
    settings = get_settings()
    try:

        async def _run(client: Any) -> dict[str, Any]:
            name = body.name
            description = body.description
            instructions = body.instructions
            enabled = body.enabled
            if name is None or description is None or instructions is None or enabled is None:
                existing_dict: dict[str, Any] | None = None
                fetch_skills = getattr(client, "fetch_skills", None)
                if callable(fetch_skills):
                    existing_jar = await fetch_skills()
                    items = (
                        list(existing_jar.values())
                        if isinstance(existing_jar, dict)
                        else list(existing_jar or [])
                    )
                    existing = next(
                        (s for s in items if getattr(s, "id", None) == skill_id),
                        None,
                    )
                    if existing is not None:
                        existing_dict = _serialize_skill(existing)
                if existing_dict is None:
                    existing_dict = _skill_cache.get(skill_id)
                if existing_dict is not None:
                    if name is None:
                        name = existing_dict.get("name")
                    if description is None:
                        description = existing_dict.get("description")
                    if instructions is None:
                        instructions = existing_dict.get("instructions")
                    if enabled is None:
                        enabled = existing_dict.get("enabled")
            if not name:
                raise ValueError("Missing required field 'name' to update skill.")
            skill = await client.update_skill(
                skill_id,
                name=name,
                description=description,
                instructions=instructions,
                enabled=enabled,
            )
            data = _serialize_skill(skill)
            if data.get("id"):
                _skill_cache[str(data["id"])] = data
            return data

        return await execute_with_failover(settings, _run, operation="update_skill")
    except Exception as exc:
        return await map_api_error(exc, settings)


@router.delete("/skills/{skill_id}")
async def delete_skill(skill_id: str):
    settings = get_settings()
    try:

        async def _run(client: Any) -> None:
            await client.delete_skill(skill_id)

        await execute_with_failover(settings, _run, operation="delete_skill")
        _skill_cache.pop(skill_id, None)
        return {"id": skill_id, "deleted": True}
    except Exception as exc:
        return await map_api_error(exc, settings)
