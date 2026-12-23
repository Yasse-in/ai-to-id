"""Color model and mapping to InDesign color specifications.

Rules:
  * CMYK stays CMYK (never silently converted to RGB).
  * RGB stays RGB.
  * Gray is preserved exactly as K-only CMYK in CMYK documents (or R=G=B in
    RGB documents) and the mapping is recorded.
  * Spot colors keep their name, tint and base color.
  * Gradients keep stops, ramp points, midpoints, angle, origin and length.
  * Pattern / unknown color types are unsupported and reported.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .coordinates import CoordinateTransform


@dataclass
class GradientStop:
    ramp: float = 0.0
    mid: float = 50.0
    color: "Color" = field(default_factory=lambda: Color(type="none"))

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "GradientStop":
        return cls(
            ramp=float(d.get("ramp", 0) or 0),
            mid=float(d.get("mid", 50) or 50),
            color=Color.from_dict(d.get("color") or {"type": "none"}),
        )

    def to_dict(self) -> dict[str, Any]:
        return {"ramp": self.ramp, "mid": self.mid, "color": self.color.to_dict()}


@dataclass
class Color:
    type: str = "none"
    values: list[float] = field(default_factory=list)
    name: str = ""
    tint: float = 100.0
    base: "Color | None" = None
    gradient_type: str = "linear"
    angle: float = 0.0
    origin: list[float] = field(default_factory=list)
    length: float = 0.0
    stops: list[GradientStop] = field(default_factory=list)

    # ------------------------------------------------------------------ parsing
    @classmethod
    def from_dict(cls, d: dict[str, Any] | None) -> "Color":
        if not d:
            return cls(type="none")
        t = str(d.get("type", "none"))
        c = cls(type=t)
        if t in ("cmyk", "rgb", "gray"):
            c.values = [float(v) for v in (d.get("values") or [])]
        elif t == "spot":
            c.name = str(d.get("name", ""))
            c.tint = float(d.get("tint", 100) or 100)
            base = d.get("base")
            c.base = cls.from_dict(base) if isinstance(base, dict) else cls(type="none")
        elif t == "gradient":
            c.name = str(d.get("name", ""))
            c.gradient_type = str(d.get("gradientType", d.get("gradient_type", "linear")) or "linear").lower()
            c.angle = float(d.get("angle", 0) or 0)
            c.origin = [float(v) for v in (d.get("origin") or [])]
            c.length = float(d.get("length", 0) or 0)
            c.stops = [GradientStop.from_dict(s) for s in (d.get("stops") or [])]
        elif t == "pattern":
            c.name = str(d.get("name", ""))
        return c

    def to_dict(self) -> dict[str, Any]:
        if self.type in ("cmyk", "rgb", "gray"):
            return {"type": self.type, "values": list(self.values)}
        if self.type == "spot":
            return {
                "type": "spot",
                "name": self.name,
                "tint": self.tint,
                "base": self.base.to_dict() if self.base else {"type": "none"},
            }
        if self.type == "gradient":
            return {
                "type": "gradient",
                "name": self.name,
                "gradientType": self.gradient_type,
                "angle": self.angle,
                "origin": list(self.origin),
                "length": self.length,
                "stops": [s.to_dict() for s in self.stops],
            }
        if self.type == "pattern":
            return {"type": "pattern", "name": self.name}
        return {"type": self.type}

    # ------------------------------------------------------------------ helpers
    def is_none(self) -> bool:
        return self.type == "none"

    def is_supported(self) -> bool:
        if self.type in ("none", "cmyk", "rgb", "gray", "spot"):
            return True
        if self.type == "gradient":
            return bool(self.stops) and all(s.color.is_supported() and s.color.type in ("cmyk", "rgb", "gray", "spot") for s in self.stops)
        return False

    def key(self) -> str:
        """Stable identity used to de-duplicate swatches in the destination."""
        if self.type in ("cmyk", "rgb", "gray"):
            return self.type + ":" + ",".join(f"{round(v, 4):g}" for v in self.values)
        if self.type == "spot":
            return "spot:" + self.name + ":" + (self.base.key() if self.base else "")
        if self.type == "gradient":
            return "gradient:" + ",".join(f"{s.ramp:g}/{s.mid:g}/{s.color.key()}" for s in self.stops)
        return self.type

    def descriptor(self) -> str:
        if self.type == "none":
            return "None"
        if self.type == "cmyk":
            return "C={:g} M={:g} Y={:g} K={:g}".format(*(self.values + [0, 0, 0, 0])[:4])
        if self.type == "rgb":
            return "R={:g} G={:g} B={:g}".format(*(self.values + [0, 0, 0])[:3])
        if self.type == "gray":
            return "Gray={:g}".format(self.values[0] if self.values else 0)
        if self.type == "spot":
            return f"Spot {self.name} {self.tint:g}%"
        if self.type == "gradient":
            return f"Gradient {self.name}"
        return self.type


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(v)))


def to_indesign_spec(
    color: Color,
    doc_color_space: str = "CMYK",
    transform: CoordinateTransform | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Convert a :class:`Color` into the plan color spec consumed by import_id.jsx.

    Returns ``(spec, warnings)``.
    """
    warns: list[str] = []
    if color is None or color.type == "none":
        return {"kind": "none"}, warns

    if color.type == "cmyk":
        v = list(color.values) + [0, 0, 0, 0]
        return {"kind": "process", "space": "CMYK", "values": [_clamp(x, 0, 100) for x in v[:4]]}, warns

    if color.type == "rgb":
        v = list(color.values) + [0, 0, 0]
        return {"kind": "process", "space": "RGB", "values": [_clamp(x, 0, 255) for x in v[:3]]}, warns

    if color.type == "gray":
        g = _clamp(color.values[0] if color.values else 0, 0, 100)
        if str(doc_color_space).upper() == "RGB":
            r = round(g * 255.0 / 100.0, 4)
            return {"kind": "process", "space": "RGB", "values": [r, r, r], "mappedFrom": "gray"}, warns
        k = round(100.0 - g, 4)
        return {"kind": "process", "space": "CMYK", "values": [0, 0, 0, k], "mappedFrom": "gray->K"}, warns

    if color.type == "spot":
        base = color.base or Color(type="cmyk", values=[0, 0, 0, 100])
        if base.type == "cmyk":
            v = (list(base.values) + [0, 0, 0, 0])[:4]
            spec = {"kind": "spot", "name": color.name or "Spot", "space": "CMYK", "values": [_clamp(x, 0, 100) for x in v], "tint": _clamp(color.tint, 0, 100)}
        elif base.type == "rgb":
            v = (list(base.values) + [0, 0, 0])[:3]
            spec = {"kind": "spot", "name": color.name or "Spot", "space": "RGB", "values": [_clamp(x, 0, 255) for x in v], "tint": _clamp(color.tint, 0, 100)}
        elif base.type == "gray":
            g = _clamp(base.values[0] if base.values else 0, 0, 100)
            spec = {"kind": "spot", "name": color.name or "Spot", "space": "CMYK", "values": [0, 0, 0, round(100.0 - g, 4)], "tint": _clamp(color.tint, 0, 100), "mappedFrom": "gray->K"}
        else:
            warns.append(f"Spot color '{color.name}' has an unsupported base color type '{base.type}'; using K-only fallback.")
            spec = {"kind": "spot", "name": color.name or "Spot", "space": "CMYK", "values": [0, 0, 0, 100], "tint": _clamp(color.tint, 0, 100)}
        return spec, warns

    if color.type == "gradient":
        stops = []
        for s in color.stops:
            sub, w = to_indesign_spec(s.color, doc_color_space, transform)
            warns.extend(w)
            if sub["kind"] not in ("process", "spot"):
                warns.append(f"Gradient '{color.name}': stop color type '{s.color.type}' is not supported; stop skipped.")
                continue
            stops.append({"ramp": _clamp(s.ramp, 0, 100), "mid": _clamp(s.mid, 0, 100), "color": sub})
        if len(stops) < 2:
            warns.append(f"Gradient '{color.name}' has fewer than two usable stops; fill dropped.")
            return {"kind": "none"}, warns
        origin = list(color.origin[:2])
        page_origin = None
        length = color.length
        angle = color.angle
        if transform is not None and len(origin) == 2:
            page_origin = list(transform.to_page(origin))
            length = transform.scale_length(color.length, "y")
            # InDesign measures the gradient angle counter-clockwise from the
            # horizontal in its Y-down page space, so the AI angle is negated.
            angle = -color.angle
        spec = {
            "kind": "gradient",
            "name": color.name or "AI2ID Gradient",
            "gradientType": "RADIAL" if color.gradient_type.startswith("radial") else "LINEAR",
            "angle": angle,
            "length": length,
            "origin": page_origin,
            "stops": stops,
        }
        return spec, warns

    if color.type == "pattern":
        warns.append(f"Pattern color '{color.name}' is not supported; fill/stroke dropped.")
        return {"kind": "none"}, warns

    warns.append(f"Unknown color type '{color.type}' is not supported; fill/stroke dropped.")
    return {"kind": "none"}, warns
