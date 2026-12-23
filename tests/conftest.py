"""Shared pytest fixtures/helpers for AI2ID Studio tests."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.models import AiDocument  # noqa: E402


def build_ai_dict(
    layers: list[dict[str, Any]],
    *,
    artboard_rect: tuple[float, float, float, float] = (0.0, 0.0, 600.0, -400.0),
    color_space: str = "CMYK",
    name: str = "synthetic.ai",
) -> dict[str, Any]:
    x1, y1, x2, y2 = artboard_rect
    w, h = abs(x2 - x1), abs(y2 - y1)
    return {
        "schemaVersion": "1.0",
        "generator": {"application": "ai-to-id", "component": "tests"},
        "source": {
            "path": "C:/synthetic/" + name,
            "name": name,
            "application": "Adobe Illustrator",
            "applicationVersion": "30.8.2",
            "documentColorSpace": color_space,
            "rulerUnits": "Points",
            "width": w,
            "height": h,
            "artboards": [{"index": 0, "name": "Artboard 1", "rect": list(artboard_rect), "width": w, "height": h, "active": True}],
            "activeArtboard": 0,
        },
        "coordinateSystem": {"units": "points", "yAxis": "up", "artboardIndex": 0, "artboardRect": list(artboard_rect)},
        "layers": layers,
        "summary": {},
        "warnings": [],
        "errors": [],
        "ok": True,
    }


def layer(items: list[dict[str, Any]], *, name: str = "Layer 1", visible: bool = True, locked: bool = False, printable: bool = True, index: int = 0) -> dict[str, Any]:
    return {"index": index, "name": name, "visible": visible, "locked": locked, "printable": printable, "opacity": 100, "blendMode": "NORMAL", "items": items}


def char_attrs(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "font": "ArialMT",
        "fontFamily": "Arial",
        "fontStyle": "Regular",
        "size": 12.0,
        "horizontalScale": 100.0,
        "verticalScale": 100.0,
        "tracking": 0.0,
        "kerning": None,
        "kerningMethod": "Metrics",
        "baselineShift": 0.0,
        "leading": 14.4,
        "autoLeading": True,
        "fill": {"type": "cmyk", "values": [0, 0, 0, 100]},
        "stroke": {"type": "none"},
        "strokeWeight": None,
        "underline": False,
        "strikeThrough": False,
        "rotation": 0.0,
        "capitalization": "NORMALCAPS",
        "language": "English: USA",
        "ligature": True,
        "discretionaryLigature": False,
        "contextualLigature": True,
        "noBreak": False,
        "digitSet": "DEFAULTDIGITS",
        "dirOverride": "DEFAULT_DIRECTION",
        "baselineDirection": "DEFAULT_DIRECTION",
        "alignment": "LEFT",
        "overprintFill": False,
        "overprintStroke": False,
    }
    base.update(overrides)
    return base


def run(start: int, text: str, attrs: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"start": start, "end": start + len(text) - 1, "text": text, "attributes": attrs or char_attrs()}


def para_attrs(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "justification": "LEFT",
        "paragraphDirection": "LEFT_TO_RIGHT_DIRECTION",
        "leadingType": "AUTO",
        "composerEngine": "optycaComposer",
        "kashidaWidth": None,
        "firstLineIndent": 0.0,
        "leftIndent": 0.0,
        "rightIndent": 0.0,
        "spaceBefore": 0.0,
        "spaceAfter": 0.0,
        "autoLeadingAmount": 120.0,
        "hyphenation": False,
        "hyphenationZone": 0.0,
        "minimumHyphenatedWordSize": 0,
        "minimumBeforeHyphen": 0,
        "minimumAfterHyphen": 0,
        "everyLineComposer": False,
        "romanHanging": False,
    }
    base.update(overrides)
    return base


@pytest.fixture
def make_doc():
    def _make(layers: list[dict[str, Any]], **kwargs: Any) -> AiDocument:
        return AiDocument.from_dict(build_ai_dict(layers, **kwargs))

    return _make
