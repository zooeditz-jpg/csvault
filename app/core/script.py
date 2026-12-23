"""Writes one reel script using only approved claims."""
from __future__ import annotations

import random
import re
import time
from datetime import date
from pathlib import Path

import yaml

from app.core.llm import LLMMessage, chat_json
from app.core.log import log

BANNED = re.compile(
    r"\d|\$|\b(earn\w*|money|income|profit\w*|rich|free|guarantee\w*|passive|sales?)\b",
    re.I,
)

# One style per day: (instruction for the AI, backup hooks if it is busy)
STYLES = [
    ("a question about a common frustration when using AI",
     ["Still typing long prompts into Claude?", "Got text when you wanted a file?"]),
    ("a short command telling the viewer to stop a bad habit",
     ["Stop writing giant prompts.", "Stop starting from a blank chat."]),
    ("a curiosity gap that hints at something most people miss",
     ["Most people use Claude the hard way.", "There is a shorter way to ask Claude."]),
    ("a mistake the viewer may be making",
     ["Your long prompt might be the problem.", "Saving prompts you never open again?"]),
    ("a line starting with POV",
     ["POV: you asked for a file, got paragraphs.", "POV: you are rewriting that prompt again."]),
    ("a contrast between prompts and finished files",
     ["Prompts give you text. You need files.", "Less prompting. More finished work."]),
    ("a direct call-out to digital product sellers or freelancers",
     ["Freelancers, still building every file by hand?", "Digital sellers, this one is for you."]),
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
    style, backups = STYLES[date.today().toordinal() % len(STYLES)]
    prompt = (
        "Write an original hook for a short Instagram reel, maximum 10 words. "
        f"Make it {style}. "
        "No numbers, no product claims, no money or results promises.\n"
        f"The video is about these facts: {' '.join(picked)}\n"
        'Reply only with JSON: {"hook": "..."}'
    )
    hook = _ai_hook(prompt) or random.choice(backups)

    caption = "\n\n".join([
        f"#ad {disclosure}",
        hook,
        "\n".join(picked),
        "Find the link in my bio.",
        "#ClaudeAI #AItools #DigitalProducts",
    ])
    return {"hook": hook, "lines": picked, "caption": caption}
