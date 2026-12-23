"""Filesystem locations for ai-to-id (portable and PyInstaller-aware)."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    """Root that contains bundled read-only resources (adapters, assets, schemas)."""
    if is_frozen():
        # PyInstaller one-folder / one-file extraction dir
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def adapters_dir() -> Path:
    return resource_root() / "adapters"


def schemas_dir() -> Path:
    return resource_root() / "schemas"


def ui_assets_dir() -> Path:
    return resource_root() / "assets"


def app_data_dir() -> Path:
    """Writable per-user data directory."""
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    p = Path(base) / "ai-to-id"
    p.mkdir(parents=True, exist_ok=True)
    return p


def default_workspace_root() -> Path:
    """Default workspace. Prefers a folder next to the executable/project,
    falling back to the per-user data folder when that location is read-only."""
    candidate = (
        Path(sys.executable).resolve().parent / "workspace"
        if is_frozen()
        else Path(__file__).resolve().parent.parent / "workspace"
    )
    try:
        candidate.mkdir(parents=True, exist_ok=True)
        return candidate
    except OSError:
        fallback = app_data_dir() / "workspace"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def logs_dir() -> Path:
    p = app_data_dir() / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def config_path() -> Path:
    return app_data_dir() / "config.json"


def recent_path() -> Path:
    return app_data_dir() / "recent.json"
