"""Persistent application settings."""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from . import paths

log = logging.getLogger(__name__)

LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")
LANGUAGES = ("en", "ar")


@dataclass
class AppConfig:
    illustrator_exe: str = ""
    indesign_exe: str = ""
    default_output_dir: str = ""
    workspace_dir: str = ""
    language: str = "en"
    log_level: str = "INFO"
    auto_open_result: bool = False
    export_images: bool = True
    image_scale_percent: int = 200
    max_recent: int = 8

    # ------------------------------------------------------------------ load/save
    @classmethod
    def load(cls, path: Path | None = None) -> "AppConfig":
        path = Path(path) if path is not None else paths.config_path()
        cfg = cls()
        try:
            if path.exists():
                raw = json.loads(path.read_text(encoding="utf-8"))
                data = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
                for k, v in data.items():
                    if k == "image_scale_percent":
                        try:
                            v = max(50, min(400, int(v)))
                        except (TypeError, ValueError):
                            continue
                    if k == "language" and v not in LANGUAGES:
                        v = "en"
                    if k == "log_level" and v not in LOG_LEVELS:
                        v = "INFO"
                    setattr(cfg, k, v)
        except Exception as exc:  # corrupt config must never crash startup
            log.warning("Could not read config %s: %s — using defaults", path, exc)
        if not cfg.workspace_dir:
            cfg.workspace_dir = str(paths.default_workspace_root())
        if not cfg.default_output_dir:
            cfg.default_output_dir = str(Path.home() / "Documents" / "ai-to-id")
        return cfg

    def save(self, path: Path | None = None) -> None:
        path = Path(path) if path is not None else paths.config_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as exc:
            log.error("Could not save config %s: %s", path, exc)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RecentEntry:
    source_path: str
    output_path: str = ""
    when: str = ""
    status: str = ""
    frames: int = 0
    chars: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class RecentStore:
    def __init__(self, path: Path | None = None, limit: int = 8) -> None:
        self.path = Path(path) if path is not None else paths.recent_path()
        self.limit = limit
        self.entries: list[RecentEntry] = []
        self.load()

    def load(self) -> None:
        self.entries = []
        try:
            if self.path.exists():
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                for item in raw if isinstance(raw, list) else []:
                    if isinstance(item, dict) and item.get("source_path"):
                        self.entries.append(
                            RecentEntry(
                                source_path=str(item.get("source_path", "")),
                                output_path=str(item.get("output_path", "")),
                                when=str(item.get("when", "")),
                                status=str(item.get("status", "")),
                                frames=int(item.get("frames", 0) or 0),
                                chars=int(item.get("chars", 0) or 0),
                            )
                        )
        except Exception as exc:
            log.warning("Could not read recent list: %s", exc)
            self.entries = []

    def record(self, entry: RecentEntry) -> None:
        self.entries = [e for e in self.entries if e.source_path.lower() != entry.source_path.lower()]
        self.entries.insert(0, entry)
        self.entries = self.entries[: self.limit]
        self.save()

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps([e.to_dict() for e in self.entries], ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError as exc:
            log.warning("Could not save recent list: %s", exc)

    def clear(self) -> None:
        self.entries = []
        self.save()
