"""Writes one reel script using only approved claims."""
from __future__ import annotations

import random
import re
from pathlib import Path

import yaml

from app.core.llm import LLMMessage, chat_json

BANNED = re.compile(
    r"\d|\$|\b(earn\w*|money|income|profit\w*|rich|free|guarantee\w*|passive|sales?)\b",
    re.I,
)


def write_script() -> dict:
    seed = yaml.safe_load(Path("seed.yaml").read_text())
    config = yaml.safe_load(Path("config.yaml").read_text())
    claims = seed["approved_claims"]
    disclosure = config["video"]["disclosure_text"]

    picked = random.sample(claims, 3)
    prompt = (
        "Write an original hook for a short Instagram reel, maximum 10 words. "
        "Make it a question about a common frustration when using AI. "
        "No numbers, no product claims, no money or results promises.\n"
        f"The video is about these facts: {' '.join(picked)}\n"
        'Reply only with JSON: {"hook": "..."}'
    )

    for _ in range(3):
        data = chat_json([LLMMessage(role="user", content=prompt)])
        hook = str(data.get("hook", "")).strip()
        if hook and len(hook.split()) <= 12 and not BANNED.search(hook):
            break
    else:
        raise RuntimeError("Could not get a safe hook after 3 tries")

    caption = "\n\n".join([
        f"#ad {disclosure}",
        hook,
        "\n".join(picked),
        "Find the link in my bio.",
        "#ClaudeAI #AItools #DigitalProducts",
    ])
    return {"hook": hook, "lines": picked, "caption": caption}
