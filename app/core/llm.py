"""Provider-agnostic LLM adapter. Swap providers in config.yaml (llm.provider).

The rest of the codebase ONLY imports `chat()` / `chat_json()` from here.

Providers:
  zai       - Z.AI OpenAI-compatible endpoint (default in this sandbox)
  openai    - api.openai.com
  anthropic - Messages API
  dummy     - deterministic stub for tests/offline; never called in prod paths
"""
from __future__ import annotations

import json
import re

import httpx
from pydantic import BaseModel

from app.core.config import settings
from app.core.log import log


class LLMMessage(BaseModel):
    role: str          # system | user | assistant
    content: str


class LLMError(RuntimeError):
    pass


def _endpoint() -> tuple[str, str]:
    """Return (base_url, model) for the configured provider."""
    p = settings.llm.provider
    base = settings.llm.base_url.rstrip("/")
    if p == "zai":
        base = base or "https://api.z.ai/api/paas/v4"
    elif p == "openai":
        base = base or "https://api.openai.com/v1"
    elif p == "anthropic":
        base = base or "https://api.anthropic.com"
    return base, settings.llm.model


def chat(messages: list[LLMMessage], temperature: float | None = None) -> str:
    """Single completion -> plain text."""
    provider = settings.llm.provider
    temp = temperature if temperature is not None else settings.llm.temperature

    if provider == "dummy":
        return "DUMMY LLM RESPONSE (offline stub)"

    base, model = _endpoint()
    if provider == "anthropic":
        sys_msgs = [m.content for m in messages if m.role == "system"]
        rest = [m.model_dump(exclude={"role"}) for m in messages if m.role != "system"]
        body = {
            "model": model, "max_tokens": settings.llm.max_tokens,
            "temperature": temp, "messages": rest,
            **({"system": "\n".join(sys_msgs)} if sys_msgs else {}),
        }
        r = httpx.post(f"{base}/v1/messages", json=body, headers={
            "x-api-key": settings.llm.api_key,
            "anthropic-version": "2023-06-01"}, timeout=120)
    else:  # zai / openai -> OpenAI-compatible chat/completions
        body = {
            "model": model, "temperature": temp,
            "max_tokens": settings.llm.max_tokens,
            "messages": [m.model_dump() for m in messages],
        }
        r = httpx.post(f"{base}/chat/completions", json=body, headers={
            "Authorization": f"Bearer {settings.llm.api_key}",
        }, timeout=120)

    if r.status_code != 200:
        log.error("llm provider %s error %s: %s", provider, r.status_code, r.text[:300])
        raise LLMError(f"{provider} HTTP {r.status_code}")
    data = r.json()
    if provider == "anthropic":
        return data["content"][0]["text"]
    return data["choices"][0]["message"]["content"]


def chat_json(messages: list[LLMMessage], temperature: float | None = None) -> dict:
    """Completion expected to be JSON; strips markdown fences and parses."""
    text = chat(messages, temperature)
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.+?)```", text, re.S)
    if fenced:
        text = fenced.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise LLMError(f"model returned non-JSON: {e}; head={text[:120]}") from e
