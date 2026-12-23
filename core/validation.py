"""Post-import validation: compare the source-derived plan with what InDesign
actually stored in the produced document.

The InDesign adapter (``verify_id.jsx``) re-opens the result read-only and
dumps a raw description of every text frame (contents, paragraphs, merged
per-character formatting runs, geometry, frame preferences), layers, links,
fonts and item counts. This module compares that dump against the import plan
in pure Python, so it is unit-testable without Adobe applications.

Severity policy:
  * text content / frame missing / overset / paragraph direction / RTL
    composer / applied font / fill / geometry counts / links are errors
    (the document is not a faithful conversion -> status PARTIAL).
  * cosmetic run attributes and small baseline/geometry drift are warnings.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .models import Issue

MAX_TEXT_COMPARE = 20000

_RUN_ATTR_TOLERANCES = {
    "size": (0.08, 0.08),          # absolute, relative
    "leading": (0.12, 0.12),
    "tracking": (0.35, 0.0),
    "baselineShift": (0.15, 0.0),
    "horizontalScale": (0.2, 0.0),
    "verticalScale": (0.2, 0.0),
    "characterRotation": (0.6, 0.0),
    "strokeWeight": (0.12, 0.0),
}

_COSMETIC_PROPS = {
    "leading", "tracking", "baselineShift", "horizontalScale", "verticalScale",
    "characterRotation", "underline", "strikeThru", "capitalization", "ligatures",
    "noBreak", "stroke",
}


@dataclass
class ValidationResult:
    issues: list[Issue] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "warning"]

    @property
    def ok(self) -> bool:
        return not self.errors


def flatten_plan_items(items: list[dict[str, Any]]):
    for it in items:
        yield it
        if it.get("kind") == "group":
            yield from flatten_plan_items(it.get("children") or [])


def _expand_runs(runs: list[dict[str, Any]], length: int, *, verify: bool = False) -> list[Any]:
    """Expand merged runs into a per-character attribute list."""
    arr: list[Any] = [None] * length
    for r in runs or []:
        try:
            start = int(r.get("start", 0))
            end = int(r.get("end", -1))
        except (TypeError, ValueError):
            continue
        if end < start:
            continue
        attr = r.get("attributes") if verify else r
        start = max(0, start)
        end = min(length - 1, end)
        for i in range(start, end + 1):
            arr[i] = attr
    return arr


def _close(a: float, b: float, abs_tol: float, rel_tol: float = 0.0) -> bool:
    return abs(a - b) <= max(abs_tol, rel_tol * max(abs(a), abs(b)))


def _normalize_space(s: str) -> str:
    return re.sub(r"\s+", " ", str(s)).strip().lower()


def _first_diff(expected: str, actual: str) -> dict[str, Any]:
    n = min(len(expected), len(actual))
    idx = n
    for i in range(n):
        if expected[i] != actual[i]:
            idx = i
            break
    return {
        "index": idx,
        "expectedLength": len(expected),
        "actualLength": len(actual),
        "expectedChar": ("U+%04X" % ord(expected[idx])) if idx < len(expected) else None,
        "actualChar": ("U+%04X" % ord(actual[idx])) if idx < len(actual) else None,
    }


def _expected_text_fill(spec: dict[str, Any]) -> dict[str, Any]:
    if not spec:
        return {"kind": "none"}
    if spec.get("kind") == "gradient":
        stops = spec.get("stops") or []
        if stops:
            return stops[0].get("color") or {"kind": "none"}
        return {"kind": "none"}
    return spec


def _color_matches(plan_spec: dict[str, Any], verify_fill: dict[str, Any] | None) -> bool:
    plan_spec = _expected_text_fill(plan_spec)
    kind = plan_spec.get("kind", "none")
    vf = verify_fill or {"type": "none"}
    vtype = str(vf.get("type", "none")).lower()
    if kind == "none":
        return vtype in ("none", "")
    if kind == "process":
        space = str(plan_spec.get("space", "CMYK")).upper()
        values = [float(v) for v in (plan_spec.get("values") or [])]
        expected_type = {"CMYK": "cmyk", "RGB": "rgb", "GRAY": "gray"}.get(space, space.lower())
        if vtype != expected_type:
            # InDesign can report a grayscale process color as generic "other".
            if vtype == "other" and str(vf.get("space", "")).upper() == space:
                pass
            else:
                return False
        vvals = vf.get("values") or []
        if len(vvals) != len(values):
            return False
        tol = 0.8 if space == "RGB" else 0.25
        return all(_close(float(a), float(b), tol) for a, b in zip(values, vvals))
    if kind == "spot":
        if vtype != "spot":
            return False
        values = [float(v) for v in (plan_spec.get("values") or [])]
        vvals = vf.get("values") or []
        if len(vvals) != len(values):
            return False
        tot = 0.8 if str(plan_spec.get("space", "CMYK")).upper() == "RGB" else 0.25
        return all(_close(float(a), float(b), tot) for a, b in zip(values, vvals))
    return True


# ============================================================================
# Main entry point
# ============================================================================
def validate_conversion(
    plan: dict[str, Any],
    import_result: dict[str, Any] | None,
    verify: dict[str, Any] | None,
    *,
    package_dir: str | Path | None = None,
) -> ValidationResult:
    issues: list[Issue] = []
    metrics: dict[str, Any] = {}

    def add(severity: str, code: str, message: str, item_id: str | None = None) -> None:
        issues.append(Issue(code=code, message=message, item_id=item_id, severity=severity))

    if not isinstance(plan, dict) or not isinstance(plan.get("document"), dict):
        add("error", "PLAN_INVALID", "Import plan is missing or malformed; validation could not run.")
        return ValidationResult(issues=issues, metrics=metrics)
    if not isinstance(verify, dict) or not verify.get("ok"):
        add("error", "VERIFICATION_MISSING", "InDesign verification output is missing or reports failure.")
        return ValidationResult(issues=issues, metrics=metrics)
    imp = import_result if isinstance(import_result, dict) else {}

    doc_plan = plan["document"]
    layers_plan = doc_plan.get("layers") or []
    all_nodes: list[dict[str, Any]] = []
    for layer in layers_plan:
        all_nodes.extend(flatten_plan_items(layer.get("items") or []))
    plan_text = [n for n in all_nodes if n.get("kind") == "text"]
    plan_images = [n for n in all_nodes if n.get("kind") == "image"]

    # ------------------------------------------------------------------ document geometry / layers
    vdoc = verify.get("document") or {}
    pw, ph = float(doc_plan.get("pageWidth", 0) or 0), float(doc_plan.get("pageHeight", 0) or 0)
    if not (_close(float(vdoc.get("pageWidth", 0) or 0), pw, 0.5) and _close(float(vdoc.get("pageHeight", 0) or 0), ph, 0.5)):
        add("error", "PAGE_SIZE_MISMATCH", f"Page size differs: plan {pw:g} x {ph:g} pt, InDesign {vdoc.get('pageWidth')} x {vdoc.get('pageHeight')} pt.")
    if vdoc.get("facingPages"):
        add("warning", "FACING_PAGES_ENABLED", "InDesign reports facing pages enabled; the plan requested a single non-facing page.")
    vlayers = verify.get("layers") or []
    plan_layer_names = [str(l.get("name", "")) for l in layers_plan]
    ver_layer_names = [str(l.get("name", "")) for l in vlayers]
    if plan_layer_names != ver_layer_names:
        add("error", "LAYER_MISMATCH", f"Layers differ: plan {plan_layer_names}, InDesign {ver_layer_names}.")
    else:
        for lp, lv in zip(layers_plan, vlayers):
            if bool(lp.get("visible", True)) != bool(lv.get("visible", True)):
                add("warning", "LAYER_VISIBILITY_MISMATCH", f"Layer '{lp.get('name')}' visibility differs from the source.")

    # ------------------------------------------------------------------ item counts
    vstats = verify.get("stats") or {}
    counts = imp.get("counts") if isinstance(imp.get("counts"), dict) else None
    if counts:
        expected = {
            "TextFrame": int(counts.get("textFrames", 0) or 0),
            "Polygon": int(counts.get("polygons", 0) or 0) + int(counts.get("compoundPaths", 0) or 0),
            "GraphicLine": int(counts.get("graphicLines", 0) or 0),
            "Group": int(counts.get("groups", 0) or 0),
            "Rectangle": int(counts.get("images", 0) or 0),
            # Placing a file inside a rectangle creates a child Image page item,
            # so InDesign reports one Rectangle and one Image per placed asset.
            "Image": int(counts.get("images", 0) or 0),
        }
        for ctor, want in expected.items():
            got = int(vstats.get(ctor, 0) or 0)
            if got != want:
                add("error", "ITEM_COUNT_MISMATCH", f"InDesign contains {got} {ctor} item(s); the import created {want}.")
        known_ctors = {"TextFrame", "Polygon", "GraphicLine", "Group", "Rectangle", "Image"}
        unexpected = {k: v for k, v in vstats.items() if k != "total" and k not in known_ctors and v}
        if unexpected:
            add("warning", "UNEXPECTED_ITEM_TYPES", f"InDesign reports unexpected page item types: {unexpected}.")
        if "allPageItems" in counts and int(vstats.get("total", 0) or 0) != int(counts.get("allPageItems", 0) or 0):
            add("error", "PAGE_ITEM_TOTAL_MISMATCH", f"InDesign has {vstats.get('total')} page items; the import created {counts.get('allPageItems')}.")

    # ------------------------------------------------------------------ fonts installed
    for f in verify.get("documentFonts") or []:
        status = str(f.get("status", "")).upper()
        if status and status != "INSTALLED":
            add("warning", "DOCUMENT_FONT_NOT_INSTALLED", f"Font '{f.get('name')}' used by the document reports status {status}.")

    # ------------------------------------------------------------------ links / images
    vlinks = verify.get("links") or []
    if len(vlinks) != len(plan_images):
        add("error", "IMAGE_LINK_COUNT_MISMATCH", f"Plan contains {len(plan_images)} image(s); InDesign reports {len(vlinks)} link(s).")
    pkg_resolved: Path | None = None
    if package_dir:
        try:
            pkg_resolved = Path(package_dir).resolve()
        except OSError:
            pkg_resolved = None
    for lk in vlinks:
        name = str(lk.get("name", ""))
        status = str(lk.get("status", "")).upper()
        fp = str(lk.get("filePath", ""))
        if status and status not in ("NORMAL", "LINK_EMBEDDED"):
            add("error", "LINK_NOT_NORMAL", f"Link '{name}' has status {status} ({fp}).")
        if not fp:
            add("error", "LINK_PATH_MISSING", f"Link '{name}' does not report a file path.")
            continue
        try:
            resolved = Path(fp).resolve()
        except OSError:
            add("error", "LINK_PATH_INVALID", f"Link '{name}' has an invalid path: {fp}.")
            continue
        if not resolved.is_file():
            add("error", "LINK_FILE_MISSING", f"Link '{name}' points to a missing file: {fp}.")
        if pkg_resolved is not None:
            try:
                resolved.relative_to(pkg_resolved)
            except ValueError:
                add("error", "LINK_OUTSIDE_PACKAGE", f"Link '{name}' resolves outside the package folder: {fp}.")

    # ------------------------------------------------------------------ text frames
    verify_text = verify.get("textFrames") or []
    verify_by_label = {str(tf.get("label", "")): tf for tf in verify_text}
    plan_labels = [str(n["id"]) for n in plan_text]
    missing = [nid for nid in plan_labels if nid not in verify_by_label]
    unexpected_tf = [lbl for lbl in verify_by_label if lbl not in set(plan_labels)]
    for nid in missing:
        add("error", "TEXT_FRAME_MISSING", f"Text frame {nid} is present in the source plan but missing from the InDesign document.", nid)
    for lbl in unexpected_tf:
        add("warning", "TEXT_FRAME_UNEXPECTED", f"InDesign contains an unexpected text frame labelled '{lbl}'.", lbl or None)

    # map of fonts resolved with a different identity / missing fonts
    font_resolution: dict[str, tuple[str, str]] = {}
    for f in imp.get("fontsResolved") or []:
        req = (f.get("requested") or {}).get("postscript") or ""
        font_resolution[str(req)] = (str(f.get("resolvedPostscript", "")), str(f.get("matchedBy", "")))
    missing_fonts = {str(m.get("postscript", "")) for m in (imp.get("missingFonts") or []) if isinstance(m, dict)}

    planned_chars = 0
    verified_chars = 0
    matched_chars = 0
    exact_content_frames = 0
    styled_exact_frames = 0
    style_mismatch_chars = 0
    paragraph_mismatch_count = 0
    overflow_labels: list[str] = []
    baseline_drifts: list[float] = []
    geometry_drifts: list[float] = []
    compared_frames = 0

    for node in plan_text:
        nid = str(node["id"])
        expected_contents = str(node.get("contents", ""))
        planned_chars += len(expected_contents)
        tf = verify_by_label.get(nid)
        if not tf:
            continue
        compared_frames += 1
        actual_contents = str(tf.get("contents", ""))
        actual_chars = int(tf.get("characters", len(actual_contents)) or 0)
        verified_chars += actual_chars
        story_contents = tf.get("storyContents")
        frame_ok = True

        if actual_contents != expected_contents:
            frame_ok = False
            info = _first_diff(expected_contents, actual_contents)
            add(
                "error", "TEXT_CONTENT_MISMATCH",
                f"Text frame {nid} contents differ at character {info['index']} "
                f"(source {len(expected_contents)} chars, InDesign {len(actual_contents)} chars).",
                nid,
            )
        if story_contents is not None and str(story_contents) != expected_contents:
            frame_ok = False
            add("error", "TEXT_STORY_MISMATCH", f"Text frame {nid}: the backing story text differs from the source text.", nid)
        if actual_chars != len(expected_contents):
            frame_ok = False
            add("error", "TEXT_LENGTH_MISMATCH", f"Text frame {nid}: InDesign reports {actual_chars} characters, source has {len(expected_contents)}.", nid)
        if tf.get("overflows"):
            frame_ok = False
            overflow_labels.append(nid)
            add("error", "TEXT_OVERSET", f"Text frame {nid} is overset in InDesign (some text is not visible).", nid)
        if frame_ok:
            exact_content_frames += 1

        # story direction
        if node.get("storyDirection") and str(tf.get("storyDirection", "")) != str(node.get("storyDirection")):
            add("error", "TEXT_STORY_DIRECTION_MISMATCH", f"Text frame {nid}: story direction is {tf.get('storyDirection')}, expected {node.get('storyDirection')}.", nid)

        # geometry / baseline
        fb = node.get("frameBounds") or []
        gb = tf.get("geometricBounds") or []
        if len(fb) == 4 and len(gb) == 4:
            drift = max(abs(float(a) - float(b)) for a, b in zip(fb, gb))
            geometry_drifts.append(drift)
            if drift > 1.0:
                add("warning", "TEXT_FRAME_GEOMETRY_DRIFT", f"Text frame {nid}: frame bounds differ from the plan by up to {drift:.2f} pt.", nid)
        fbo = node.get("firstBaselineOffset")
        if fbo is not None and len(fb) == 4 and tf.get("firstLineBaseline") is not None:
            expected_base = float(fb[0]) + float(fbo)
            drift_b = float(tf["firstLineBaseline"]) - expected_base
            baseline_drifts.append(abs(drift_b))
            if abs(drift_b) > 0.75:
                add("warning", "TEXT_BASELINE_DRIFT", f"Text frame {nid}: first baseline is {drift_b:+.2f} pt from the planned position.", nid)

        # paragraphs
        plan_paras = node.get("paragraphs") or []
        ver_paras = tf.get("paragraphs") or []
        if len(plan_paras) != len(ver_paras):
            paragraph_mismatch_count += 1
            add("error", "TEXT_PARAGRAPH_COUNT_MISMATCH", f"Text frame {nid}: source has {len(plan_paras)} paragraph(s), InDesign has {len(ver_paras)}.", nid)
        for pi, pp in enumerate(plan_paras):
            if pi >= len(ver_paras):
                break
            vp = ver_paras[pi]
            # InDesign's Paragraph.contents includes the trailing carriage
            # return for every paragraph except the last; the source paragraph
            # text (and plan text) excludes the paragraph delimiter.
            ver_para_text = str(vp.get("text", ""))
            if ver_para_text.endswith("\r"):
                ver_para_text = ver_para_text[:-1]
            if ver_para_text != str(pp.get("text", "")):
                paragraph_mismatch_count += 1
                add("error", "TEXT_PARAGRAPH_TEXT_MISMATCH", f"Text frame {nid}, paragraph {pi + 1}: text differs from the source.", nid)
            for key, pkey in (("direction", "direction"), ("justification", "justification"), ("composer", "composer")):
                want = pp.get(key)
                got = vp.get(pkey)
                if want and got and str(want) != str(got):
                    paragraph_mismatch_count += 1
                    sev = "warning" if key == "composer" and "composer" in str(want).lower() and ("world-ready" in str(want).lower() or "world-ready" in str(got).lower()) else (
                        "warning" if key == "justification" and str(want).startswith("RIGHT") and str(got).startswith("RIGHT") else "error"
                    )
                    add(sev, f"TEXT_PARAGRAPH_{key.upper()}_MISMATCH", f"Text frame {nid}, paragraph {pi + 1}: {key} is {got}, expected {want}.", nid)
            for key, tol in (("leftIndent", 0.15), ("rightIndent", 0.15), ("firstLineIndent", 0.15), ("spaceBefore", 0.15), ("spaceAfter", 0.15)):
                want_v = pp.get(key)
                got_v = vp.get(key)
                if want_v is not None and got_v is not None and not _close(float(want_v), float(got_v), tol):
                    add("warning", "TEXT_PARAGRAPH_INDENT_DRIFT", f"Text frame {nid}, paragraph {pi + 1}: {key} is {got_v}, expected {want_v}.", nid)
            if "hyphenation" in pp and "hyphenation" in vp and bool(pp["hyphenation"]) != bool(vp["hyphenation"]):
                add("warning", "TEXT_PARAGRAPH_HYPHENATION_MISMATCH", f"Text frame {nid}, paragraph {pi + 1}: hyphenation setting differs from the source.", nid)

        # per-character formatting
        n_plan = min(len(expected_contents), MAX_TEXT_COMPARE)
        plan_chars = _expand_runs(node.get("runs") or [], n_plan)
        ver_chars = _expand_runs(tf.get("runs") or [], len(actual_contents), verify=True)
        n_cmp = min(n_plan, len(ver_chars))
        prop_counts: dict[str, dict[str, Any]] = {}
        prop_first: dict[str, int] = {}
        frame_matched = 0
        for ci in range(n_cmp):
            pa = plan_chars[ci]
            va = ver_chars[ci]
            if not isinstance(pa, dict) or not isinstance(va, dict):
                if pa is None and va is None:
                    frame_matched += 1
                    continue
                # Formatting data is missing on one side for this character:
                # never count it as matched (no false "all formatting exact").
                bad = {"coverage": True}
            else:
                bad: dict[str, bool] = {}
                want_font = str((pa.get("font") or {}).get("postscript") or "")
                if want_font and str(va.get("font", "")) != want_font:
                    bad["font"] = True
                want_size = pa.get("size")
                if want_size is not None and va.get("size") is not None and not _close(float(want_size), float(va["size"]), *_RUN_ATTR_TOLERANCES["size"]):
                    bad["size"] = True
                want_lead = pa.get("leading")
                if want_lead is not None and va.get("leading") is not None and not _close(float(want_lead), float(va["leading"]), *_RUN_ATTR_TOLERANCES["leading"]):
                    bad["leading"] = True
                if not _color_matches(pa.get("fill") or {"kind": "none"}, va.get("fill")):
                    bad["fill"] = True
                if bool(pa.get("underline", False)) != bool(va.get("underline", False)):
                    bad["underline"] = True
                if bool(pa.get("strikeThru", False)) != bool(va.get("strikeThru", False)):
                    bad["strikeThru"] = True
                for key in ("baselineShift", "horizontalScale", "verticalScale"):
                    if pa.get(key) is not None and va.get(key) is not None and not _close(float(pa[key]), float(va[key]), *_RUN_ATTR_TOLERANCES[key]):
                        bad[key] = True
                if pa.get("characterRotation") is not None and va.get("characterRotation") is not None and not _close(float(pa["characterRotation"]) % 360.0, float(va["characterRotation"]) % 360.0, 0.6):
                    bad["characterRotation"] = True
                if pa.get("tracking") is not None and va.get("tracking") is not None and not _close(float(pa["tracking"]), float(va["tracking"]), *_RUN_ATTR_TOLERANCES["tracking"]):
                    bad["tracking"] = True
                for key in ("capitalization", "digitsType", "characterDirection"):
                    want = pa.get(key)
                    if want and str(va.get(key, "")) and str(want) != str(va.get(key)):
                        bad[key] = True
                for key in ("ligatures", "noBreak"):
                    if key in pa and pa.get(key) is not None and bool(pa[key]) != bool(va.get(key, bool(pa[key]))):
                        bad[key] = True
                pstroke = pa.get("stroke") or {"kind": "none"}
                if pstroke.get("kind") != "none" and float(pa.get("strokeWeight") or 0) > 0:
                    vstroke = va.get("stroke") or {"type": "none"}
                    if not _color_matches(pstroke, {"type": {"CMYK": "cmyk", "RGB": "rgb"}.get(str(pstroke.get("space", "CMYK")).upper(), "other"), "values": pstroke.get("values") or [], "space": pstroke.get("space", "")}):
                        bad["stroke"] = True
                    elif va.get("strokeWeight") is not None and not _close(float(pa.get("strokeWeight") or 0), float(va["strokeWeight"]), *_RUN_ATTR_TOLERANCES["strokeWeight"]):
                        bad["stroke"] = True
                if not bad:
                    frame_matched += 1
                    continue
            for prop in bad:
                prop_counts.setdefault(prop, {"count": 0, "first": ci})
                prop_counts[prop]["count"] += 1
                prop_first.setdefault(prop, ci)
        matched_chars += frame_matched
        frame_style_mismatch = bool(prop_counts)
        if frame_style_mismatch:
            style_mismatch_chars += (n_cmp - frame_matched)
            for prop, info in prop_counts.items():
                first = int(info["first"])
                p_attr = plan_chars[first] if first < len(plan_chars) and isinstance(plan_chars[first], dict) else {}
                v_attr = ver_chars[first] if first < len(ver_chars) and isinstance(ver_chars[first], dict) else {}
                if prop == "coverage":
                    msg = f"Text frame {nid}: formatting data is missing for {info['count']} character(s) in the source-plan or InDesign read-back."
                    add("error", "TEXT_RUN_COVERAGE", msg, nid)
                elif prop == "font":
                    want_font = str((p_attr.get("font") or {}).get("postscript") or "")
                    got_font = str(v_attr.get("font") or "")
                    resolved_ps, how = font_resolution.get(want_font, ("", ""))
                    substituted = want_font in missing_fonts or (resolved_ps and resolved_ps != want_font)
                    msg = (
                        f"Text frame {nid}: {info['count']} character(s) use font '{got_font}' instead of source font '{want_font}'"
                        + (f" (source font is not installed; resolved by {how} to '{resolved_ps}')" if substituted else "")
                        + "."
                    )
                    add("warning" if substituted else "error", "TEXT_FONT_SUBSTITUTED" if substituted else "TEXT_RUN_FONT_MISMATCH", msg, nid)
                elif prop in ("size", "fill", "characterDirection", "digitsType"):
                    detail = ""
                    if prop == "size":
                        detail = f" (expected {p_attr.get('size')}, got {v_attr.get('size')})"
                    msg = f"Text frame {nid}: {info['count']} character(s) differ in {prop}{detail}."
                    add("error" if prop in ("size", "fill", "characterDirection") else "warning", f"TEXT_RUN_{prop.upper()}_MISMATCH", msg, nid)
                else:
                    msg = f"Text frame {nid}: {info['count']} character(s) differ in {prop} (source {p_attr.get(prop)!r}, InDesign {v_attr.get(prop)!r})."
                    add("warning" if prop in _COSMETIC_PROPS else "error", f"TEXT_RUN_{prop.upper()}_MISMATCH", msg, nid)
        if not frame_style_mismatch and n_cmp < n_plan:
            add("error", "TEXT_RUN_COVERAGE", f"Text frame {nid}: InDesign formatting data covers {n_cmp} of {len(expected_contents)} characters.", nid)
        if frame_ok and not frame_style_mismatch and not (len(plan_paras) != len(ver_paras)):
            styled_exact_frames += 1

    # ------------------------------------------------------------------ metrics
    metrics = {
        "textFramesPlanned": len(plan_text),
        "textFramesVerified": len(verify_text),
        "textFramesCompared": compared_frames,
        "textFramesMissing": len(missing),
        "textFramesUnexpected": len(unexpected_tf),
        "textFramesContentExact": exact_content_frames,
        "textFramesStyledExact": styled_exact_frames,
        "charactersPlanned": planned_chars,
        "charactersVerified": verified_chars,
        "charactersMatched": matched_chars,
        "styleMismatchCharacters": style_mismatch_chars,
        "paragraphMismatches": paragraph_mismatch_count,
        "overflows": overflow_labels,
        "maxBaselineDriftPt": round(max(baseline_drifts), 3) if baseline_drifts else 0.0,
        "maxFrameGeometryDriftPt": round(max(geometry_drifts), 3) if geometry_drifts else 0.0,
        "imagesPlanned": len(plan_images),
        "linksVerified": len(vlinks),
        "linkStatuses": [str(lk.get("status", "")) for lk in vlinks],
        "itemCounts": dict(vstats),
        "allTextExact": bool(
            len(plan_text) == len(verify_text)
            and exact_content_frames == len(plan_text)
            and planned_chars == verified_chars
            and not overflow_labels
            and not missing
        ),
        "allFormattingExact": bool(style_mismatch_chars == 0 and paragraph_mismatch_count == 0),
    }
    return ValidationResult(issues=issues, metrics=metrics)
