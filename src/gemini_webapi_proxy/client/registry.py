from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from gemini_webapi.types import AvailableModel

from gemini_webapi_proxy.config import REGISTRY_PATH

IMAGE_HINTS = ("image", "imagen", "nano banana", "出图", "图片")
TEXT_BLOCKLIST = ("tts", "audio", "music", "video")


@dataclass
class ModelEntry:
    id: str
    display_name: str
    description: str
    kind: str  # chat | image | both
    chat_ok: bool = False
    image_ok: bool = False
    probed_at: int | None = None
    aliases: list[str] = field(default_factory=list)

    def to_openai(self, created: int, *, image_overrides: set[str] | None = None) -> dict[str, Any]:
        image = self.image_ok or self.kind in {"image", "both"}
        if image_overrides is not None:
            image = image or self.id in image_overrides
        return {
            "id": self.id,
            "object": "model",
            "created": created,
            "owned_by": "google",
            "capabilities": {
                "chat": self.chat_ok or self.kind in {"chat", "both"},
                "image": image,
            },
        }


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9._-]+", "-", name.lower()).strip("-")


# Image-capable model hints. A model is considered image-capable if its
# name contains any of these (case-insensitive substring match).
_IMAGE_NAME_HINTS = (
    "image",
    "imagen",
    "nano-banana",
    "nano_banana",
    "画图",
    "出图",
    "图片",
)


def is_image_capable_name(model_id: str, image_overrides: set[str] | None = None) -> bool:
    """True if the model id is a known image-generation model.

    Match sources (in priority order):
      1. Explicit override set (GOP_IMAGE_MODELS) — most authoritative
      2. Static name hints (image / imagen / nano-banana / etc.)
    """
    if image_overrides and model_id in image_overrides:
        return True
    lowered = model_id.lower()
    return any(h in lowered for h in _IMAGE_NAME_HINTS)


def _guess_kind(model_name: str, description: str) -> str:
    blob = f"{model_name} {description}".lower()
    if any(x in blob for x in TEXT_BLOCKLIST):
        return "chat"
    has_image = any(x in blob for x in _IMAGE_NAME_HINTS)
    if has_image:
        return "image"
    if "thinking" in blob:
        return "chat"
    return "chat"


def _alias_candidates(
    model_name: str,
    description: str,
    upstream_aliases: list[str] | None = None,
) -> list[str]:
    aliases: set[str] = {model_name}
    if upstream_aliases:
        for alias in upstream_aliases:
            cleaned = (alias or "").strip()
            if cleaned:
                aliases.add(cleaned)

    lowered = model_name.lower()
    blob = f"{model_name} {description}".lower()

    # Gemini 4 family aliases + backwards-compatible Gemini 3/2.x aliases
    if "hydrogen" in lowered:
        aliases.update(
            {
                "gemini-4-hydrogen",
                "gemini-4-flash",
                "4-hydrogen",
                "hydrogen",
                "gemini-3-flash",
                "gemini-3-flash-preview",
                "gemini-2.5-flash",
                "gemini-2.0-flash",
            }
        )
    if "neon" in lowered:
        aliases.update(
            {
                "gemini-4-neon",
                "gemini-4-pro",
                "4-neon",
                "neon",
                "gemini-3-pro",
                "gemini-3-pro-preview",
                "gemini-advanced",
            }
        )
    if "carbon" in lowered:
        aliases.update(
            {
                "gemini-4-carbon",
                "gemini-4-ultra",
                "gemini-4-thinking",
                "4-carbon",
                "carbon",
            }
        )
    if "argon" in lowered:
        aliases.update({"gemini-4-argon", "4-argon", "argon"})
    if lowered in {"gemini-auto", "auto"}:
        aliases.update({"auto", "gemini-4-auto"})

    # Legacy Gemini 3 / 2.x mappings (preserved when connected to older runtimes/mocks)
    if "gemini-3-flash" in lowered and "image" not in blob:
        aliases.add("gemini-3-flash-preview")
    if "gemini-3-pro" in lowered and "image" not in blob:
        aliases.add("gemini-advanced")
        aliases.add("gemini-3-pro-preview")
    if "image" in blob:
        aliases.add(model_name.replace("_", "-"))
        if "2.5" not in lowered:
            aliases.add("gemini-2.5-flash-image")
        aliases.add("gemini-3-pro-image-preview")
        aliases.add("gemini-3.1-flash-image-preview")
    if "2.0-flash" in blob or lowered.endswith("flash"):
        aliases.add("gemini-2.0-flash")
        aliases.add("gemini-2.5-flash")
    return sorted(aliases - {model_name})


class ModelRegistry:
    def __init__(self) -> None:
        self._entries: dict[str, ModelEntry] = {}
        self._alias_index: dict[str, str] = {}
        self._runtime: dict[str, AvailableModel] = {}
        self._loaded = False

    @property
    def entries(self) -> list[ModelEntry]:
        return list(self._entries.values())

    def load_file(self, path: Path = REGISTRY_PATH) -> None:
        if not path.exists():
            self._ensure_image_aliases()
            self._rebuild_aliases()
            return
        raw = json.loads(path.read_text())
        for item in raw.get("models", []):
            entry = ModelEntry(**item)
            self._entries[entry.id] = entry
        self._ensure_image_aliases()
        self._rebuild_aliases()
        self._loaded = bool(self._entries)

    def save_file(self, path: Path = REGISTRY_PATH) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at": int(time.time()),
            "models": [asdict(e) for e in self._entries.values()],
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2))

    def sync_from_client(self, models: list[Any] | None) -> None:
        if not models:
            return
        self._runtime.clear()
        live_ids: set[str] = set()
        for m in models:
            if not getattr(m, "is_available", False):
                continue
            model_name = (getattr(m, "model_name", "") or "").strip()
            if not model_name:
                continue
            live_ids.add(model_name)
            self._runtime[model_name] = m
            description = getattr(m, "description", "") or ""
            display_name = getattr(m, "display_name", "") or model_name
            upstream_aliases = list(getattr(m, "aliases", None) or [])
            kind = _guess_kind(model_name, description)
            prev = self._entries.get(model_name)
            self._entries[model_name] = ModelEntry(
                id=model_name,
                display_name=display_name,
                description=description,
                kind=prev.kind if prev else kind,
                chat_ok=prev.chat_ok if prev else kind in {"chat", "both"},
                image_ok=prev.image_ok if prev else kind == "image",
                probed_at=prev.probed_at if prev else None,
                aliases=_alias_candidates(model_name, description, upstream_aliases),
            )
        # Drop stale non-alias entries from a previous generation (e.g. cached
        # gemini-3-* entries left on disk after migrating to Gemini 4).
        stale_ids = [
            entry_id
            for entry_id in list(self._entries.keys())
            if entry_id not in live_ids and entry_id not in self._IMAGE_ALIAS_IDS
        ]
        for entry_id in stale_ids:
            self._entries.pop(entry_id, None)

        self._ensure_image_aliases()
        self._rebuild_aliases()
        self._loaded = True

    def _rebuild_aliases(self) -> None:
        self._alias_index.clear()
        # Pass 1: register primary IDs first so an alias never hijacks a real model ID.
        for entry in self._entries.values():
            self._alias_index[_slug(entry.id)] = entry.id
        # Pass 2: register aliases for non-image-alias entries without overwriting primary IDs.
        for entry in self._entries.values():
            if entry.id in self._IMAGE_ALIAS_IDS:
                continue
            for alias in entry.aliases:
                slug = _slug(alias)
                if slug and slug not in self._alias_index:
                    self._alias_index[slug] = entry.id

    # ---- Stable image-model aliases ----------------------------------------
    #
    # Gemini Web surfaces underlying model IDs that evolve across generations
    # (gemini-3-flash / gemini-3-pro -> gemini-hydrogen / gemini-neon /
    # gemini-carbon / gemini-auto).
    #
    # We keep two stable image aliases — gemini-2.5-flash-image and
    # gemini-2.5-pro-image — so existing OpenAI image clients continue to work
    # seamlessly across Gemini Web generations. Each alias resolves in priority
    # order to whichever live runtime backend is currently available.

    _IMAGE_ALIASES: tuple[tuple[str, tuple[str, ...], str], ...] = (
        # (alias_id, target_priority, human_name)
        (
            "gemini-2.5-flash-image",
            ("gemini-hydrogen", "gemini-auto", "gemini-3-flash"),
            "Gemini Flash Image (nano-banana)",
        ),
        (
            "gemini-2.5-pro-image",
            ("gemini-neon", "gemini-carbon", "gemini-3-pro", "gemini-hydrogen", "gemini-auto"),
            "Gemini Pro Image (nano-banana-pro)",
        ),
    )

    _IMAGE_ALIAS_IDS: frozenset[str] = frozenset(a for a, _, _ in _IMAGE_ALIASES)

    def _ensure_image_aliases(self) -> None:
        """Ensure the stable image-model aliases exist with up-to-date target lists."""
        for alias_id, targets, human_name in self._IMAGE_ALIASES:
            target_list = list(targets)
            primary_target = next(
                (t for t in target_list if t in self._runtime or t in self._entries),
                target_list[0],
            )
            entry = self._entries.get(alias_id)
            if entry is None:
                self._entries[alias_id] = ModelEntry(
                    id=alias_id,
                    display_name=human_name,
                    description=(
                        "Stable alias for image generation via Gemini's native image tool. "
                        f"Routes internally to {primary_target}."
                    ),
                    kind="image",
                    chat_ok=False,
                    image_ok=True,
                    probed_at=int(time.time()),
                    aliases=target_list,
                )
            else:
                entry.image_ok = True
                entry.kind = "image" if not entry.chat_ok else "both"
                merged = list(target_list)
                for existing in entry.aliases:
                    if existing not in merged:
                        merged.append(existing)
                entry.aliases = merged

    def resolve_runtime(self, model_id: str) -> Any:
        key = self.resolve_id(model_id)
        if key in self._runtime:
            return self._runtime[key]
        # Stable image aliases (gemini-2.5-flash-image, etc.) live in
        # our registry but not in gemini-webapi's runtime. Walk their
        # target priority list to find a live AvailableModel.
        entry = self._entries.get(key)
        if entry and entry.aliases:
            for alias in entry.aliases:
                if alias in self._runtime:
                    return self._runtime[alias]
        # If the caller asked for a stable image alias and none of the preferred
        # targets are present, fall back to any available runtime model.
        if key in self._IMAGE_ALIAS_IDS and self._runtime:
            return next(iter(self._runtime.values()))
        return key

    def resolve_id(self, model_id: str) -> str:
        if not model_id:
            return model_id
        if model_id in self._entries:
            return model_id
        slug = _slug(model_id)
        if slug in self._alias_index:
            return self._alias_index[slug]
        for entry in self._entries.values():
            # Skip stable image aliases — their .aliases[] list is purely for
            # forward-resolution (gemini-2.5-pro-image -> gemini-neon/gemini-3-pro).
            if entry.id in self._IMAGE_ALIAS_IDS:
                continue
            if model_id in entry.aliases or slug in {_slug(a) for a in entry.aliases}:
                return entry.id
            if model_id.lower() in entry.id.lower() or entry.id.lower() in model_id.lower():
                return entry.id
        return model_id

    def pick_image_model(self, requested: str | None = None) -> str:
        if requested:
            resolved = self.resolve_id(requested)
            entry = self._entries.get(resolved)
            if entry and (entry.image_ok or entry.kind in {"image", "both"}):
                return resolved
            # Under Gemini 4, any live chat model can invoke tool="image".
            if entry and resolved in self._runtime:
                return resolved
        for entry in self._entries.values():
            if entry.image_ok:
                return entry.id
        for entry in self._entries.values():
            if entry.kind in {"image", "both"} or "image" in entry.id.lower():
                return entry.id
        for preferred in ("gemini-hydrogen", "gemini-auto", "gemini-3-flash"):
            if preferred in self._entries:
                return preferred
        if self._entries:
            return next(iter(self._entries.keys()))
        return "gemini-hydrogen"

    def pick_chat_model(self, requested: str | None = None) -> str:
        if requested:
            resolved = self.resolve_id(requested)
            entry = self._entries.get(resolved)
            if entry and entry.kind != "image":
                return resolved
        for preferred in ("gemini-hydrogen", "gemini-auto", "gemini-neon", "gemini-3-flash"):
            entry = self._entries.get(preferred)
            if entry and entry.kind != "image":
                return entry.id
        for entry in self._entries.values():
            if entry.chat_ok and entry.kind != "image":
                return entry.id
        for entry in self._entries.values():
            if "image" not in entry.id.lower():
                return entry.id
        return "gemini-hydrogen"

    def update_probe(
        self, model_id: str, *, chat_ok: bool | None = None, image_ok: bool | None = None
    ) -> None:
        entry = self._entries.get(model_id)
        if not entry:
            return
        if chat_ok is not None:
            entry.chat_ok = chat_ok
        if image_ok is not None:
            entry.image_ok = image_ok
        if entry.chat_ok and entry.image_ok:
            entry.kind = "both"
        elif entry.image_ok:
            entry.kind = "image"
        elif entry.chat_ok:
            entry.kind = "chat"
        entry.probed_at = int(time.time())

    def list_openai_models(
        self,
        *,
        image_overrides: set[str] | None = None,
        include_virtual: bool = False,
    ) -> list[dict[str, Any]]:
        """Return the curated set of OpenAI-visible model entries.

        Includes:
          * The two stable image aliases (``gemini-2.5-flash-image``,
            ``gemini-2.5-pro-image``).
          * One entry per live chat-capable backend discovered from Gemini Web
            (e.g. ``gemini-auto``, ``gemini-hydrogen``, ``gemini-neon``,
            ``gemini-carbon``).
          * When ``include_virtual=True`` (used by ``GET /openai/v1/models``),
            also exposes specialist tool models: ``gemini-veo`` (video),
            ``gemini-lyria`` (music), ``gemini-deep-research``,
            ``gemini-search``, and ``gemini-canvas``.
        """
        created = int(time.time())
        out: list[dict[str, Any]] = []

        # 1. Image aliases — always present, always marked image-capable.
        for alias_id in self._IMAGE_ALIAS_IDS:
            entry = self._entries.get(alias_id)
            if entry is not None:
                out.append(entry.to_openai(created, image_overrides=image_overrides))

        # 2. Live chat backends.
        seen_chat: set[str] = set()
        for entry in self._entries.values():
            if entry.id in self._IMAGE_ALIAS_IDS:
                continue
            if not (entry.chat_ok or entry.kind in {"chat", "both"}):
                continue
            if entry.id in seen_chat:
                continue
            seen_chat.add(entry.id)
            out.append(entry.to_openai(created, image_overrides=image_overrides))

        if include_virtual:
            existing_ids = {item["id"] for item in out}
            for vid, caps in _VIRTUAL_SPECIALIST_MODELS:
                if vid not in existing_ids:
                    out.append(
                        {
                            "id": vid,
                            "object": "model",
                            "created": created,
                            "owned_by": "google",
                            "capabilities": dict(caps),
                        }
                    )

        return sorted(out, key=lambda x: x["id"])


_VIRTUAL_SPECIALIST_MODELS: tuple[tuple[str, dict[str, bool]], ...] = (
    (
        "gemini-veo",
        {"chat": False, "image": False, "video": True},
    ),
    (
        "gemini-lyria",
        {"chat": False, "image": False, "music": True},
    ),
    (
        "gemini-deep-research",
        {"chat": True, "image": False, "research": True},
    ),
    (
        "gemini-search",
        {"chat": True, "image": False, "search": True},
    ),
    (
        "gemini-canvas",
        {"chat": True, "image": False, "canvas": True},
    ),
)


def parse_virtual_tool_model(model_id: str) -> tuple[str, str | None]:
    """Map virtual tool model names or suffixes to ``(base_model, tool)``.

    Examples:
      * ``gemini-deep-research`` -> ``("gemini-auto", "deep_research")``
      * ``gemini-search`` -> ``("gemini-auto", "search")``
      * ``gemini-neon-search`` -> ``("gemini-neon", "search")``
      * ``gemini-canvas`` -> ``("gemini-auto", "canvas")``
      * ``gemini-neon-canvas`` -> ``("gemini-neon", "canvas")``
      * ``gemini-veo`` / ``veo`` / ``veo-3`` -> ``("gemini-auto", "video")``
      * ``gemini-lyria`` / ``lyria`` -> ``("gemini-auto", "music")``
    """
    cleaned = (model_id or "").strip()
    lowered = cleaned.lower()
    if lowered in {"gemini-deep-research", "deep-research", "deep_research"}:
        return "gemini-auto", "deep_research"
    if lowered in {"gemini-search", "search"}:
        return "gemini-auto", "search"
    if lowered in {"gemini-canvas", "canvas"}:
        return "gemini-auto", "canvas"
    if lowered in {"gemini-veo", "veo", "veo-2", "veo-3", "gemini-video"}:
        return "gemini-auto", "video"
    if lowered in {"gemini-lyria", "lyria", "gemini-music"}:
        return "gemini-auto", "music"
    if lowered.endswith("-deep-research") and len(cleaned) > len("-deep-research"):
        return cleaned[: -len("-deep-research")], "deep_research"
    if lowered.endswith("-search") and len(cleaned) > len("-search"):
        return cleaned[: -len("-search")], "search"
    if lowered.endswith("-canvas") and len(cleaned) > len("-canvas"):
        return cleaned[: -len("-canvas")], "canvas"
    return cleaned, None
