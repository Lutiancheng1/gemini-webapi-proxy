"""Deep Research routes.

Endpoints:
  * ``POST /openai/v1/research``
  * ``GET /openai/v1/research``
  * ``GET /openai/v1/research/{job_id}``
  * ``POST /openai/v1/research/{job_id}/confirm``
  * ``DELETE /openai/v1/research/{job_id}``
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from gemini_webapi_proxy.auth import require_api_key_if_configured
from gemini_webapi_proxy.config import get_settings
from gemini_webapi_proxy.routes._errors import error_json, map_api_error
from gemini_webapi_proxy.schemas import (
    ResearchConfirmRequest,
    ResearchCreateRequest,
    ResearchJobResponse,
    ResearchListResponse,
)
from gemini_webapi_proxy.services.research import (
    confirm_research_job,
    create_research_job,
    delete_research_job,
    get_research_job,
    job_to_research_response,
    list_research_jobs,
)

router = APIRouter(
    prefix="/openai/v1",
    tags=["research"],
    dependencies=[Depends(require_api_key_if_configured)],
)


@router.post("/research", response_model=ResearchJobResponse)
async def create_research(body: ResearchCreateRequest):
    settings = get_settings()
    try:
        return await create_research_job(
            settings,
            prompt=body.prompt,
            model=body.model,
            auto_confirm=body.auto_confirm,
            poll_interval=body.poll_interval,
            timeout=body.timeout,
            wait=body.wait,
        )
    except ValueError as exc:
        return error_json(str(exc), 400, error_type="invalid_request_error")
    except Exception as exc:
        return await map_api_error(exc, settings)


@router.get("/research", response_model=ResearchListResponse)
async def list_research() -> ResearchListResponse:
    return ResearchListResponse(data=list_research_jobs())


@router.get("/research/{job_id}", response_model=ResearchJobResponse)
async def retrieve_research(job_id: str):
    job = get_research_job(job_id)
    if job is None:
        return error_json(f"Research job '{job_id}' not found", 404, error_type="not_found_error")
    return job_to_research_response(job)


@router.post("/research/{job_id}/confirm", response_model=ResearchJobResponse)
async def confirm_research(job_id: str, body: ResearchConfirmRequest | None = None):
    settings = get_settings()
    job = get_research_job(job_id)
    if job is None:
        return error_json(f"Research job '{job_id}' not found", 404, error_type="not_found_error")
    try:
        return await confirm_research_job(
            job,
            settings,
            confirm_prompt=(body.confirm_prompt if body else None),
        )
    except ValueError as exc:
        return error_json(str(exc), 400, error_type="invalid_request_error")
    except Exception as exc:
        return await map_api_error(exc, settings)


@router.delete("/research/{job_id}")
async def remove_research(job_id: str):
    deleted = delete_research_job(job_id)
    if not deleted:
        return error_json(f"Research job '{job_id}' not found", 404, error_type="not_found_error")
    return {"id": job_id, "object": "research.deleted", "deleted": True}
