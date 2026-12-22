from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from gemini_webapi_proxy.client.pool import (
    acquire_failover_candidates,
    get_client,
    get_client_for_slot,
    has_multi_accounts,
    record_slot_failure,
    record_slot_success,
    registry,
)
from gemini_webapi_proxy.client.registry import parse_virtual_tool_model
from gemini_webapi_proxy.config import Settings
from gemini_webapi_proxy.downloaders.chain import generated_image_to_b64
from gemini_webapi_proxy.errors import UpstreamRefusalError
from gemini_webapi_proxy.schemas import (
    ChatCompletionChoice,
    ChatCompletionResponse,
    ChatMessage,
    ImageGenerationData,
    ImageGenerationResponse,
)
from gemini_webapi_proxy.services.research import (
    format_citations_markdown,
    run_deep_research_lifecycle,
    serialize_citations,
)
from gemini_webapi_proxy.utils.media import materialize_reference_images, normalize_image_field
from gemini_webapi_proxy.utils.upstream_refusal import looks_like_upstream_refusal

logger = logging.getLogger(__name__)

QUOTA_PATTERNS = (
    r"limit resets",
    r"usage in settings",
    r"额度",
    r"重置",
    r"使用情况",
)

# Gemini native ImageAspectRatio values: 1:1, 9:16, 3:4, 4:3, 16:9
_SUPPORTED_ASPECT_RATIOS: dict[str, float] = {
    "1:1": 1.0,
    "16:9": 16 / 9,
    "9:16": 9 / 16,
    "4:3": 4 / 3,
    "3:4": 3 / 4,
}


def _quota_message(text: str) -> bool:
    blob = text.lower()
    return any(re.search(p, blob, re.I) for p in QUOTA_PATTERNS)


def size_to_aspect_ratio(size: str | None, aspect_ratio: str | None = None) -> str | None:
    """Convert an OpenAI ``size`` (e.g. ``1792x1024``) or explicit ``aspect_ratio``
    into one of Gemini's native image aspect ratios (``1:1``, ``16:9``, ``9:16``,
    ``4:3``, ``3:4``).
    """
    for candidate in (aspect_ratio, size):
        if not candidate:
            continue
        cleaned = candidate.strip()
        if cleaned in _SUPPORTED_ASPECT_RATIOS:
            return cleaned
        m = re.fullmatch(r"(\d+)\s*[xX*:]\s*(\d+)", cleaned)
        if m:
            w, h = int(m.group(1)), int(m.group(2))
            if w > 0 and h > 0:
                ratio = w / h
                return min(
                    _SUPPORTED_ASPECT_RATIOS,
                    key=lambda label: abs(_SUPPORTED_ASPECT_RATIOS[label] - ratio),
                )
    return None


def _messages_to_prompt_and_refs(messages: list[ChatMessage]) -> tuple[str, list[str]]:
    chunks: list[str] = []
    refs: list[str] = []
    for msg in messages:
        role = msg.role.upper()
        if isinstance(msg.content, str):
            chunks.append(f"{role}: {msg.content}")
            continue
        text_parts: list[str] = []
        for part in msg.content:
            ptype = (part.get("type") or "").lower()
            if ptype == "text":
                text_parts.append(part.get("text", ""))
            elif ptype in {"image_url", "input_image"}:
                url_part = part.get("image_url") or {}
                url = url_part.get("url") if isinstance(url_part, dict) else str(url_part)
                if url:
                    refs.append(url)
            elif ptype == "input_audio":
                audio_part = part.get("input_audio") or {}
                if isinstance(audio_part, dict) and audio_part.get("data"):
                    fmt = (audio_part.get("format") or "mp3").strip().lower()
                    mime = "audio/wav" if fmt == "wav" else f"audio/{fmt}"
                    data_str = str(audio_part["data"]).strip()
                    refs.append(
                        data_str
                        if data_str.startswith("data:")
                        else f"data:{mime};base64,{data_str}"
                    )
            elif ptype in {"file", "input_file", "file_url"}:
                raw_file = part.get("file")
                file_obj: dict[str, Any] = raw_file if isinstance(raw_file, dict) else part
                file_url = file_obj.get("url") or file_obj.get("file_url")
                file_data = file_obj.get("file_data") or file_obj.get("data")
                if isinstance(file_url, str) and file_url.strip():
                    refs.append(file_url.strip())
                elif isinstance(file_data, str) and file_data.strip():
                    if file_data.strip().startswith("data:"):
                        refs.append(file_data.strip())
                    else:
                        mime = (
                            file_obj.get("mime_type")
                            or file_obj.get("content_type")
                            or "application/octet-stream"
                        )
                        refs.append(f"data:{mime};base64,{file_data.strip()}")
        chunks.append(f"{role}: {' '.join(text_parts)}")
    return "\n\n".join(chunks), refs


def _image_prompt(prompt: str, size: str | None, *, has_reference: bool) -> str:
    if has_reference:
        body = (
            "Use the attached reference image(s) as visual reference (character, style, composition, or subject). "
            "Generate a new image based on the reference and the prompt below. "
            "Return the generated image, not only text.\n\n"
            f"Prompt: {prompt.strip()}"
        )
    else:
        body = (
            "Generate an image from this prompt. Return the generated image, not only text.\n\n"
            f"Prompt: {prompt.strip()}"
        )
    if size:
        body += f"\nRequested size/aspect: {size}"
    return body


def _cleanup_ref_paths(ref_paths: list[Path]) -> None:
    if not ref_paths:
        return
    tmp_root = ref_paths[0].parent
    if tmp_root.name.startswith("gemini-ref-"):
        for p in ref_paths:
            p.unlink(missing_ok=True)
        try:
            tmp_root.rmdir()
        except OSError:
            pass


async def _image_to_b64(image: Any, settings: Settings, client: Any) -> str:
    return await generated_image_to_b64(image, settings=settings, client=client)


def _extract_chat_options(
    settings: Settings,
    *,
    model: str = "",
    reasoning_effort: str | None,
    extra_body: dict[str, Any] | None,
) -> dict[str, Any]:
    extra = extra_body or {}
    base_model, virtual_tool = parse_virtual_tool_model(model)
    temporary = bool(extra.get("temporary", settings.default_temporary))
    thinking_level = reasoning_effort or extra.get("thinking_level")
    tool = extra.get("tool") or virtual_tool
    skills = extra.get("skills") or extra.get("skill")
    chat_id = extra.get("chat_id") or extra.get("session_id")
    chat_metadata = extra.get("chat_metadata") or extra.get("session_metadata")
    include_citations = bool(extra.get("include_citations", True))
    return {
        "base_model": base_model,
        "temporary": temporary,
        "thinking_level": thinking_level,
        "tool": tool,
        "skills": skills,
        "chat_id": chat_id,
        "chat_metadata": chat_metadata,
        "include_citations": include_citations,
    }


def _build_optional_chat_session(
    client: Any,
    *,
    runtime: Any,
    chat_id: str | None,
    chat_metadata: list[str] | None,
) -> Any | None:
    if not chat_id and not chat_metadata:
        return None
    start_chat = getattr(client, "start_chat", None)
    if start_chat is None:
        return None
    kwargs: dict[str, Any] = {"model": runtime}
    if isinstance(chat_metadata, list) and chat_metadata:
        kwargs["metadata"] = [str(x) for x in chat_metadata]
    if chat_id:
        kwargs["cid"] = str(chat_id)
    return start_chat(**kwargs)


def _serialize_canvas_artifacts(artifacts: Any) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for a in artifacts or []:
        out.append(
            {
                "title": getattr(a, "title", "") or "",
                "filename": getattr(a, "filename", "") or "",
                "url": getattr(a, "url", "") or "",
            }
        )
    return out


async def _run_chat_with_client(
    client: Any,
    settings: Settings,
    *,
    resolved: str,
    runtime: str,
    prompt: str,
    ref_paths: list[Path],
    temporary: bool,
    thinking_level: str | None,
    tool: str | None,
    skills: Any = None,
    chat_id: str | None = None,
    chat_metadata: list[str] | None = None,
    include_citations: bool = True,
) -> ChatCompletionResponse:
    if tool == "deep_research":
        res = await run_deep_research_lifecycle(
            client,
            prompt=prompt,
            model=resolved,
            auto_confirm=True,
            timeout=settings.research_timeout,
        )
        report = (res.get("report") or "").strip()
        cites = res.get("citations") or []
        if include_citations and cites:
            report = f"{report}{format_citations_markdown(cites)}"
        payload: dict[str, Any] = {"role": "assistant", "content": report}
        if cites:
            payload["citations"] = [c.model_dump() for c in cites]
        if res.get("cid"):
            payload["chat_id"] = res["cid"]
        if res.get("plan"):
            payload["research_plan"] = res["plan"]
        return ChatCompletionResponse(
            id=f"chatcmpl-{uuid.uuid4().hex[:12]}",
            created=int(time.time()),
            model="gemini-deep-research",
            choices=[ChatCompletionChoice(message=payload)],
        )

    chat_session = _build_optional_chat_session(
        client,
        runtime=runtime,
        chat_id=chat_id,
        chat_metadata=chat_metadata,
    )
    gen_kwargs: dict[str, Any] = {
        "files": ref_paths or None,
        "model": runtime,
        "temporary": temporary,
        "thinking_level": thinking_level,
        "tool": tool,
    }
    if skills:
        gen_kwargs["skills"] = skills
    if chat_session is not None:
        gen_kwargs["chat"] = chat_session

    output = await asyncio.wait_for(
        client.generate_content(prompt, **gen_kwargs),
        timeout=settings.chat_timeout,
    )
    text = (output.text or "").strip()
    thoughts = (getattr(output, "thoughts", None) or "").strip()
    images = output.images or []
    cites = serialize_citations(getattr(output, "citations", None))
    canvas_artifacts = _serialize_canvas_artifacts(getattr(output, "canvas_artifacts", None))
    metadata = list(getattr(output, "metadata", None) or [])

    if include_citations and cites:
        text = f"{text}{format_citations_markdown(cites)}"

    payload = {"role": "assistant", "content": text}
    if thoughts:
        payload["reasoning_content"] = thoughts
    if images:
        payload["images"] = [{"url": img.url} for img in images]
    if cites:
        payload["citations"] = [c.model_dump() for c in cites]
    if canvas_artifacts:
        payload["canvas_artifacts"] = canvas_artifacts
    if metadata:
        payload["chat_id"] = metadata[0]
        payload["session_metadata"] = metadata
    if _quota_message(text) and not images:
        raise RuntimeError(text)
    return ChatCompletionResponse(
        id=f"chatcmpl-{uuid.uuid4().hex[:12]}",
        created=int(time.time()),
        model=resolved,
        choices=[ChatCompletionChoice(message=payload)],
    )


async def create_chat_completion(
    settings: Settings,
    *,
    model: str,
    messages: list[ChatMessage],
    reasoning_effort: str | None = None,
    extra_body: dict[str, Any] | None = None,
) -> ChatCompletionResponse:
    prompt, msg_refs = _messages_to_prompt_and_refs(messages)
    opts = _extract_chat_options(
        settings,
        model=model,
        reasoning_effort=reasoning_effort,
        extra_body=extra_body,
    )
    base_model = opts["base_model"]
    ref_paths: list[Path] = []
    if msg_refs:
        ref_paths = await materialize_reference_images(msg_refs, proxy=settings.http_proxy)
    try:
        if has_multi_accounts(settings):
            candidates = await acquire_failover_candidates(settings)
            last_exc: Exception | None = None
            for idx, slot in enumerate(candidates):
                try:
                    client = await get_client_for_slot(slot, settings)
                    resolved = registry.resolve_id(base_model)
                    runtime = registry.resolve_runtime(resolved)
                    res = await _run_chat_with_client(
                        client,
                        settings,
                        resolved=resolved,
                        runtime=runtime,
                        prompt=prompt,
                        ref_paths=ref_paths,
                        temporary=opts["temporary"],
                        thinking_level=opts["thinking_level"],
                        tool=opts["tool"],
                        skills=opts["skills"],
                        chat_id=opts["chat_id"],
                        chat_metadata=opts["chat_metadata"],
                        include_citations=opts["include_citations"],
                    )
                    await record_slot_success(slot, client=client)
                    return res
                except Exception as exc:
                    last_exc = exc
                    should_failover, _ = await record_slot_failure(slot, exc, settings)
                    if not should_failover or idx + 1 >= len(candidates):
                        raise
                    logger.warning(
                        "chat_account_failover from=%s next=%s reason=%s",
                        slot.account_id,
                        candidates[idx + 1].account_id,
                        str(exc)[:140],
                    )
            if last_exc is not None:
                raise last_exc

        client = await get_client(settings)
        resolved = registry.resolve_id(base_model)
        runtime = registry.resolve_runtime(resolved)
        return await _run_chat_with_client(
            client,
            settings,
            resolved=resolved,
            runtime=runtime,
            prompt=prompt,
            ref_paths=ref_paths,
            temporary=opts["temporary"],
            thinking_level=opts["thinking_level"],
            tool=opts["tool"],
            skills=opts["skills"],
            chat_id=opts["chat_id"],
            chat_metadata=opts["chat_metadata"],
            include_citations=opts["include_citations"],
        )
    finally:
        _cleanup_ref_paths(ref_paths)


def _sse_chunk(
    *,
    completion_id: str,
    created: int,
    model: str,
    delta: dict[str, Any],
    finish_reason: str | None = None,
) -> str:
    payload = {
        "id": completion_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model,
        "choices": [
            {
                "index": 0,
                "delta": delta,
                "finish_reason": finish_reason,
            }
        ],
    }
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


async def stream_chat_completion(
    settings: Settings,
    *,
    model: str,
    messages: list[ChatMessage],
    reasoning_effort: str | None = None,
    extra_body: dict[str, Any] | None = None,
) -> AsyncIterator[str]:
    """Yield OpenAI-compatible Server-Sent Events (``data: {...}\\n\\n``)."""
    prompt, msg_refs = _messages_to_prompt_and_refs(messages)
    opts = _extract_chat_options(
        settings,
        model=model,
        reasoning_effort=reasoning_effort,
        extra_body=extra_body,
    )
    base_model = opts["base_model"]
    ref_paths: list[Path] = []
    if msg_refs:
        ref_paths = await materialize_reference_images(msg_refs, proxy=settings.http_proxy)

    completion_id = f"chatcmpl-{uuid.uuid4().hex[:12]}"
    created = int(time.time())

    # Deep Research virtual model stream: emit status as reasoning_content, then full report.
    if opts["tool"] == "deep_research":
        client = await get_client(settings)

        async def _deep_research_gen() -> AsyncIterator[str]:
            try:
                yield _sse_chunk(
                    completion_id=completion_id,
                    created=created,
                    model="gemini-deep-research",
                    delta={
                        "role": "assistant",
                        "reasoning_content": "Creating Gemini Deep Research plan...\n",
                    },
                )
                res = await run_deep_research_lifecycle(
                    client,
                    prompt=prompt,
                    model=base_model,
                    auto_confirm=True,
                    timeout=settings.research_timeout,
                )
                plan = res.get("plan") or {}
                if plan.get("title"):
                    yield _sse_chunk(
                        completion_id=completion_id,
                        created=created,
                        model="gemini-deep-research",
                        delta={
                            "reasoning_content": f"Research plan: {plan['title']}\nReport ready.\n"
                        },
                    )
                report = (res.get("report") or "").strip()
                cites = res.get("citations") or []
                if opts["include_citations"] and cites:
                    report = f"{report}{format_citations_markdown(cites)}"
                yield _sse_chunk(
                    completion_id=completion_id,
                    created=created,
                    model="gemini-deep-research",
                    delta={"content": report},
                )
                yield _sse_chunk(
                    completion_id=completion_id,
                    created=created,
                    model="gemini-deep-research",
                    delta={},
                    finish_reason="stop",
                )
                yield "data: [DONE]\n\n"
            except Exception as exc:
                err_payload = {"error": {"message": str(exc), "type": "api_error"}}
                yield f"data: {json.dumps(err_payload, ensure_ascii=False)}\n\n"
                yield "data: [DONE]\n\n"
            finally:
                _cleanup_ref_paths(ref_paths)

        return _deep_research_gen()

    client = await get_client(settings)
    resolved = registry.resolve_id(base_model)
    runtime = registry.resolve_runtime(resolved)
    chat_session = _build_optional_chat_session(
        client,
        runtime=runtime,
        chat_id=opts["chat_id"],
        chat_metadata=opts["chat_metadata"],
    )

    async def _gen() -> AsyncIterator[str]:
        sent_role = False
        emitted_text = ""
        emitted_thoughts = ""
        final_text = ""
        final_images: list[Any] = []
        final_citations: list[Any] = []
        deadline = time.monotonic() + settings.chat_timeout

        try:
            gen_kwargs: dict[str, Any] = {
                "files": ref_paths or None,
                "model": runtime,
                "temporary": opts["temporary"],
                "thinking_level": opts["thinking_level"],
                "tool": opts["tool"],
            }
            if opts["skills"]:
                gen_kwargs["skills"] = opts["skills"]
            if chat_session is not None:
                gen_kwargs["chat"] = chat_session

            stream = client.generate_content_stream(prompt, **gen_kwargs)
            aiter = stream.__aiter__()
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Stream request timed out")
                try:
                    chunk = await asyncio.wait_for(aiter.__anext__(), timeout=remaining)
                except StopAsyncIteration:
                    break

                final_text = chunk.text or final_text
                if chunk.images:
                    final_images = list(chunk.images)
                chunk_cites = getattr(chunk, "citations", None)
                if chunk_cites:
                    final_citations = list(chunk_cites)

                thoughts_delta = chunk.thoughts_delta or ""
                if (
                    not thoughts_delta
                    and chunk.thoughts
                    and len(chunk.thoughts) > len(emitted_thoughts)
                ):
                    thoughts_delta = chunk.thoughts[len(emitted_thoughts) :]
                if thoughts_delta:
                    emitted_thoughts += thoughts_delta

                text_delta = chunk.text_delta or ""
                if not text_delta and chunk.text and len(chunk.text) > len(emitted_text):
                    text_delta = chunk.text[len(emitted_text) :]
                if text_delta:
                    emitted_text += text_delta

                delta: dict[str, Any] = {}
                if not sent_role:
                    delta["role"] = "assistant"
                    sent_role = True
                if thoughts_delta:
                    delta["reasoning_content"] = thoughts_delta
                if text_delta:
                    delta["content"] = text_delta
                if delta:
                    yield _sse_chunk(
                        completion_id=completion_id,
                        created=created,
                        model=resolved,
                        delta=delta,
                    )

            cleaned_final = final_text.strip()
            if cleaned_final and not final_images and looks_like_upstream_refusal(cleaned_final):
                raise UpstreamRefusalError(cleaned_final)

            if opts["include_citations"] and final_citations:
                cites_md = format_citations_markdown(serialize_citations(final_citations))
                if cites_md:
                    yield _sse_chunk(
                        completion_id=completion_id,
                        created=created,
                        model=resolved,
                        delta={"content": cites_md},
                    )

            if not sent_role:
                yield _sse_chunk(
                    completion_id=completion_id,
                    created=created,
                    model=resolved,
                    delta={"role": "assistant", "content": ""},
                )
            yield _sse_chunk(
                completion_id=completion_id,
                created=created,
                model=resolved,
                delta={},
                finish_reason="stop",
            )
            yield "data: [DONE]\n\n"
        except Exception as exc:
            err_payload = {
                "error": {
                    "message": str(exc),
                    "type": "api_error",
                }
            }
            yield f"data: {json.dumps(err_payload, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"
        finally:
            _cleanup_ref_paths(ref_paths)

    return _gen()


async def _generate_images_with_client(
    client: Any,
    settings: Settings,
    *,
    prompt: str,
    n: int,
    size: str | None,
    runtime: str,
    ref_paths: list[Path],
    image_options: dict[str, Any] | None,
) -> list[ImageGenerationData]:
    data: list[ImageGenerationData] = []
    attempts = 0
    max_attempts = max(n, 1) + 2
    while len(data) < n and attempts < max_attempts:
        attempts += 1
        output = await asyncio.wait_for(
            client.generate_content(
                _image_prompt(prompt, size, has_reference=bool(ref_paths)),
                files=ref_paths or None,
                model=runtime,
                tool="image",
                image_options=image_options,
            ),
            timeout=settings.image_timeout,
        )
        text = (output.text or "").strip()
        images = output.images or []
        if not images:
            if _quota_message(text):
                raise RuntimeError(text)
            if text:
                raise RuntimeError(text)
            raise RuntimeError(
                "Gemini returned no image (the model path may not match; "
                "try a different model or check GET /openai/v1/models)"
            )
        for img in images:
            if len(data) >= n:
                break
            # Always return b64_json: Google CDN URLs are not fetchable by downstream clients.
            data.append(
                ImageGenerationData(
                    revised_prompt=prompt,
                    b64_json=await _image_to_b64(img, settings, client),
                )
            )
    return data


async def create_image_generation(
    settings: Settings,
    *,
    model: str,
    prompt: str,
    n: int,
    size: str | None,
    response_format: str | None,
    aspect_ratio: str | None = None,
    output_format: str | None = None,
    reference_images: list[str] | None = None,
    uploaded_ref_paths: list[Path] | None = None,
) -> ImageGenerationResponse:
    refs = normalize_image_field(reference_images)
    ref_paths: list[Path] = list(uploaded_ref_paths or [])
    if refs:
        ref_paths.extend(await materialize_reference_images(refs, proxy=settings.http_proxy))

    native_aspect = size_to_aspect_ratio(size, aspect_ratio)
    image_options: dict[str, Any] = {}
    if native_aspect:
        image_options["aspect_ratio"] = native_aspect
    if output_format in {"image", "gif"}:
        image_options["format"] = output_format
    eff_image_options: dict[str, Any] | None = image_options or None

    try:
        if has_multi_accounts(settings):
            candidates = await acquire_failover_candidates(settings)
            last_exc: Exception | None = None
            for idx, slot in enumerate(candidates):
                try:
                    client = await get_client_for_slot(slot, settings)
                    target = registry.pick_image_model(model)
                    runtime = registry.resolve_runtime(target)
                    data = await _generate_images_with_client(
                        client,
                        settings,
                        prompt=prompt,
                        n=n,
                        size=size,
                        runtime=runtime,
                        ref_paths=ref_paths,
                        image_options=eff_image_options,
                    )
                    await record_slot_success(slot, client=client)
                    return ImageGenerationResponse(created=int(time.time()), data=data)
                except Exception as exc:
                    last_exc = exc
                    should_failover, _ = await record_slot_failure(slot, exc, settings)
                    if not should_failover or idx + 1 >= len(candidates):
                        raise
                    logger.warning(
                        "image_account_failover from=%s next=%s reason=%s",
                        slot.account_id,
                        candidates[idx + 1].account_id,
                        str(exc)[:140],
                    )
            if last_exc is not None:
                raise last_exc

        client = await get_client(settings)
        target = registry.pick_image_model(model)
        runtime = registry.resolve_runtime(target)
        data = await _generate_images_with_client(
            client,
            settings,
            prompt=prompt,
            n=n,
            size=size,
            runtime=runtime,
            ref_paths=ref_paths,
            image_options=eff_image_options,
        )
        return ImageGenerationResponse(created=int(time.time()), data=data)
    finally:
        _cleanup_ref_paths(ref_paths)
