"""Ollama 채팅 호출 (BC-3 · adapter)."""

from __future__ import annotations

import requests

from ...shared.config import OLLAMA

DEFAULT_OPTIONS = {"num_ctx": 8192, "temperature": 0}


def chat(model: str, messages: list[dict], tools: list[dict] | None = None, options: dict | None = None) -> dict:
    """응답 메시지(dict)를 돌려준다. 도구를 부르면 message["tool_calls"]가 있다."""
    body = {"model": model, "messages": messages, "stream": False, "think": False,
            "options": options or DEFAULT_OPTIONS}
    if tools is not None:
        body["tools"] = tools
    r = requests.post(f"{OLLAMA}/api/chat", json=body, timeout=600)
    r.raise_for_status()
    return r.json()["message"]
