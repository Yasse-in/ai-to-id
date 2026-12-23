"""Strict UTF-8 JSON helpers with atomic writes."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


class JsonIoError(Exception):
    pass


def read_json(path: str | os.PathLike) -> Any:
    p = Path(path)
    if not p.exists():
        raise JsonIoError(f"JSON file not found: {p}")
    try:
        raw = p.read_bytes()
    except OSError as exc:
        raise JsonIoError(f"Cannot read {p}: {exc}") from exc
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise JsonIoError(f"{p.name} is not valid UTF-8: {exc}") from exc
    if not text.strip():
        raise JsonIoError(f"{p.name} is empty")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise JsonIoError(f"{p.name} contains invalid JSON: {exc}") from exc


def write_json(path: str | os.PathLike, data: Any) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=False)
    fd, tmp = tempfile.mkstemp(prefix=p.name + ".", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, p)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return p


def write_text_atomic(path: str | os.PathLike, text: str, encoding: str = "utf-8") -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=p.name + ".", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, p)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return p
