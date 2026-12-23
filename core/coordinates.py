"""Coordinate-system conversion between Illustrator and InDesign.

Verified facts (see docs/TECHNICAL_ASSESSMENT.md):
  * Illustrator script geometry is in points, Y grows upward.
    An artboard rect is ``[left, top, right, bottom]`` with ``top > bottom``.
    The artboard origin is NOT necessarily (0, 0); real files can have
    negative coordinates far from the origin.
  * InDesign script geometry is in points when viewPreferences are set to
    POINTS; page bounds are ``[y1, x1, y2, x2]`` with Y growing downward and
    the page top-left at (0, 0).

This module is pure (no COM, no UI) and is unit-tested in tests/test_coordinates.py.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence

Point = tuple[float, float]
Rect = tuple[float, float, float, float]  # (left, top, right, bottom) in AI space


@dataclass(frozen=True)
class CoordinateSystemInfo:
    """Source (Illustrator) coordinate system description."""

    artboard_rect: Rect
    units: str = "points"
    y_axis: str = "up"

    @property
    def left(self) -> float:
        return self.artboard_rect[0]

    @property
    def top(self) -> float:
        return self.artboard_rect[1]

    @property
    def right(self) -> float:
        return self.artboard_rect[2]

    @property
    def bottom(self) -> float:
        return self.artboard_rect[3]

    @property
    def width(self) -> float:
        return abs(self.right - self.left)

    @property
    def height(self) -> float:
        return abs(self.top - self.bottom)


class TransformError(ValueError):
    pass


class CoordinateTransform:
    """Maps Illustrator document points -> InDesign page points (and back).

    ``page_width``/``page_height`` are the destination page dimensions in
    points. When they equal the artboard size the scale factor is 1.0.
    """

    def __init__(self, source: CoordinateSystemInfo, page_width: float, page_height: float) -> None:
        if source.width <= 0 or source.height <= 0:
            raise TransformError(f"Invalid artboard size: {source.width} x {source.height}")
        if page_width <= 0 or page_height <= 0:
            raise TransformError(f"Invalid page size: {page_width} x {page_height}")
        self.source = source
        self.page_width = float(page_width)
        self.page_height = float(page_height)
        self.scale_x = self.page_width / source.width
        self.scale_y = self.page_height / source.height

    # ------------------------------------------------------------------ conversion
    def to_page(self, point: Sequence[float]) -> Point:
        """Convert an Illustrator point (Y up) to an InDesign page point (Y down)."""
        x, y = float(point[0]), float(point[1])
        px = (x - self.source.left) * self.scale_x
        py = (self.source.top - y) * self.scale_y
        return (px, py)

    def to_source(self, point: Sequence[float]) -> Point:
        """Inverse of :meth:`to_page`."""
        px, py = float(point[0]), float(point[1])
        x = px / self.scale_x + self.source.left
        y = self.source.top - py / self.scale_y
        return (x, y)

    def to_page_rect(self, bounds: Sequence[float]) -> tuple[float, float, float, float]:
        """Convert AI ``[left, top, right, bottom]`` to InDesign geometric bounds
        ``[y_top, x_left, y_bottom, x_right]``.
        """
        left, top, right, bottom = (float(v) for v in bounds[:4])
        x1, y1 = self.to_page((left, top))  # top-left corner in AI (top edge)
        x2, y2 = self.to_page((right, bottom))  # bottom-right corner in AI
        xl, xr = min(x1, x2), max(x1, x2)
        yt, yb = min(y1, y2), max(y1, y2)
        return (yt, xl, yb, xr)

    def to_source_rect(self, geometric_bounds: Sequence[float]) -> Rect:
        """Inverse of :meth:`to_page_rect`."""
        yt, xl, yb, xr = (float(v) for v in geometric_bounds[:4])
        x1, y1 = self.to_source((xl, yt))
        x2, y2 = self.to_source((xr, yb))
        return (min(x1, x2), max(y1, y2), max(x1, x2), min(y1, y2))

    # ------------------------------------------------------------------ helpers
    def scale_length(self, value: float, axis: str = "y") -> float:
        """Scale a length from Illustrator points to page points."""
        f = self.scale_y if axis == "y" else self.scale_x
        return float(value) * f

    def to_page_path_points(self, points: Iterable[dict]) -> list[dict]:
        """Convert path point dicts ``{anchor,left,right,type}`` to page space."""
        out = []
        for pt in points:
            out.append(
                {
                    "a": list(self.to_page(pt["anchor"])),
                    "l": list(self.to_page(pt["left"])),
                    "r": list(self.to_page(pt["right"])),
                    "type": pt.get("type", "CORNER"),
                }
            )
        return out

    # ------------------------------------------------------------------ validation
    def page_bbox(self) -> tuple[float, float, float, float]:
        return (0.0, 0.0, self.page_height, self.page_width)

    def bounds_inside_page(self, geometric_bounds: Sequence[float], tolerance: float = 1.0) -> bool:
        yt, xl, yb, xr = geometric_bounds
        return (
            yt >= -tolerance
            and xl >= -tolerance
            and yb <= self.page_height + tolerance
            and xr <= self.page_width + tolerance
        )


def matrix_rotation_degrees(matrix: Sequence[float] | None) -> float:
    """Rotation angle (degrees, counter-clockwise in AI space) from an
    Illustrator matrix ``[a, b, c, d, tx, ty]``."""
    if not matrix or len(matrix) < 4:
        return 0.0
    a, b = float(matrix[0]), float(matrix[1])
    if abs(a) < 1e-12 and abs(b) < 1e-12:
        return 0.0
    deg = math.degrees(math.atan2(b, a))
    # normalise tiny floating noise
    if abs(deg) < 0.01:
        return 0.0
    return round(deg, 4)


def matrix_scale(matrix: Sequence[float] | None) -> tuple[float, float]:
    """Return (scale_x, scale_y) encoded in an Illustrator matrix."""
    if not matrix or len(matrix) < 4:
        return (1.0, 1.0)
    a, b, c, d = (float(matrix[i]) for i in range(4))
    sx = math.hypot(a, b)
    sy = math.hypot(c, d)
    return (sx or 1.0, sy or 1.0)
