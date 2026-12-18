"""``POST /openai/v1/chat/completions`` — streaming (SSE) and non-streaming chat."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from gemini_webapi_proxy.auth import require_api_key_if_configured
from gemini_webapi_proxy.config import get_settings
from gemini_webapi_proxy.schemas import ChatCompletionRequest, ChatCompletionResponse
from gemini_webapi_proxy.services.chat import create_chat_completion, stream_chat_completion

router = APIRouter(
    prefix="/openai/v1",
    tags=["chat"],
    dependencies=[Depends(require_api_key_if_configured)],
)


@router.post("/chat/completions", response_model=ChatCompletionResponse)
async def chat_completions(body: ChatCompletionRequest):
    settings = get_settings()
    if body.stream:
        if not settings.enable_stream:
            raise HTTPException(
                status_code=400,
                detail="stream=true is disabled by server config (GOP_ENABLE_STREAM=false).",
            )
        try:
            event_stream = await stream_chat_completion(
                settings,
                model=body.model,
                messages=body.messages,
                reasoning_effort=body.reasoning_effort,
                extra_body=body.extra_body,
            )
            return StreamingResponse(
                event_stream,
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "X-Accel-Buffering": "no",
                },
            )
        except TimeoutError:
            from gemini_webapi_proxy.routes._errors import error_json

            return error_json("Request timed out", 504)
        except Exception as exc:
            from gemini_webapi_proxy.routes._errors import map_api_error

            return await map_api_error(exc, settings)

    try:
        return await create_chat_completion(
            settings,
            model=body.model,
            messages=body.messages,
            reasoning_effort=body.reasoning_effort,
            extra_body=body.extra_body,
        )
    except TimeoutError:
        from gemini_webapi_proxy.routes._errors import error_json

        return error_json("Request timed out", 504)
    except Exception as exc:
        from gemini_webapi_proxy.routes._errors import map_api_error

        return await map_api_error(exc, settings)
