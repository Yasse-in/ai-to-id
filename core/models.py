"""Explicit Python models for the AI2ID intermediate data format (schema 1.0).

Nothing in the application passes raw Illustrator / InDesign COM objects
around: the Illustrator adapter serialises a JSON document, this module parses
it into typed dataclasses, and the conversion engine consumes only these
models. ``to_dict`` produces the exact JSON shape again (round-trip safe).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterator

from .colors import Color
from .coordinates import CoordinateSystemInfo


# ============================================================================
# Issues
# ============================================================================
@dataclass
class Issue:
    code: str
    message: str
    item_id: str | None = None
    severity: str = "warning"  # warning | error | info
    phase: str = "general"  # pipeline phase that raised the issue (not serialized in plan files)

    @classmethod
    def from_dict(cls, d: dict[str, Any], severity: str = "warning") -> "Issue":
        return cls(
            code=str(d.get("code", "")),
            message=str(d.get("message", "")),
            item_id=d.get("itemId"),
            severity=str(d.get("severity", severity)),
        )

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "itemId": self.item_id}


# ============================================================================
# Items
# ============================================================================
@dataclass
class BaseItem:
    id: str
    type: str
    index: int = 0
    name: str = ""
    bounds: tuple[float, float, float, float] | None = None
    hidden: bool = False
    locked: bool = False
    opacity: float = 100.0
    blend_mode: str = "NORMAL"
    matrix: list[float] | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def base_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "id": self.id,
            "type": self.type,
            "index": self.index,
            "name": self.name,
            "bounds": list(self.bounds) if self.bounds else None,
            "hidden": self.hidden,
            "locked": self.locked,
            "opacity": self.opacity,
            "blendMode": self.blend_mode,
        }
        if self.matrix is not None:
            d["matrix"] = list(self.matrix)
        for k, v in self.extra.items():
            if k not in d:
                d[k] = v
        return d


@dataclass
class PathPoint:
    anchor: tuple[float, float]
    left: tuple[float, float]
    right: tuple[float, float]
    type: str = "CORNER"

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "PathPoint":
        return cls(
            anchor=(float(d["anchor"][0]), float(d["anchor"][1])),
            left=(float(d["left"][0]), float(d["left"][1])),
            right=(float(d["right"][0]), float(d["right"][1])),
            type=str(d.get("type", "CORNER")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {"anchor": list(self.anchor), "left": list(self.left), "right": list(self.right), "type": self.type}


@dataclass
class SubPath:
    index: int
    closed: bool
    points: list[PathPoint]
    evenodd: bool = False

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SubPath":
        return cls(
            index=int(d.get("index", 0)),
            closed=bool(d.get("closed", True)),
            points=[PathPoint.from_dict(p) for p in (d.get("points") or [])],
            evenodd=bool(d.get("evenodd", False)),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "closed": self.closed,
            "points": [p.to_dict() for p in self.points],
            "evenodd": self.evenodd,
        }


@dataclass
class PathItem(BaseItem):
    closed: bool = False
    points: list[PathPoint] = field(default_factory=list)
    fill: Color = field(default_factory=Color)
    stroke: Color = field(default_factory=Color)
    stroke_weight: float | None = None
    stroke_cap: str = "BUTTENDCAP"
    stroke_join: str = "MITERENDJOIN"
    miter_limit: float | None = None
    dashes: list[float] = field(default_factory=list)
    evenodd: bool = False
    filled: bool = False
    stroked: bool = False
    clipping: bool = False
    guides: bool = False

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "PathItem":
        return cls(
            id=str(d["id"]), type="path", index=int(d.get("index", 0)), name=str(d.get("name", "")),
            bounds=_bounds(d.get("bounds")), hidden=bool(d.get("hidden", False)), locked=bool(d.get("locked", False)),
            opacity=float(d.get("opacity", 100) or 0), blend_mode=str(d.get("blendMode", "NORMAL")),
            matrix=_matrix(d.get("matrix")),
            extra={k: v for k, v in d.items() if k in ("note",)},
            closed=bool(d.get("closed", False)),
            points=[PathPoint.from_dict(p) for p in (d.get("points") or [])],
            fill=Color.from_dict(d.get("fill")), stroke=Color.from_dict(d.get("stroke")),
            stroke_weight=_opt_float(d.get("strokeWeight")),
            stroke_cap=str(d.get("strokeCap", "BUTTENDCAP") or "BUTTENDCAP"),
            stroke_join=str(d.get("strokeJoin", "MITERENDJOIN") or "MITERENDJOIN"),
            miter_limit=_opt_float(d.get("miterLimit")),
            dashes=[float(x) for x in (d.get("dashes") or [])],
            evenodd=bool(d.get("evenodd", False)),
            filled=bool(d.get("filled", False)), stroked=bool(d.get("stroked", False)),
            clipping=bool(d.get("clipping", False)), guides=bool(d.get("guides", False)),
        )

    def to_dict(self) -> dict[str, Any]:
        d = self.base_dict()
        d.update({
            "closed": self.closed,
            "points": [p.to_dict() for p in self.points],
            "fill": self.fill.to_dict(),
            "stroke": self.stroke.to_dict(),
            "strokeWeight": self.stroke_weight,
            "strokeCap": self.stroke_cap,
            "strokeJoin": self.stroke_join,
            "miterLimit": self.miter_limit,
            "dashes": list(self.dashes),
            "evenodd": self.evenodd,
            "filled": self.filled,
            "stroked": self.stroked,
            "clipping": self.clipping,
            "guides": self.guides,
        })
        return d


@dataclass
class CompoundPathItem(BaseItem):
    sub_paths: list[SubPath] = field(default_factory=list)
    fill: Color = field(default_factory=Color)
    stroke: Color = field(default_factory=Color)
    stroke_weight: float | None = None
    stroke_cap: str = "BUTTENDCAP"
    stroke_join: str = "MITERENDJOIN"
    miter_limit: float | None = None
    dashes: list[float] = field(default_factory=list)
    evenodd: bool = False
    filled: bool = False
    stroked: bool = False

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "CompoundPathItem":
        return cls(
            id=str(d["id"]), type="compoundPath", index=int(d.get("index", 0)), name=str(d.get("name", "")),
            bounds=_bounds(d.get("bounds")), hidden=bool(d.get("hidden", False)), locked=bool(d.get("locked", False)),
            opacity=float(d.get("opacity", 100) or 0), blend_mode=str(d.get("blendMode", "NORMAL")),
            matrix=_matrix(d.get("matrix")),
            sub_paths=[SubPath.from_dict(s) for s in (d.get("subPaths") or [])],
            fill=Color.from_dict(d.get("fill")), stroke=Color.from_dict(d.get("stroke")),
            stroke_weight=_opt_float(d.get("strokeWeight")),
            stroke_cap=str(d.get("strokeCap", "BUTTENDCAP") or "BUTTENDCAP"),
            stroke_join=str(d.get("strokeJoin", "MITERENDJOIN") or "MITERENDJOIN"),
            miter_limit=_opt_float(d.get("miterLimit")),
            dashes=[float(x) for x in (d.get("dashes") or [])],
            evenodd=bool(d.get("evenodd", False)),
            filled=bool(d.get("filled", False)), stroked=bool(d.get("stroked", False)),
        )

    def to_dict(self) -> dict[str, Any]:
        d = self.base_dict()
        d.update({
            "subPaths": [s.to_dict() for s in self.sub_paths],
            "fill": self.fill.to_dict(),
            "stroke": self.stroke.to_dict(),
            "strokeWeight": self.stroke_weight,
            "strokeCap": self.stroke_cap,
            "strokeJoin": self.stroke_join,
            "miterLimit": self.miter_limit,
            "dashes": list(self.dashes),
            "evenodd": self.evenodd,
            "filled": self.filled,
            "stroked": self.stroked,
        })
        return d


@dataclass
class TextRun:
    start: int
    end: int
    text: str
    attributes: dict[str, Any] = field(default_factory=dict)
    truncated: bool = False

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "TextRun":
        return cls(
            start=int(d.get("start", 0)),
            end=int(d.get("end", 0)),
            text=str(d.get("text", "")),
            attributes=dict(d.get("attributes") or {}),
            truncated=bool(d.get("truncated", False)),
        )

    def to_dict(self) -> dict[str, Any]:
        d = {"start": self.start, "end": self.end, "text": self.text, "attributes": self.attributes}
        if self.truncated:
            d["truncated"] = True
        return d


@dataclass
class TextParagraph:
    index: int
    text: str
    length: int
    attributes: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "TextParagraph":
        return cls(
            index=int(d.get("index", 0)),
            text=str(d.get("text", "")),
            length=int(d.get("length", 0)),
            attributes=dict(d.get("attributes") or {}),
        )

    def to_dict(self) -> dict[str, Any]:
        return {"index": self.index, "text": self.text, "length": self.length, "attributes": self.attributes}


@dataclass
class TextItem(BaseItem):
    text_type: str = "point"  # point | area | path
    contents: str = ""
    characters: int = 0
    anchor: tuple[float, float] | None = None
    paragraphs: list[TextParagraph] = field(default_factory=list)
    runs: list[TextRun] = field(default_factory=list)
    primary_font: str = ""
    size: float | None = None
    paragraph_count: int = 0
    line_count: int = 0
    orientation: str = "HORIZONTAL"

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "TextItem":
        return cls(
            id=str(d["id"]), type="text", index=int(d.get("index", 0)), name=str(d.get("name", "")),
            bounds=_bounds(d.get("bounds")), hidden=bool(d.get("hidden", False)), locked=bool(d.get("locked", False)),
            opacity=float(d.get("opacity", 100) or 0), blend_mode=str(d.get("blendMode", "NORMAL")),
            matrix=_matrix(d.get("matrix")),
            text_type=str(d.get("textType", "point")),
            contents=str(d.get("contents", "")),
            characters=int(d.get("characters", len(str(d.get("contents", ""))))),
            anchor=(float(d["anchor"][0]), float(d["anchor"][1])) if d.get("anchor") else None,
            paragraphs=[TextParagraph.from_dict(p) for p in (d.get("paragraphs") or [])],
            runs=[TextRun.from_dict(r) for r in (d.get("runs") or [])],
            primary_font=str(d.get("primaryFont", "")),
            size=_opt_float(d.get("size")),
            paragraph_count=int(d.get("paragraphCount", 0)),
            line_count=int(d.get("lineCount", 0)),
            orientation=str(d.get("orientation", "HORIZONTAL")),
        )

    def to_dict(self) -> dict[str, Any]:
        d = self.base_dict()
        d.update({
            "textType": self.text_type,
            "contents": self.contents,
            "characters": self.characters,
            "anchor": list(self.anchor) if self.anchor else None,
            "paragraphs": [p.to_dict() for p in self.paragraphs],
            "runs": [r.to_dict() for r in self.runs],
            "primaryFont": self.primary_font,
            "size": self.size,
            "paragraphCount": self.paragraph_count,
            "lineCount": self.line_count,
            "orientation": self.orientation,
        })
        return d


@dataclass
class ImageItem(BaseItem):
    embedded: bool = True
    asset: str | None = None
    asset_error: str | None = None
    asset_scale: float | None = None
    pixel_width: float | None = None
    pixel_height: float | None = None
    image_color_space: str = ""
    channels: int | None = None
    bits_per_channel: int | None = None
    source_file: str | None = None
    file_exists: bool = False

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ImageItem":
        return cls(
            id=str(d["id"]), type=str(d.get("type", "raster")), index=int(d.get("index", 0)), name=str(d.get("name", "")),
            bounds=_bounds(d.get("bounds")), hidden=bool(d.get("hidden", False)), locked=bool(d.get("locked", False)),
            opacity=float(d.get("opacity", 100) or 0), blend_mode=str(d.get("blendMode", "NORMAL")),
            matrix=_matrix(d.get("matrix")),
            embedded=bool(d.get("embedded", True)),
            asset=d.get("asset"), asset_error=d.get("assetError"), asset_scale=_opt_float(d.get("assetScale")),
            pixel_width=_opt_float(d.get("pixelWidth")), pixel_height=_opt_float(d.get("pixelHeight")),
            image_color_space=str(d.get("imageColorSpace", "")),
            channels=_opt_int(d.get("channels")), bits_per_channel=_opt_int(d.get("bitsPerChannel")),
            source_file=d.get("file"), file_exists=bool(d.get("fileExists", False)),
        )

    def to_dict(self) -> dict[str, Any]:
        d = self.base_dict()
        d.update({
            "embedded": self.embedded,
            "asset": self.asset,
            "assetError": self.asset_error,
            "assetScale": self.asset_scale,
            "pixelWidth": self.pixel_width,
            "pixelHeight": self.pixel_height,
            "imageColorSpace": self.image_color_space,
            "channels": self.channels,
            "bitsPerChannel": self.bits_per_channel,
            "file": self.source_file,
            "fileExists": self.file_exists,
        })
        return d


@dataclass
class GroupItem(BaseItem):
    clipped: bool = False
    children: list["BaseItem"] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "GroupItem":
        return cls(
            id=str(d["id"]), type="group", index=int(d.get("index", 0)), name=str(d.get("name", "")),
            bounds=_bounds(d.get("bounds")), hidden=bool(d.get("hidden", False)), locked=bool(d.get("locked", False)),
            opacity=float(d.get("opacity", 100) or 0), blend_mode=str(d.get("blendMode", "NORMAL")),
            matrix=_matrix(d.get("matrix")),
            clipped=bool(d.get("clipped", False)),
            children=[item_from_dict(c) for c in (d.get("children") or [])],
        )

    def to_dict(self) -> dict[str, Any]:
        d = self.base_dict()
        d.update({"clipped": self.clipped, "children": [c.to_dict() for c in self.children]})
        return d


@dataclass
class UnsupportedItem(BaseItem):
    illustrator_type: str = ""

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "UnsupportedItem":
        return cls(
            id=str(d["id"]), type="unsupported", index=int(d.get("index", 0)), name=str(d.get("name", "")),
            bounds=_bounds(d.get("bounds")), hidden=bool(d.get("hidden", False)), locked=bool(d.get("locked", False)),
            opacity=float(d.get("opacity", 100) or 0), blend_mode=str(d.get("blendMode", "NORMAL")),
            matrix=_matrix(d.get("matrix")),
            illustrator_type=str(d.get("illustratorType", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        d = self.base_dict()
        d["illustratorType"] = self.illustrator_type
        return d


def item_from_dict(d: dict[str, Any]) -> BaseItem:
    t = str(d.get("type", ""))
    if t == "path":
        return PathItem.from_dict(d)
    if t == "compoundPath":
        return CompoundPathItem.from_dict(d)
    if t == "group":
        return GroupItem.from_dict(d)
    if t == "text":
        return TextItem.from_dict(d)
    if t in ("raster", "placed"):
        return ImageItem.from_dict(d)
    return UnsupportedItem.from_dict(d)


# ============================================================================
# Document
# ============================================================================
@dataclass
class Artboard:
    index: int
    name: str
    rect: tuple[float, float, float, float]
    width: float
    height: float
    active: bool = False

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Artboard":
        r = d.get("rect") or [0, 0, 0, 0]
        return cls(
            index=int(d.get("index", 0)), name=str(d.get("name", "")),
            rect=(float(r[0]), float(r[1]), float(r[2]), float(r[3])),
            width=float(d.get("width", abs(float(r[2]) - float(r[0])))),
            height=float(d.get("height", abs(float(r[1]) - float(r[3])))),
            active=bool(d.get("active", False)),
        )

    def to_dict(self) -> dict[str, Any]:
        return {"index": self.index, "name": self.name, "rect": list(self.rect), "width": self.width, "height": self.height, "active": self.active}


@dataclass
class SourceInfo:
    path: str
    name: str
    application: str = "Adobe Illustrator"
    application_version: str = ""
    document_color_space: str = "CMYK"
    ruler_units: str = ""
    width: float = 0.0
    height: float = 0.0
    active_artboard: int = 0
    artboards: list[Artboard] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SourceInfo":
        abs_ = [Artboard.from_dict(a) for a in (d.get("artboards") or [])]
        return cls(
            path=str(d.get("path", "")), name=str(d.get("name", "")),
            application=str(d.get("application", "Adobe Illustrator")),
            application_version=str(d.get("applicationVersion", "")),
            document_color_space=str(d.get("documentColorSpace", "CMYK")),
            ruler_units=str(d.get("rulerUnits", "")),
            width=float(d.get("width", 0) or 0), height=float(d.get("height", 0) or 0),
            active_artboard=int(d.get("activeArtboard", 0) or 0), artboards=abs_,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path, "name": self.name, "application": self.application,
            "applicationVersion": self.application_version, "documentColorSpace": self.document_color_space,
            "rulerUnits": self.ruler_units, "width": self.width, "height": self.height,
            "artboards": [a.to_dict() for a in self.artboards], "artboardCount": len(self.artboards),
            "activeArtboard": self.active_artboard,
        }


@dataclass
class Layer:
    index: int
    name: str
    visible: bool = True
    locked: bool = False
    printable: bool = True
    opacity: float = 100.0
    blend_mode: str = "NORMAL"
    items: list[BaseItem] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Layer":
        return cls(
            index=int(d.get("index", 0)), name=str(d.get("name", "")),
            visible=bool(d.get("visible", True)), locked=bool(d.get("locked", False)),
            printable=bool(d.get("printable", True)), opacity=float(d.get("opacity", 100) or 0),
            blend_mode=str(d.get("blendMode", "NORMAL")),
            items=[item_from_dict(i) for i in (d.get("items") or [])],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index, "name": self.name, "visible": self.visible, "locked": self.locked,
            "printable": self.printable, "opacity": self.opacity, "blendMode": self.blend_mode,
            "items": [i.to_dict() for i in self.items],
        }


@dataclass
class AiDocument:
    schema_version: str = "1.0"
    generator: dict[str, Any] = field(default_factory=dict)
    source: SourceInfo | None = None
    coordinate_system: CoordinateSystemInfo | None = None
    layers: list[Layer] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)
    warnings: list[Issue] = field(default_factory=list)
    errors: list[Issue] = field(default_factory=list)
    ok: bool = False

    # ------------------------------------------------------------------ parse
    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "AiDocument":
        cs_raw = d.get("coordinateSystem") or {}
        rect = cs_raw.get("artboardRect") or [0, 0, 0, 0]
        cs = CoordinateSystemInfo(
            artboard_rect=(float(rect[0]), float(rect[1]), float(rect[2]), float(rect[3])),
            units=str(cs_raw.get("units", "points")),
            y_axis=str(cs_raw.get("yAxis", "up")),
        )
        return cls(
            schema_version=str(d.get("schemaVersion", "")),
            generator=dict(d.get("generator") or {}),
            source=SourceInfo.from_dict(d["source"]) if d.get("source") else None,
            coordinate_system=cs,
            layers=[Layer.from_dict(l) for l in (d.get("layers") or [])],
            summary=dict(d.get("summary") or {}),
            warnings=[Issue.from_dict(w, "warning") for w in (d.get("warnings") or [])],
            errors=[Issue.from_dict(e, "error") for e in (d.get("errors") or [])],
            ok=bool(d.get("ok", False)),
        )

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "schemaVersion": self.schema_version,
            "generator": self.generator,
            "source": self.source.to_dict() if self.source else None,
            "coordinateSystem": None,
            "layers": [l.to_dict() for l in self.layers],
            "summary": self.summary,
            "warnings": [w.to_dict() for w in self.warnings],
            "errors": [e.to_dict() for e in self.errors],
            "ok": self.ok,
        }
        if self.coordinate_system:
            cs = self.coordinate_system
            d["coordinateSystem"] = {
                "units": cs.units, "yAxis": cs.y_axis, "artboardIndex": self.source.active_artboard if self.source else 0,
                "artboardRect": list(cs.artboard_rect), "documentWidth": cs.width, "documentHeight": cs.height,
            }
        return d

    # ------------------------------------------------------------------ queries
    def iter_items(self) -> Iterator[tuple[int, BaseItem]]:
        """Yield ``(layer_index, item)`` depth-first in paint order."""

        def walk(layer_index: int, items: list[BaseItem]):
            for it in items:
                yield layer_index, it
                if isinstance(it, GroupItem):
                    yield from walk(layer_index, it.children)

        for layer in self.layers:
            yield from walk(layer.index, layer.items)

    def text_items(self) -> list[TextItem]:
        return [it for _, it in self.iter_items() if isinstance(it, TextItem)]

    def image_items(self) -> list[ImageItem]:
        return [it for _, it in self.iter_items() if isinstance(it, ImageItem)]

    def path_items(self) -> list[BaseItem]:
        return [it for _, it in self.iter_items() if isinstance(it, (PathItem, CompoundPathItem))]

    def unsupported_items(self) -> list[UnsupportedItem]:
        return [it for _, it in self.iter_items() if isinstance(it, UnsupportedItem)]

    def all_text(self) -> str:
        return "".join(t.contents for t in self.text_items())

    def font_usage(self) -> dict[str, dict[str, Any]]:
        """Map font identity -> {postscript, family, style, characters, frames}."""
        usage: dict[str, dict[str, Any]] = {}
        seen_pairs: set[tuple[str, str]] = set()
        for t in self.text_items():
            for run in t.runs:
                a = run.attributes
                ps = str(a.get("font", ""))
                key = (ps or (str(a.get("fontFamily", "")) + "|" + str(a.get("fontStyle", "")))).strip().lower()
                rec = usage.setdefault(
                    key,
                    {"postscript": ps, "family": str(a.get("fontFamily", "")), "style": str(a.get("fontStyle", "")), "characters": 0, "frames": 0},
                )
                rec["characters"] += len(run.text)
                if (key, t.id) not in seen_pairs:
                    seen_pairs.add((key, t.id))
                    rec["frames"] += 1
        return usage


# ----------------------------------------------------------------------------
# small parsing helpers
# ----------------------------------------------------------------------------
def _bounds(v: Any) -> tuple[float, float, float, float] | None:
    if not v or len(v) < 4:
        return None
    return (float(v[0]), float(v[1]), float(v[2]), float(v[3]))


def _matrix(v: Any) -> list[float] | None:
    if not v or len(v) < 6:
        return None
    try:
        return [float(x) for x in v[:6]]
    except (TypeError, ValueError):
        return None


def _opt_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _opt_int(v: Any) -> int | None:
    if v is None:
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None
