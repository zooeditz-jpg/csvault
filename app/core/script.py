"""Writes one reel script using only approved claims."""
from __future__ import annotations

import random
import re
import time
from pathlib import Path

import yaml

from app.core.llm import LLMMessage, chat_json
from app.core.log import log

BANNED = re.compile(
    r"\d|\$|\b(earn\w*|money|income|profit\w*|rich|free|guarantee\w*|passive|sales?)\b",
    re.I,
)

# Used when the AI service is busy
BACKUP_HOOKS = [
    "Still typing long prompts into Claude?",
    "Why does AI give you walls of text?",
    "Tired of starting from a blank chat?",
    "Got text when you wanted a file?",
    "Rewriting the same prompt again and again?",
    "Does every AI answer look different?",
    "Bought prompt packs you never open?",
]


def _ai_hook(prompt: str) -> str | None:
    for wait in (20, 60, 0):
        try:
            data = chat_json([LLMMessage(role="user", content=prompt)])
            hook = str(data.get("hook", "")).strip()
            if hook and len(hook.split()) <= 12 and not BANNED.search(hook):
                return hook
        except Exception as e:  # noqa: BLE001 - busy or bad reply
            log.warning("hook attempt failed: %s", e)
        time.sleep(wait)
    return None


def write_script() -> dict:
    seed = yaml.safe_load(Path("seed.yaml").read_text())
    config = yaml.safe_load(Path("config.yaml").read_text())
    disclosure = config["video"]["disclosure_text"]

    picked = random.sample(seed["approved_claims"], 3)
    prompt = (
        "Write an original hook for a short Instagram reel, maximum 10 words. "
        "Make it a question about a common frustration when using AI. "
        "No numbers, no product claims, no money or results promises.\n"
        f"The video is about these facts: {' '.join(picked)}\n"
        'Reply only with JSON: {"hook": "..."}'
    )
    hook = _ai_hook(prompt) or random.choice(BACKUP_HOOKS)

    caption = "\n\n".join([
        f"#ad {disclosure}",
        hook,
        "\n".join(picked),
        "Find the link in my bio.",
        "#ClaudeAI #AItools #DigitalProducts",
    ])
    return {"hook": hook, "lines": picked, "caption": caption}
