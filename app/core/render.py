"""Turns a draft into a vertical video and sends it to Telegram."""
from __future__ import annotations

import html
import subprocess
from pathlib import Path

import httpx
import yaml
from playwright.sync_api import sync_playwright

from app.core.telegram import _env


def render(draft: dict) -> Path:
    cfg = yaml.safe_load(Path("config.yaml").read_text())["video"]
    w, h, fps = cfg["width"], cfg["height"], cfg["fps"]
    out = Path("output/videos")
    out.mkdir(parents=True, exist_ok=True)

    slides = [(draft["hook"], 4)] + [(line, 5) for line in draft["lines"]]
    slides.append((f"Find the link in my bio.\n\n{cfg['disclosure_text']}", 5))

    inputs, total = [], 0
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": w, "height": h})
        for i, (text, seconds) in enumerate(slides):
            page.set_content(
                "<body style='margin:0;height:100vh;display:flex;align-items:center;"
                "justify-content:center;background:#111827;color:#fff;"
                "font:bold 72px sans-serif;text-align:center'>"
                "<div style='padding:100px;white-space:pre-wrap'>"
                f"{html.escape(text)}</div></body>"
            )
            png = out / f"slide{i}.png"
            page.screenshot(path=str(png))
            inputs += ["-loop", "1", "-framerate", str(fps), "-t", str(seconds), "-i", str(png)]
            total += seconds
        browser.close()

    n = len(slides)
    joined = "".join(f"[{i}:v]" for i in range(n))
    video = out / "reel.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", *inputs,
         "-f", "lavfi", "-t", str(total), "-i", "anullsrc=r=44100:cl=stereo",
         "-filter_complex", f"{joined}concat=n={n}:v=1:a=0,format=yuv420p[v]",
         "-map", "[v]", "-map", f"{n}:a",
         "-c:v", "libx264", "-c:a", "aac", "-shortest", str(video)],
        check=True,
    )
    return video


def send_video(video: Path) -> None:
    url = f"https://api.telegram.org/bot{_env('TELEGRAM_BOT_TOKEN')}/sendVideo"
    try:
        with video.open("rb") as f:
            r = httpx.post(url, data={"chat_id": _env("TELEGRAM_CHAT_ID")},
                           files={"video": f}, timeout=300)
    except httpx.HTTPError as e:
        raise RuntimeError(f"Telegram upload failed: {type(e).__name__}") from None
    if r.status_code != 200:
        raise RuntimeError(f"Telegram HTTP {r.status_code}")
