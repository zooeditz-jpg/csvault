"""Posting history that survives between GitHub runs (committed to the repo)."""
from __future__ import annotations

import datetime as dt
import json
import tempfile
from pathlib import Path

PATH = Path("state/history.json")


def load(path: Path = PATH) -> list[dict]:
    # A damaged file raises on purpose: posting blind could create duplicates.
    return json.loads(path.read_text()) if path.exists() else []


def already_posted(key: str, path: Path = PATH) -> bool:
    return any(item["key"] == key for item in load(path))


def record(key: str, media_id: str, caption: str, path: Path = PATH) -> None:
    items = load(path)
    items.append({"key": key, "media_id": media_id, "caption": caption,
                  "posted_at": dt.datetime.now(dt.timezone.utc).isoformat()})
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=1))
    tmp.replace(path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        test = Path(folder) / "history.json"
        assert not already_posted("a", test)
        record("a", "1", "#ad test", test)
        assert already_posted("a", test)
    print("state self-test OK")
