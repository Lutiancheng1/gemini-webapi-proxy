from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    error: dict[str, Any]


class ModelObject(BaseModel):
    id: str
    object: Literal["model"] = "model"
    created: int
    owned_by: str = "google"
    capabilities: dict[str, bool] = Field(default_factory=dict)


class ModelListResponse(BaseModel):
    object: Literal["list"] = "list"
    data: list[ModelObject]


class ChatMessage(BaseModel):
    role: str
    content: str | list[dict[str, Any]]


class ChatCompletionRequest(BaseModel):
    model: str
    messages: list[ChatMessage]
    stream: bool = False
    temperature: float | None = None
    max_tokens: int | None = None
    reasoning_effort: Literal["low", "medium", "high"] | None = None
    extra_body: dict[str, Any] | None = None


class ChatCompletionChoice(BaseModel):
    index: int = 0
    message: dict[str, Any]
    finish_reason: str = "stop"


class ChatCompletionResponse(BaseModel):
    id: str
    object: Literal["chat.completion"] = "chat.completion"
    created: int
    model: str
    choices: list[ChatCompletionChoice]
    usage: dict[str, int] = Field(
        default_factory=lambda: {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    )


class ImageGenerationRequest(BaseModel):
    model: str
    prompt: str
    n: int = 1
    size: str | None = "1024x1024"
    aspect_ratio: str | None = None
    output_format: Literal["image", "gif"] | None = None
    response_format: Literal["url", "b64_json"] | None = "b64_json"
    # Studio OpenAI-compatible reference images: a data URL or http(s) URL array
    image: list[str] | str | None = None
    extra_body: dict[str, Any] | None = None


class ImageGenerationData(BaseModel):
    url: str | None = None
    b64_json: str | None = None
    revised_prompt: str | None = None


class ImageGenerationResponse(BaseModel):
    created: int
    data: list[ImageGenerationData]


class UpdateCookiesRequest(BaseModel):
    cookies: str = Field(..., min_length=1, description="Full browser Cookie header string.")
    auth_user: int | None = Field(
        default=None,
        ge=0,
        description="Optional Google multi-account slot (/u/<auth_user>/).",
    )
    persist: bool = Field(
        default=True,
        description="Write updated cookies to <GOP_DATA_DIR>/runtime.env (chmod 600).",
    )


class UpsertAccountRequest(BaseModel):
    account_id: str = Field(
        ...,
        min_length=1,
        max_length=64,
        description="Unique account identifier (e.g. 'default', 'acc-2', 'ultra-b').",
    )
    cookies: str = Field(..., min_length=1, description="Full browser Cookie header string.")
    label: str | None = Field(default=None, max_length=120)
    auth_user: int = Field(default=0, ge=0)
    enabled: bool = Field(default=True)
    priority: int = Field(default=100, ge=0, le=1000)
    proxy: str | None = Field(default=None, description="Optional per-account HTTP proxy URL.")
    validate_session: bool = Field(
        default=True,
        alias="validate",
        description="Validate cookies by initialising a client before saving.",
    )
    persist: bool = Field(
        default=True,
        description="Persist account pool to <GOP_DATA_DIR>/accounts.json (chmod 600).",
    )

    model_config = {"populate_by_name": True}


class PatchAccountRequest(BaseModel):
    label: str | None = Field(default=None, max_length=120)
    cookies: str | None = Field(default=None, min_length=1)
    auth_user: int | None = Field(default=None, ge=0)
    enabled: bool | None = None
    priority: int | None = Field(default=None, ge=0, le=1000)
    proxy: str | None = None
    reset_cooldown: bool = False
    validate_session: bool = Field(default=True, alias="validate")
    persist: bool = True

    model_config = {"populate_by_name": True}


# ---- Videos (Veo) ---------------------------------------------------------


class VideoCreateRequest(BaseModel):
    prompt: str = Field(..., min_length=1)
    model: str = "gemini-veo"
    aspect_ratio: Literal["16:9", "9:16"] | None = None
    size: str | None = None  # OpenAI compat: 1280x720 -> 16:9, 720x1280 -> 9:16
    output_format: Literal["video", "gif"] = Field(default="video", alias="format")
    image: list[str] | str | None = None  # Optional reference image(s) for I2V
    wait: bool = False
    timeout: float | None = Field(default=None, gt=0, le=1800)

    model_config = {"populate_by_name": True}


class VideoJobResponse(BaseModel):
    id: str
    object: Literal["video"] = "video"
    status: Literal["queued", "in_progress", "completed", "failed"]
    created_at: int
    completed_at: int | None = None
    model: str
    prompt: str
    aspect_ratio: str = "16:9"
    format: str = "video"
    progress: int = 0
    text: str | None = None
    content_url: str | None = None
    thumbnail_url: str | None = None
    file_size_bytes: int | None = None
    mime_type: str | None = None
    error: dict[str, Any] | None = None


class VideoListResponse(BaseModel):
    object: Literal["list"] = "list"
    data: list[VideoJobResponse]


# ---- Music (Lyria) --------------------------------------------------------


class MusicCreateRequest(BaseModel):
    prompt: str = Field(..., min_length=1)
    model: str = "gemini-lyria"
    duration: Literal["short", "standard"] | None = None
    vocals: Literal["custom", "lyrics", "instrumental"] | None = None
    genre: str | None = None
    download_type: Literal["audio", "video", "both"] = "both"
    wait: bool = False
    timeout: float | None = Field(default=None, gt=0, le=900)


class MusicJobResponse(BaseModel):
    id: str
    object: Literal["music"] = "music"
    status: Literal["queued", "in_progress", "completed", "failed"]
    created_at: int
    completed_at: int | None = None
    model: str
    prompt: str
    options: dict[str, Any] = Field(default_factory=dict)
    progress: int = 0
    text: str | None = None
    audio_url: str | None = None
    video_url: str | None = None
    thumbnail_url: str | None = None
    audio_size_bytes: int | None = None
    video_size_bytes: int | None = None
    error: dict[str, Any] | None = None


class MusicListResponse(BaseModel):
    object: Literal["list"] = "list"
    data: list[MusicJobResponse]


# ---- Deep Research --------------------------------------------------------


class CitationObject(BaseModel):
    id: int
    title: str | None = None
    url: str | None = None
    favicon: str | None = None


class ResearchCreateRequest(BaseModel):
    prompt: str = Field(..., min_length=1)
    model: str = "gemini-deep-research"
    auto_confirm: bool = True
    poll_interval: float = Field(default=10.0, ge=2.0, le=60.0)
    timeout: float | None = Field(default=None, gt=0, le=1800)
    wait: bool = False


class ResearchConfirmRequest(BaseModel):
    confirm_prompt: str | None = None


class ResearchJobResponse(BaseModel):
    id: str
    object: Literal["research"] = "research"
    status: Literal[
        "queued",
        "planning",
        "awaiting_confirmation",
        "in_progress",
        "completed",
        "failed",
    ]
    created_at: int
    completed_at: int | None = None
    model: str
    prompt: str
    cid: str | None = None
    plan: dict[str, Any] | None = None
    report: str | None = None
    citations: list[CitationObject] = Field(default_factory=list)
    error: dict[str, Any] | None = None


class ResearchListResponse(BaseModel):
    object: Literal["list"] = "list"
    data: list[ResearchJobResponse]


# ---- Skills (Gems) --------------------------------------------------------


class SkillCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = ""
    instructions: str = ""
    enabled: bool = True


class SkillUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None
    instructions: str | None = None
    enabled: bool | None = None
