from __future__ import annotations

import re
from pathlib import Path


INVALID_CHARS = r"[\\/:*?\"<>|]"


def ensure_dir(path: str) -> Path:
    target = Path(path)
    target.mkdir(parents=True, exist_ok=True)
    return target


def sanitize_component(value: str) -> str:
    text = (value or "全部").strip()
    if not text:
        text = "全部"
    text = re.sub(INVALID_CHARS, "_", text)
    return text
