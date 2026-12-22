"""Deep Research service (async jobs + Chat virtual model support).

Wraps upstream ``create_deep_research_plan`` / ``start_deep_research`` /
``wait_for_deep_research`` and adds resilient server-side polling recovery when
``processSession`` closes before Gemini finishes drafting the research plan.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from gemini_webapi_proxy.client.pool import registry
from gemini_webapi_proxy.client.registry import parse_virtual_tool_model
from gemini_webapi_proxy.config import Settings
from gemini_webapi_proxy.schemas import CitationObject, ResearchJobResponse
from gemini_webapi_proxy.services.jobs import (
    MediaJob,
    execute_with_failover,
    job_store,
    recover_async_generation,
    snapshot_chat_ids,
)

logger = logging.getLogger(__name__)


def serialize_citations(raw_citations: Any) -> list[CitationObject]:
    out: list[CitationObject] = []
    for c in raw_citations or []:
        cid = getattr(c, "id", None)
        if cid is None and isinstance(c, dict):
            cid = c.get("id")
        if cid is None:
            continue
        out.append(
            CitationObject(
                id=int(cid),
                title=(getattr(c, "title", None) if not isinstance(c, dict) else c.get("title")),
                url=(getattr(c, "url", None) if not isinstance(c, dict) else c.get("url")),
                favicon=(
                    getattr(c, "favicon", None) if not isinstance(c, dict) else c.get("favicon")
                ),
            )
        )
    return out


def format_citations_markdown(citations: list[CitationObject]) -> str:
    if not citations:
        return ""
    lines = ["", "---", "### Sources"]
    for c in citations:
        title = (c.title or c.url or f"Source {c.id}").strip()
        if c.url:
            lines.append(f"- [{c.id}] [{title}]({c.url})")
        else:
            lines.append(f"- [{c.id}] {title}")
    return "\n".join(lines)


def _serialize_plan(plan: Any) -> dict[str, Any] | None:
    if plan is None:
        return None
    steps_out: list[dict[str, Any]] = []
    for step in getattr(plan, "steps", None) or []:
        if isinstance(step, dict):
            steps_out.append(step)
        elif isinstance(step, str):
            steps_out.append({"title": step, "description": ""})
        else:
            raw_title = getattr(step, "title", "")
            raw_desc = getattr(step, "description", "")
            title = "" if callable(raw_title) else str(raw_title or "")
            desc = "" if callable(raw_desc) else str(raw_desc or "")
            steps_out.append({"title": title, "description": desc})
    return {
        "title": str(getattr(plan, "title", "") or ""),
        "research_id": str(getattr(plan, "research_id", "") or ""),
        "cid": str(getattr(plan, "cid", "") or ""),
        "confirm_prompt": str(getattr(plan, "confirm_prompt", "") or "Start research"),
        "steps": steps_out,
        "response_text": str(getattr(plan, "response_text", "") or ""),
    }


def job_to_research_response(job: MediaJob) -> ResearchJobResponse:
    raw_cites = job.data.get("citations") or []
    citations = [
        c if isinstance(c, CitationObject) else CitationObject.model_validate(c) for c in raw_cites
    ]
    return ResearchJobResponse(
        id=job.id,
        status=job.status,  # type: ignore[arg-type]
        created_at=job.created_at,
        completed_at=job.completed_at,
        model=job.model,
        prompt=job.prompt,
        cid=job.data.get("cid"),
        plan=job.data.get("plan"),
        report=job.data.get("report"),
        citations=citations,
        error=job.error,
    )


async def _recover_plan_or_output(
    client: Any,
    cid: str,
    *,
    poll_interval: float = 4.0,
    max_wait: float = 90.0,
) -> Any | None:
    """Poll ``fetch_latest_chat_response`` when Gemini generates the plan asynchronously."""
    deadline = time.monotonic() + max_wait
    while time.monotonic() < deadline:
        try:
            out = await client.fetch_latest_chat_response(cid, limit=10)
            if out is not None and (
                getattr(out, "deep_research_plan", None) is not None
                or getattr(out, "deep_research_document", None) is not None
                or (getattr(out, "text", "") or "").strip()
            ):
                return out
        except Exception as exc:
            logger.debug("research plan recovery poll for %s: %s", cid, exc)
        await asyncio.sleep(min(poll_interval, max(1.0, deadline - time.monotonic())))
    return None


async def run_deep_research_lifecycle(
    client: Any,
    *,
    prompt: str,
    model: str,
    auto_confirm: bool = True,
    poll_interval: float = 10.0,
    timeout: float = 600.0,
    on_plan: Any = None,
    on_status: Any = None,
) -> dict[str, Any]:
    """Execute plan -> (optional confirm) -> wait and return structured result dict."""
    base_model, _ = parse_virtual_tool_model(model)
    resolved = registry.resolve_id(base_model)
    runtime = registry.resolve_runtime(resolved)

    known_cids = snapshot_chat_ids(client)
    chat = client.start_chat(model=runtime)
    plan: Any = None
    direct_output: Any = None

    if on_status:
        on_status("planning")

    try:
        plan = await client.create_deep_research_plan(prompt, chat=chat, model=runtime)
    except Exception as exc:
        logger.info(
            "create_deep_research_plan raised (%s); recovering server-side chat",
            str(exc)[:120],
        )
        recovered = await recover_async_generation(
            client,
            known_cids,
            chat=chat,
            timeout=min(180.0, timeout / 2),
            poll_interval=min(poll_interval, 6.0),
        )
        if recovered is None:
            raise
        cid = (
            getattr(chat, "cid", None)
            or (
                getattr(recovered, "metadata", [None])[0]
                if getattr(recovered, "metadata", None)
                else ""
            )
            or ""
        )
        if getattr(recovered, "deep_research_plan", None) is not None:
            plan = recovered.deep_research_plan
            plan.cid = cid
            if not getattr(plan, "metadata", None):
                plan.metadata = list(getattr(chat, "metadata", None) or ([cid] if cid else []))
        else:
            direct_output = recovered

    if direct_output is not None:
        doc = getattr(direct_output, "deep_research_document", None)
        report = (
            getattr(doc, "content", None)
            if (doc is not None and getattr(doc, "ready", False))
            else (getattr(direct_output, "text", "") or "")
        )
        cites = serialize_citations(getattr(direct_output, "citations", None))
        return {
            "status": "completed",
            "cid": getattr(chat, "cid", None),
            "plan": None,
            "report": report,
            "citations": cites,
        }

    plan_dict = _serialize_plan(plan)
    cid = getattr(plan, "cid", None) or getattr(chat, "cid", None)
    if on_plan:
        on_plan(plan, plan_dict, cid, chat, client)

    if not auto_confirm:
        return {
            "status": "awaiting_confirmation",
            "cid": cid,
            "plan": plan_dict,
            "report": None,
            "citations": [],
            "_plan_obj": plan,
            "_chat_obj": chat,
            "_client_obj": client,
        }

    if on_status:
        on_status("in_progress")

    start_output = await client.start_deep_research(plan, chat=chat)
    result = await client.wait_for_deep_research(
        plan,
        poll_interval=poll_interval,
        timeout=timeout,
    )
    final_output = getattr(result, "final_output", None) or start_output
    report = (getattr(result, "text", "") or "").strip()
    if not report and final_output is not None:
        report = (getattr(final_output, "text", "") or "").strip()
    cites = serialize_citations(
        getattr(final_output, "citations", None) if final_output is not None else None
    )
    done = bool(getattr(result, "done", False) or report)
    if not done:
        raise TimeoutError(
            f"Deep research timed out after {timeout:.0f}s (cid={cid}); "
            "you can re-read the chat later via GET /openai/v1/chats/{cid}."
        )
    return {
        "status": "completed",
        "cid": cid,
        "plan": plan_dict,
        "report": report,
        "citations": cites,
    }


async def _run_research_job(
    job: MediaJob,
    settings: Settings,
    *,
    auto_confirm: bool,
    poll_interval: float,
    timeout: float,
) -> None:
    def _on_status(st: str) -> None:
        job.status = st

    def _on_plan(
        plan_obj: Any, plan_dict: dict[str, Any] | None, cid: str | None, chat: Any, client: Any
    ) -> None:
        job.data["plan"] = plan_dict
        if cid:
            job.data["cid"] = cid
        job.internal["plan"] = plan_obj
        job.internal["chat"] = chat
        job.internal["client"] = client

    async def _execute_one(client: Any) -> dict[str, Any]:
        return await run_deep_research_lifecycle(
            client,
            prompt=job.prompt,
            model=job.model,
            auto_confirm=auto_confirm,
            poll_interval=poll_interval,
            timeout=timeout,
            on_plan=_on_plan,
            on_status=_on_status,
        )

    try:
        res = await execute_with_failover(settings, _execute_one, operation="research")
        job.data["cid"] = res.get("cid") or job.data.get("cid")
        if res.get("plan") is not None:
            job.data["plan"] = res["plan"]
        if res.get("report") is not None:
            job.data["report"] = res["report"]
        job.data["citations"] = [c.model_dump() for c in (res.get("citations") or [])]
        job.status = str(res.get("status") or "completed")
        if job.status == "completed":
            job.progress = 100
            job.completed_at = int(time.time())
        elif job.status == "awaiting_confirmation":
            job.progress = 30
    except Exception as exc:
        logger.warning("research job %s failed: %s", job.id, exc)
        job.status = "failed"
        job.completed_at = int(time.time())
        job.error = {"message": str(exc), "type": type(exc).__name__}


async def create_research_job(
    settings: Settings,
    *,
    prompt: str,
    model: str = "gemini-deep-research",
    auto_confirm: bool = True,
    poll_interval: float = 10.0,
    timeout: float | None = None,
    wait: bool = False,
) -> ResearchJobResponse:
    job_store.prune_expired(settings.job_ttl_seconds)
    eff_timeout = timeout or settings.research_timeout
    job = job_store.create(
        kind="research",
        prefix="res",
        model=model,
        prompt=prompt,
        params={
            "auto_confirm": auto_confirm,
            "poll_interval": poll_interval,
            "timeout": eff_timeout,
        },
    )
    task = asyncio.create_task(
        _run_research_job(
            job,
            settings,
            auto_confirm=auto_confirm,
            poll_interval=poll_interval,
            timeout=eff_timeout,
        )
    )
    job.task = task

    if wait:
        await task

    return job_to_research_response(job)


async def confirm_research_job(
    job: MediaJob,
    settings: Settings,
    *,
    confirm_prompt: str | None = None,
) -> ResearchJobResponse:
    if job.status != "awaiting_confirmation":
        raise ValueError(
            f"Research job '{job.id}' is not awaiting confirmation (status={job.status})"
        )
    plan = job.internal.get("plan")
    chat = job.internal.get("chat")
    client = job.internal.get("client")
    if plan is None or client is None:
        raise RuntimeError("Research plan context is missing; cannot confirm")

    poll_interval = float(job.params.get("poll_interval", 10.0))
    timeout = float(job.params.get("timeout", settings.research_timeout))
    job.status = "in_progress"
    job.progress = 40

    async def _finish() -> None:
        try:
            start_output = await client.start_deep_research(
                plan,
                chat=chat,
                confirm_prompt=confirm_prompt,
            )
            result = await client.wait_for_deep_research(
                plan,
                poll_interval=poll_interval,
                timeout=timeout,
            )
            final_output = getattr(result, "final_output", None) or start_output
            report = (getattr(result, "text", "") or "").strip()
            if not report and final_output is not None:
                report = (getattr(final_output, "text", "") or "").strip()
            cites = serialize_citations(
                getattr(final_output, "citations", None) if final_output is not None else None
            )
            job.data["report"] = report
            job.data["citations"] = [c.model_dump() for c in cites]
            job.status = "completed"
            job.progress = 100
            job.completed_at = int(time.time())
        except Exception as exc:
            logger.warning("research job %s confirmation failed: %s", job.id, exc)
            job.status = "failed"
            job.completed_at = int(time.time())
            job.error = {"message": str(exc), "type": type(exc).__name__}

    job.task = asyncio.create_task(_finish())
    return job_to_research_response(job)


def get_research_job(job_id: str) -> MediaJob | None:
    return job_store.get(job_id, kind="research")


def list_research_jobs() -> list[ResearchJobResponse]:
    return [job_to_research_response(j) for j in job_store.list(kind="research")]


def delete_research_job(job_id: str) -> bool:
    return job_store.delete(job_id, kind="research")
