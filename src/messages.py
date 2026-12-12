"""Build OpenAI-style chat messages for the helper and batch paths.

The official chat template is applied by vLLM, not by this module.
"""

from __future__ import annotations

from typing import Any

from .config import ResolvedConfig
from .media import MediaItem, to_data_url


def helper_messages(prompt: str, items: list[MediaItem]) -> list[dict[str, Any]]:
    """One user message with one or more images plus the helper/preset text."""
    parts: list[dict[str, Any]] = []
    for item in items:
        parts.append({"type": "image_url", "image_url": {"url": to_data_url(item.path)}})
    parts.append({"type": "text", "text": prompt})
    return [{"role": "user", "content": parts}]


def messages_with_resolved_images(
    messages: list[dict[str, Any]],
    replacements: dict[str, str],
) -> list[dict[str, Any]]:
    """Replace http(s)/original image_url values with local data-URLs.

    ``replacements`` maps the original URL to a local file path.
    """
    out: list[dict[str, Any]] = []
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, str):
            out.append({"role": msg["role"], "content": content})
            continue
        parts: list[dict[str, Any]] = []
        for part in content:
            if part.get("type") == "image_url":
                url = part["image_url"]["url"]
                path = replacements.get(url)
                if path:
                    parts.append({"type": "image_url", "image_url": {"url": to_data_url(path)}})
                else:
                    parts.append(part)
            else:
                parts.append(part)
        out.append({"role": msg["role"], "content": parts})
    return out


def collect_message_image_urls(messages: list[dict[str, Any]]) -> list[str]:
    urls: list[str] = []
    for msg in messages:
        content = msg.get("content")
        if not isinstance(content, list):
            continue
        for part in content:
            if part.get("type") == "image_url":
                url = (part.get("image_url") or {}).get("url")
                if url:
                    urls.append(url)
    return urls


def build_inference_messages(cfg: ResolvedConfig, items: list[MediaItem]) -> list[dict[str, Any]]:
    if cfg.messages:
        replacements: dict[str, str] = {}
        # Match resolved items back to the original URLs in order of appearance.
        originals = collect_message_image_urls(cfg.messages)
        # items may include extra PDF pages; map 1:1 when possible, otherwise
        # append leftover pages to the last user message later.
        used = 0
        for url in originals:
            if used < len(items):
                replacements[url] = items[used].path
                used += 1
        built = messages_with_resolved_images(cfg.messages, replacements)
        leftover = items[used:]
        if leftover:
            # PDF exploded into extra pages — append them to the last user message.
            extra = [{"type": "image_url", "image_url": {"url": to_data_url(it.path)}} for it in leftover]
            appended = False
            for msg in reversed(built):
                if msg.get("role") == "user":
                    if isinstance(msg["content"], str):
                        msg["content"] = extra + [{"type": "text", "text": msg["content"]}]
                    else:
                        # keep text parts at the end
                        text_parts = [p for p in msg["content"] if p.get("type") == "text"]
                        other = [p for p in msg["content"] if p.get("type") != "text"]
                        msg["content"] = other + extra + text_parts
                    appended = True
                    break
            if not appended:
                built.append({"role": "user", "content": extra})
        return built
    return helper_messages(cfg.prompt_text, items)
