"""Independent tests for the pure coordinate conversion module."""
from __future__ import annotations

import math

import pytest

from core.coordinates import (
    CoordinateSystemInfo,
    CoordinateTransform,
    TransformError,
    matrix_rotation_degrees,
    matrix_scale,
)


def test_artboard_zero_origin_y_up_to_y_down():
    cs = CoordinateSystemInfo(artboard_rect=(0, 0, 600, -400))
    tr = CoordinateTransform(cs, 600, 400)
    assert tr.scale_x == 1.0 and tr.scale_y == 1.0
    assert tr.to_page((0, 0)) == (0.0, 0.0)
    assert tr.to_page((100, -50)) == (100.0, 50.0)
    # bottom-right of the artboard maps to page bottom-right
    assert tr.to_page((600, -400)) == (600.0, 400.0)


def test_negative_artboard_origin_offsets_are_removed():
    # real artboard rect observed in asset1_source.ai
    cs = CoordinateSystemInfo(artboard_rect=(-2115.77329088224, -222.1474609375, -1285.171875, -598.88427734375))
    tr = CoordinateTransform(cs, cs.width, cs.height)
    assert tr.to_page((-2115.77329088224, -222.1474609375)) == pytest.approx((0.0, 0.0), abs=1e-9)
    assert tr.to_page((-1285.171875, -598.88427734375)) == pytest.approx((cs.width, cs.height), abs=1e-6)
    # a point in the middle of the artboard
    mid = (-1700.0, -400.0)
    px, py = tr.to_page(mid)
    assert 0 < px < cs.width
    assert 0 < py < cs.height
    assert tr.to_source((px, py)) == pytest.approx(mid, abs=1e-9)


def test_point_outside_artboard_gives_negative_or_large_page_coordinates():
    cs = CoordinateSystemInfo(artboard_rect=(-100, 50, 100, -150))
    tr = CoordinateTransform(cs, 200, 200)
    assert tr.to_page((-150, 50)) == (-50.0, 0.0)
    assert tr.to_page((0, 50)) == (100.0, 0.0)
    assert tr.to_page((0, 100)) == (100.0, -50.0)
    assert tr.to_page((0, -200)) == (100.0, 250.0)


def test_scale_when_page_size_differs_from_artboard():
    cs = CoordinateSystemInfo(artboard_rect=(0, 0, 300, -200))
    tr = CoordinateTransform(cs, 600, 400)
    assert tr.scale_x == 2.0 and tr.scale_y == 2.0
    assert tr.to_page((300, -200)) == (600.0, 400.0)
    assert tr.to_page((10, -20)) == (20.0, 40.0)
    assert tr.scale_length(1.5, "x") == 3.0
    assert tr.scale_length(1.5, "y") == 3.0
    assert tr.to_source((20, 40)) == pytest.approx((10, -20))


def test_to_page_rect_returns_indesign_geometric_bounds_order():
    cs = CoordinateSystemInfo(artboard_rect=(0, 0, 600, -400))
    tr = CoordinateTransform(cs, 600, 400)
    # AI bounds [left, top, right, bottom] -> ID [y_top, x_left, y_bottom, x_right]
    assert tr.to_page_rect((10, -20, 110, -70)) == pytest.approx((20.0, 10.0, 70.0, 110.0))
    assert tr.to_source_rect((20.0, 10.0, 70.0, 110.0)) == pytest.approx((10.0, -20.0, 110.0, -70.0))


def test_to_page_rect_handles_inverted_edges():
    cs = CoordinateSystemInfo(artboard_rect=(0, 0, 600, -400))
    tr = CoordinateTransform(cs, 600, 400)
    assert tr.to_page_rect((110, -70, 10, -20)) == pytest.approx((20.0, 10.0, 70.0, 110.0))


def test_path_points_convert_anchor_and_both_bezier_handles():
    cs = CoordinateSystemInfo(artboard_rect=(0, 0, 200, -100))
    tr = CoordinateTransform(cs, 200, 100)
    points = [{
        "anchor": (50, -20),
        "left": (40, -30),
        "right": (60, -10),
        "type": "SMOOTH",
    }]
    out = tr.to_page_path_points(points)
    assert out[0]["a"] == [50.0, 20.0]
    assert out[0]["l"] == [40.0, 30.0]
    assert out[0]["r"] == [60.0, 10.0]
    assert out[0]["type"] == "SMOOTH"


def test_invalid_dimensions_raise_transform_error():
    with pytest.raises(TransformError):
        CoordinateTransform(CoordinateSystemInfo(artboard_rect=(0, 0, 0, -10)), 10, 10)
    with pytest.raises(TransformError):
        CoordinateTransform(CoordinateSystemInfo(artboard_rect=(0, 0, 10, -10)), 0, 10)


def test_bounds_inside_page_and_page_bbox():
    cs = CoordinateSystemInfo(artboard_rect=(0, 0, 600, -400))
    tr = CoordinateTransform(cs, 600, 400)
    assert tr.page_bbox() == (0.0, 0.0, 400.0, 600.0)
    assert tr.bounds_inside_page((0, 0, 400, 600))
    assert not tr.bounds_inside_page((-5, 0, 400, 600), tolerance=1.0)
    assert tr.bounds_inside_page((-0.5, 0, 400, 600), tolerance=1.0)


def test_matrix_rotation_and_scale():
    assert matrix_rotation_degrees(None) == 0.0
    assert matrix_rotation_degrees([1, 0, 0, 1, 0, 0]) == 0.0
    assert matrix_rotation_degrees([0, 1, -1, 0, 10, 20]) == pytest.approx(90.0)
    assert matrix_rotation_degrees([0, -1, 1, 0, 0, 0]) == pytest.approx(-90.0)
    assert matrix_rotation_degrees([math.sqrt(0.5), math.sqrt(0.5), -math.sqrt(0.5), math.sqrt(0.5), 0, 0]) == pytest.approx(45.0)
    assert matrix_scale([2, 0, 0, 3, 0, 0]) == pytest.approx((2.0, 3.0))
    assert matrix_scale([0, 2, -3, 0, 0, 0]) == pytest.approx((2.0, 3.0))
    assert matrix_scale(None) == (1.0, 1.0)
