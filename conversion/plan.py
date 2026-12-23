"""Build an InDesign import plan from the extracted Illustrator model.

All coordinate conversion, color mapping and typography mapping happens here
in pure Python so it can be unit-tested without Adobe applications. The
resulting plan JSON is executed verbatim by ``adapters/indesign/import_id.jsx``.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

from app import APP_NAME
from core.arabic import contains_arabic, resolve_paragraph_direction
from core.colors import Color, to_indesign_spec
from core.coordinates import CoordinateTransform, matrix_rotation_degrees
from core.models import (
    AiDocument,
    BaseItem,
    CompoundPathItem,
    GroupItem,
    ImageItem,
    Issue,
    Layer,
    PathItem,
    TextItem,
    UnsupportedItem,
)

log = logging.getLogger(__name__)

PLAN_SCHEMA_VERSION = "1.0"

JUSTIFICATION_MAP = {
    "LEFT": "LEFT_ALIGN",
    "RIGHT": "RIGHT_ALIGN",
    "CENTER": "CENTER_ALIGN",
    "FULLJUSTIFY": "FULLY_JUSTIFIED",
    "FULLJUSTIFYLASTLINELEFT": "LEFT_JUSTIFIED",
    "FULLJUSTIFYLASTLINERIGHT": "RIGHT_JUSTIFIED",
    "FULLJUSTIFYLASTLINECENTER": "CENTER_JUSTIFIED",
    "FULLJUSTIFYLASTLINEFULL": "FULLY_JUSTIFIED",
}

CAPITALIZATION_MAP = {
    "NORMALCAPS": "NORMAL",
    "SMALLCAPS": "SMALL_CAPS",
    "ALLCAPS": "ALL_CAPS",
    "LOWERCASE": "LOWER_CASE",
}

DIGIT_SET_MAP = {
    "DEFAULTDIGITS": "DEFAULT_DIGITS",
    "DEFAULT_DIGITS": "DEFAULT_DIGITS",
    "ARABIC_DIGITS": "ARABIC_DIGITS",
    "ARABICDIGITS": "ARABIC_DIGITS",
    "HINDI_DIGITS": "HINDI_DIGITS",
    "FARSI_DIGITS": "FARSI_DIGITS",
    "FULL_FARSI_DIGITS": "FULL_FARSI_DIGITS",
}

CHAR_DIRECTION_MAP = {
    "DEFAULT_DIRECTION": "DEFAULT_DIRECTION",
    "LEFT_TO_RIGHT_DIRECTION": "LEFT_TO_RIGHT_DIRECTION",
    "RIGHT_TO_LEFT_DIRECTION": "RIGHT_TO_LEFT_DIRECTION",
    "DEFAULTDIRECTION": "DEFAULT_DIRECTION",
}

BLEND_MODE_MAP = {
    "NORMAL": "NORMAL", "MULTIPLY": "MULTIPLY", "SCREEN": "SCREEN", "OVERLAY": "OVERLAY",
    "SOFTLIGHT": "SOFT_LIGHT", "HARDLIGHT": "HARD_LIGHT", "COLORDODGE": "COLOR_DODGE",
    "COLORBURN": "COLOR_BURN", "DARKEN": "DARKEN", "LIGHTEN": "LIGHTEN",
    "DIFFERENCE": "DIFFERENCE", "EXCLUSION": "EXCLUSION", "HUE": "HUE",
    "SATURATION": "SATURATION", "COLOR": "COLOR", "LUMINOSITY": "LUMINOSITY",
}

CAP_MAP = {"BUTTENDCAP": "BUTT_END_CAP", "ROUNDENDCAP": "ROUND_END_CAP", "PROJECTINGENDCAP": "PROJECTING_END_CAP"}
JOIN_MAP = {"MITERENDJOIN": "MITER_END_JOIN", "ROUNDENDJOIN": "ROUND_END_JOIN", "BEVELENDJOIN": "BEVEL_END_JOIN"}

WORLD_READY_COMPOSER = "Adobe World-Ready Paragraph Composer"
STANDARD_COMPOSER = "Adobe Paragraph Composer"


@dataclass
class PlanResult:
    plan: dict[str, Any]
    issues: list[Issue] = field(default_factory=list)

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "warning"]

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "error"]


class PlanBuilder:
    def __init__(self, doc: AiDocument, image_root: str = "", page_width: float | None = None, page_height: float | None = None) -> None:
        self.doc = doc
        if doc.source is None or doc.coordinate_system is None:
            raise ValueError("Extracted document has no source metadata / coordinate system")
        self.source = doc.source
        self.transform = CoordinateTransform(
            doc.coordinate_system,
            page_width or self.source.width,
            page_height or self.source.height,
        )
        self.doc_color_space = self.source.document_color_space or "CMYK"
        self.image_root = image_root
        self.issues: list[Issue] = []
        self.stats = {
            "layers": 0, "textFrames": 0, "characters": 0, "paths": 0, "compoundPaths": 0,
            "groups": 0, "images": 0, "unsupported": 0, "missingAssets": 0, "offArtboard": 0,
        }

    # ------------------------------------------------------------------ artboard scope
    def _on_artboard(self, item: BaseItem) -> bool:
        """True when the item's bounds touch the selected artboard.

        InDesign refuses page items placed beyond its pasteboard limit (for
        example artwork parked thousands of points away from the artboard in
        scratch Illustrator files). Only artwork intersecting the artboard is
        converted; everything else is reported as skipped instead of failing
        or silently disappearing.
        """
        b = item.bounds
        if not b or self.doc.coordinate_system is None:
            return True
        al, at, ar, ab = self.doc.coordinate_system.artboard_rect
        axmin, axmax = sorted((float(al), float(ar)))
        aymin, aymax = sorted((float(ab), float(at)))
        bxmin, bxmax = sorted((float(b[0]), float(b[2])))
        bymin, bymax = sorted((float(b[3]), float(b[1])))
        eps = 0.01
        return (min(bxmax, axmax) - max(bxmin, axmin) >= -eps) and (min(bymax, aymax) - max(bymin, aymin) >= -eps)

    # ------------------------------------------------------------------ helpers
    def warn(self, code: str, message: str, item_id: str | None = None) -> None:
        self.issues.append(Issue(code=code, message=message, item_id=item_id, severity="warning"))

    def error(self, code: str, message: str, item_id: str | None = None) -> None:
        self.issues.append(Issue(code=code, message=message, item_id=item_id, severity="error"))

    def _color(self, color: Color, item_id: str | None, usage: str) -> dict[str, Any]:
        spec, warns = to_indesign_spec(color, self.doc_color_space, self.transform)
        for w in warns:
            self.warn("COLOR_FALLBACK", f"{w} (item {item_id}, {usage})", item_id)
        spec = dict(spec)
        spec["id"] = color.key()
        return spec

    def _appearance(self, item: BaseItem, fill: Color, stroke: Color, filled: bool, stroked: bool,
                    stroke_weight: float | None, cap: str, join: str, miter: float | None,
                    dashes: list[float], evenodd: bool) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["fill"] = self._color(fill if filled else Color(type="none"), item.id, "fill")
        out["stroke"] = self._color(stroke if stroked else Color(type="none"), item.id, "stroke")
        try:
            sw = self.transform.scale_length(float(stroke_weight or 0), "y")
        except (TypeError, ValueError):
            sw = 0.0
        out["strokeWeight"] = round(sw, 4) if stroked else 0.0
        out["strokeCap"] = CAP_MAP.get(str(cap).upper(), "BUTT_END_CAP")
        out["strokeJoin"] = JOIN_MAP.get(str(join).upper(), "MITER_END_JOIN")
        out["miterLimit"] = float(miter) if miter else None
        out["dashes"] = [round(self.transform.scale_length(float(d), "y"), 4) for d in (dashes or [])]
        out["evenodd"] = bool(evenodd)
        out["opacity"] = _clamp(float(item.opacity if item.opacity is not None else 100.0), 0, 100)
        out["blendMode"] = BLEND_MODE_MAP.get(str(item.blend_mode or "NORMAL").upper())
        if out["blendMode"] is None:
            out["blendMode"] = "NORMAL"
            self.warn("BLEND_MODE_FALLBACK", f"Blend mode '{item.blend_mode}' is not mapped; Normal used (item {item.id}).", item.id)
        if evenodd:
            # InDesign compound paths do not expose an even-odd switch through scripting;
            # nonzero winding is used (AI's default for compound paths with opposite sub-path winding).
            pass
        return out

    def _points(self, points) -> list[dict[str, Any]]:
        out = []
        for p in self.transform.to_page_path_points(
            [{"anchor": pt.anchor, "left": pt.left, "right": pt.right, "type": pt.type} for pt in points]
        ):
            out.append({
                "a": [_round2(p["a"][0]), _round2(p["a"][1])],
                "l": [_round2(p["l"][0]), _round2(p["l"][1])],
                "r": [_round2(p["r"][0]), _round2(p["r"][1])],
            })
        return out

    # ------------------------------------------------------------------ item kinds
    def map_item(self, item: BaseItem) -> dict[str, Any] | None:
        if not isinstance(item, UnsupportedItem) and not self._on_artboard(item):
            self.stats["offArtboard"] += 1
            self.warn(
                "OUTSIDE_ARTBOARD",
                f"{type(item).__name__} {item.id} lies entirely outside the selected artboard and was not imported "
                "(artwork outside the artboard is outside InDesign's pasteboard limits).",
                item.id,
            )
            return None
        if isinstance(item, TextItem):
            return self.map_text(item)
        if isinstance(item, PathItem):
            return self.map_path(item)
        if isinstance(item, CompoundPathItem):
            return self.map_compound(item)
        if isinstance(item, GroupItem):
            return self.map_group(item)
        if isinstance(item, ImageItem):
            return self.map_image(item)
        if isinstance(item, UnsupportedItem):
            self.stats["unsupported"] += 1
            self.warn("UNSUPPORTED_OBJECT", f"Unsupported Illustrator object '{item.illustrator_type}' (item {item.id}) was not imported.", item.id)
            return None
        self.warn("UNKNOWN_ITEM", f"Unknown item type for {item.id} was skipped.", item.id)
        return None

    def map_path(self, item: PathItem) -> dict[str, Any] | None:
        if not item.points:
            self.warn("EMPTY_PATH", f"Path {item.id} has no points and was skipped.", item.id)
            return None
        self.stats["paths"] += 1
        out: dict[str, Any] = {
            "kind": "path",
            "id": item.id,
            "closed": bool(item.closed),
            "points": self._points(item.points),
        }
        out.update(self._appearance(item, item.fill, item.stroke, item.filled, item.stroked,
                                    item.stroke_weight, item.stroke_cap, item.stroke_join,
                                    item.miter_limit, item.dashes, item.evenodd))
        return out

    def map_compound(self, item: CompoundPathItem) -> dict[str, Any] | None:
        subs = []
        for sp in item.sub_paths:
            if not sp.points:
                continue
            subs.append({"closed": bool(sp.closed), "points": self._points(sp.points)})
        if not subs:
            self.warn("EMPTY_COMPOUND_PATH", f"Compound path {item.id} has no sub-paths and was skipped.", item.id)
            return None
        self.stats["compoundPaths"] += 1
        out: dict[str, Any] = {"kind": "compoundPath", "id": item.id, "subPaths": subs}
        out.update(self._appearance(item, item.fill, item.stroke, item.filled, item.stroked,
                                    item.stroke_weight, item.stroke_cap, item.stroke_join,
                                    item.miter_limit, item.dashes, item.evenodd))
        return out

    def map_group(self, item: GroupItem) -> dict[str, Any] | None:
        children = []
        for c in item.children:
            mapped = self.map_item(c)
            if mapped is not None:
                children.append(mapped)
        if not children:
            self.warn("EMPTY_GROUP", f"Group {item.id} produced no importable children and was skipped.", item.id)
            return None
        self.stats["groups"] += 1
        if item.clipped:
            self.warn(
                "CLIPPING_MASK_APPROXIMATED",
                f"Group {item.id} is a clipping group. InDesign scripting cannot create a native clipping mask directly; "
                "the group was imported unclipped with its original contents and opacity.",
                item.id,
            )
        return {
            "kind": "group",
            "id": item.id,
            "clipped": bool(item.clipped),
            "opacity": _clamp(float(item.opacity if item.opacity is not None else 100.0), 0, 100),
            "blendMode": BLEND_MODE_MAP.get(str(item.blend_mode or "NORMAL").upper(), "NORMAL"),
            "children": children,
        }

    def map_image(self, item: ImageItem) -> dict[str, Any] | None:
        if not item.bounds:
            self.warn("IMAGE_NO_BOUNDS", f"Image {item.id} has no bounds and was skipped.", item.id)
            return None
        if not item.asset:
            self.stats["missingAssets"] += 1
            self.error(
                "IMAGE_ASSET_UNAVAILABLE",
                f"Image {item.id} could not be exported/copied ({item.asset_error or 'no asset'}) and was not placed. "
                "The source image itself is untouched.",
                item.id,
            )
            return None
        bounds = self.transform.to_page_rect(item.bounds)
        self.stats["images"] += 1
        return {
            "kind": "image",
            "id": item.id,
            "bounds": [_round2(v) for v in bounds],
            "asset": item.asset,
            "assetPath": _join_asset(self.image_root, item.asset) if self.image_root else item.asset,
            "opacity": _clamp(float(item.opacity if item.opacity is not None else 100.0), 0, 100),
            "blendMode": BLEND_MODE_MAP.get(str(item.blend_mode or "NORMAL").upper(), "NORMAL"),
            "embedded": bool(item.embedded),
            "pixelWidth": item.pixel_width,
            "pixelHeight": item.pixel_height,
        }

    # ------------------------------------------------------------------ text
    def map_text(self, item: TextItem) -> dict[str, Any] | None:
        if item.bounds is None:
            self.warn("TEXT_NO_BOUNDS", f"Text frame {item.id} has no bounds; skipped.", item.id)
            return None
        bounds = item.bounds  # (l, t, r, b) AI points
        left, top, right, bottom = bounds
        width_ai = abs(right - left)
        height_ai = abs(top - bottom)
        scale = self.transform.scale_y

        paragraphs = []
        any_rtl = False
        guessed_dir = False
        for p in item.paragraphs:
            pa = p.attributes
            raw_dir = pa.get("paragraphDirection")
            direction, guessed = resolve_paragraph_direction(raw_dir, p.text)
            if guessed:
                guessed_dir = True
            if direction == "RIGHT_TO_LEFT_DIRECTION":
                any_rtl = True
            just = JUSTIFICATION_MAP.get(str(pa.get("justification", "")).upper())
            if just is None:
                just = "RIGHT_ALIGN" if any_rtl else "LEFT_ALIGN"
            paragraphs.append({
                "text": p.text,
                "length": len(p.text),
                "justification": just,
                "direction": direction,
                "composer": WORLD_READY_COMPOSER if (contains_arabic(p.text) or direction == "RIGHT_TO_LEFT_DIRECTION") else STANDARD_COMPOSER,
                "firstLineIndent": _scaled(pa.get("firstLineIndent", 0), scale),
                "leftIndent": _scaled(pa.get("leftIndent", 0), scale),
                "rightIndent": _scaled(pa.get("rightIndent", 0), scale),
                "spaceBefore": _scaled(pa.get("spaceBefore", 0), scale),
                "spaceAfter": _scaled(pa.get("spaceAfter", 0), scale),
                "hyphenation": bool(pa.get("hyphenation", False)),
                "autoLeading": _num_or(pa.get("autoLeadingAmount"), 120.0),
                "justificationRaw": str(pa.get("justification", "")),
                "directionRaw": str(raw_dir or ""),
            })

        if not any_rtl and any(contains_arabic(p.text) for p in item.paragraphs):
            # Direction was explicitly LTR in the source despite Arabic content; respect the source.
            pass
        if guessed_dir:
            self.warn("TEXT_DIRECTION_GUESSED", f"Text frame {item.id} did not expose an explicit paragraph direction; it was inferred from the script of the text.", item.id)

        runs = []
        for run in item.runs:
            if not run.text:
                continue
            runs.append(self._map_run(item, run))
        if any_rtl:
            self._apply_numeric_direction_overrides(item, runs, paragraphs)

        if item.contents and not runs:
            self.warn("TEXT_NO_RUNS", f"Text frame {item.id} had no character runs; formatting was not applied.", item.id)

        # ---- frame geometry
        if item.text_type == "point" and item.anchor is not None:
            ax, ay = item.anchor
            anchor_page = self.transform.to_page((ax, ay))
            base_offset = (top - ay) * scale  # distance from frame top edge down to first baseline
            if base_offset <= 0 or base_offset > max(400.0, width_ai * 5 + 50):
                self.warn("TEXT_BASELINE_ESTIMATED", f"Text frame {item.id}: anchor-to-bounds baseline distance ({base_offset:.2f}pt) was implausible; ascent-based baseline used.", item.id)
                base_offset = None
            frame_w = max(width_ai * self.transform.scale_x, 1.0)
            slack_w = max(24.0, frame_w * 0.6 + 12.0)
            first_just = paragraphs[0]["justification"] if paragraphs else "LEFT_ALIGN"
            # Which horizontal edge does the anchor represent?
            # Illustrator point-text anchors sit on the paragraph alignment edge.
            if direction_is_right(first_just, item.contents):
                x_right = anchor_page[0]
                x_left = x_right - frame_w - slack_w
            elif first_just == "CENTER_ALIGN":
                x_left = anchor_page[0] - (frame_w + slack_w) / 2.0
                x_right = x_left + frame_w + slack_w
            else:
                x_left = anchor_page[0]
                x_right = x_left + frame_w + slack_w
            y_top = self.transform.to_page((left, top))[1]
            y_bottom_ai = self.transform.to_page((left, bottom))[1]
            line_h = max(height_ai * scale, 1.0)
            # generous vertical slack so fixed-baseline text never reports overset
            font_size = 12.0
            if runs:
                try:
                    font_size = float(runs[0].get("size") or 12.0)
                except (TypeError, ValueError):
                    font_size = 12.0
            min_bottom = (y_top + (base_offset or font_size)) + font_size * 1.8 + 6.0
            y_bottom = max(y_bottom_ai + max(8.0, line_h * 0.5), min_bottom)
            frame_bounds = [y_top, x_left, y_bottom, x_right]
            first_baseline = base_offset
        else:
            frame_bounds = list(self.transform.to_page_rect(bounds))
            if frame_bounds[2] <= frame_bounds[0]:
                frame_bounds[2] = frame_bounds[0] + 1.0
            first_baseline = None

        rotation = matrix_rotation_degrees(item.matrix)
        if abs(rotation) > 0.01:
            self.warn("TEXT_ROTATION_APPROXIMATED", f"Text frame {item.id} is rotated ({rotation:g}°); the rotation is applied in InDesign but placement is based on the axis-aligned source bounds.", item.id)

        self.stats["textFrames"] += 1
        self.stats["characters"] += len(item.contents)
        if item.text_type == "path":
            self.warn("TEXT_ON_PATH", f"Text frame {item.id} is text on a path; it is transferred as live editable text in a straight frame at the source bounds.", item.id)

        return {
            "kind": "text",
            "id": item.id,
            "textType": item.text_type,
            "contents": item.contents,
            "frameBounds": [_round2(v) for v in frame_bounds],
            "firstBaselineOffset": round(float(first_baseline), 4) if first_baseline is not None else None,
            "storyDirection": "RIGHT_TO_LEFT_DIRECTION" if any_rtl else "LEFT_TO_RIGHT_DIRECTION",
            "composer": WORLD_READY_COMPOSER if (any_rtl or contains_arabic(item.contents)) else STANDARD_COMPOSER,
            "rotation": rotation,
            "opacity": _clamp(float(item.opacity if item.opacity is not None else 100.0), 0, 100),
            "blendMode": BLEND_MODE_MAP.get(str(item.blend_mode or "NORMAL").upper(), "NORMAL"),
            "paragraphs": paragraphs,
            "runs": runs,
        }

    def _map_run(self, item: TextItem, run) -> dict[str, Any]:
        a = run.attributes
        scale = self.transform.scale_y
        size = _num_or(a.get("size"), 12.0)
        leading = _num_or(a.get("leading"), size * 1.2)
        fill = Color.from_dict(a.get("fill"))
        stroke = Color.from_dict(a.get("stroke"))
        out: dict[str, Any] = {
            "start": run.start,
            "end": run.end,
            "text": run.text,
            "font": {
                "postscript": str(a.get("font", "")),
                "family": str(a.get("fontFamily", "")),
                "style": str(a.get("fontStyle", "")),
            },
            "size": round(size * scale, 4),
            "leading": round(leading * scale, 4),
            "autoLeading": bool(a.get("autoLeading", True)),
            "tracking": _num_or(a.get("tracking"), 0.0),
            "kerningValue": float(a["kerning"]) if isinstance(a.get("kerning"), (int, float)) else None,
            "kerningMethod": "Metrics",
            "fill": self._color(fill, item.id, "character fill"),
            "stroke": self._color(stroke, item.id, "character stroke"),
            "strokeWeight": round(_num_or(a.get("strokeWeight"), 0.0) * scale, 4),
            "underline": bool(a.get("underline", False)),
            "strikeThru": bool(a.get("strikeThrough", False)),
            "baselineShift": round(_num_or(a.get("baselineShift"), 0.0) * scale, 4),
            "horizontalScale": _num_or(a.get("horizontalScale"), 100.0),
            "verticalScale": _num_or(a.get("verticalScale"), 100.0),
            "characterRotation": _num_or(a.get("rotation"), 0.0),
            "capitalization": CAPITALIZATION_MAP.get(str(a.get("capitalization", "NORMALCAPS")).upper()),
            "ligatures": bool(a.get("ligature", True)),
            "noBreak": bool(a.get("noBreak", False)),
            "digitsType": DIGIT_SET_MAP.get(str(a.get("digitSet", "")).upper()),
            "characterDirection": CHAR_DIRECTION_MAP.get(str(a.get("dirOverride", "")).upper()),
            "truncated": bool(run.truncated),
        }
        # drop None-valued optional enums so the JSX only sets what is known
        for k in ("capitalization", "digitsType", "characterDirection"):
            if out.get(k) is None:
                out.pop(k, None)
        return out

    def _apply_numeric_direction_overrides(self, item: TextItem, runs: list[dict[str, Any]], paragraphs: list[dict[str, Any]]) -> None:
        """Keep Western-number sequences in RTL frames in logical LTR order.

        Illustrator's composer lays out a run sequence such as ``03-09-2026``
        (digits and neutral separators inside a right-to-left paragraph) in
        logical left-to-right order. InDesign's World-Ready composer with the
        same paragraph direction and ``ARABIC_DIGITS`` resolves the separator
        between the number groups to the paragraph direction, so the groups
        are displayed in reverse order ("2026-09-03"). An explicit
        left-to-right character-direction override on those numeric runs
        reproduces Illustrator's visual order while keeping the story text,
        paragraph direction and digit set untouched.
        """
        if not runs:
            return
        numeric_re = re.compile(r"^[\d\s\-–—./:,+()\u066b\u066c\u200e\u200f]+$")
        is_num = []
        for r in runs:
            text = str(r.get("text") or "")
            is_num.append(bool(text) and bool(numeric_re.match(text)) and any(ch.isdigit() for ch in text))
        override: set[int] = {i for i, flag in enumerate(is_num) if flag}
        for i, r in enumerate(runs):
            if i in override:
                continue
            text = str(r.get("text") or "")
            if text and numeric_re.match(text) and not any(ch.isdigit() for ch in text):
                # separator-only run strictly between two numeric runs
                if i > 0 and (i - 1) in override and i + 1 < len(runs) and is_num[i + 1]:
                    override.add(i)
        changed = False
        for i in sorted(override):
            if runs[i].get("characterDirection") != "LEFT_TO_RIGHT_DIRECTION":
                runs[i]["characterDirection"] = "LEFT_TO_RIGHT_DIRECTION"
                changed = True
        if changed:
            for p in paragraphs:
                if p.get("direction") == "RIGHT_TO_LEFT_DIRECTION":
                    p["numericDirectionOverride"] = True

    # ------------------------------------------------------------------ document
    def build(self) -> PlanResult:
        layers_plan = []
        for layer in self.doc.layers:
            lplan = self._map_layer(layer)
            layers_plan.append(lplan)
        page_w = self.transform.page_width
        page_h = self.transform.page_height
        plan = {
            "schemaVersion": PLAN_SCHEMA_VERSION,
            "generator": {"application": APP_NAME, "component": "conversion.plan"},
            "document": {
                "pageWidth": round(page_w, 4),
                "pageHeight": round(page_h, 4),
                "sourceColorSpace": self.doc_color_space,
                "title": self.source.name,
                "layers": layers_plan,
            },
            "stats": dict(self.stats),
            "warnings": [i.to_dict() for i in self.issues if i.severity == "warning"],
            "errors": [i.to_dict() for i in self.issues if i.severity == "error"],
        }
        return PlanResult(plan=plan, issues=list(self.issues))

    def _map_layer(self, layer: Layer) -> dict[str, Any]:
        self.stats["layers"] += 1
        items = []
        for it in layer.items:
            mapped = self.map_item(it)
            if mapped is not None:
                items.append(mapped)
        return {
            "name": layer.name,
            "visible": layer.visible,
            "locked": layer.locked,
            "printable": layer.printable,
            "opacity": layer.opacity,
            "items": items,
        }


# ----------------------------------------------------------------------------
def direction_is_right(justification: str, text: str) -> bool:
    if justification in ("RIGHT_ALIGN", "RIGHT_JUSTIFIED"):
        return True
    if justification in ("LEFT_ALIGN", "LEFT_JUSTIFIED", "CENTER_ALIGN", "CENTER_JUSTIFIED"):
        return False
    # Fully justified: anchor edge follows the base direction of the text
    return resolve_paragraph_direction(None, text)[0] == "RIGHT_TO_LEFT_DIRECTION"


def _scaled(v: Any, scale: float) -> float:
    return round(_num_or(v, 0.0) * scale, 4)


def _num_or(v: Any, default: float) -> float:
    try:
        f = float(v)
        return f if f == f else default  # NaN guard
    except (TypeError, ValueError):
        return float(default)


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _round2(v) -> float:
    return round(float(v), 4)


def _join_asset(root: str, rel: str) -> str:
    import os

    if not root:
        return rel
    if os.path.isabs(rel):
        return rel
    return os.path.normpath(os.path.join(root, rel.replace("/", os.sep)))
