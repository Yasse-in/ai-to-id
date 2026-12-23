"""Color mapping tests: no silent CMYK -> RGB and lossless gradient/spot data."""
from __future__ import annotations

import pytest

from core.colors import Color, GradientStop, to_indesign_spec
from core.coordinates import CoordinateSystemInfo, CoordinateTransform


def _transform():
    return CoordinateTransform(CoordinateSystemInfo(artboard_rect=(0, 0, 200, -100)), 200, 100)


def test_cmyk_stays_cmyk():
    c = Color(type="cmyk", values=[10, 20, 30, 40])
    spec, warns = to_indesign_spec(c, "CMYK")
    assert spec == {"kind": "process", "space": "CMYK", "values": [10.0, 20.0, 30.0, 40.0]}
    assert warns == []


def test_cmyk_is_not_converted_even_in_rgb_document():
    c = Color(type="cmyk", values=[0, 100, 0, 0])
    spec, warns = to_indesign_spec(c, "RGB")
    assert spec["space"] == "CMYK"
    assert spec["values"] == [0.0, 100.0, 0.0, 0.0]
    assert warns == []


def test_rgb_stays_rgb_and_clamps():
    c = Color(type="rgb", values=[300, -5, 128])
    spec, warns = to_indesign_spec(c, "CMYK")
    assert spec == {"kind": "process", "space": "RGB", "values": [255.0, 0.0, 128.0]}
    assert warns == []


def test_gray_maps_to_k_only_in_cmyk_document_and_records_mapping():
    c = Color(type="gray", values=[25])
    spec, warns = to_indesign_spec(c, "CMYK")
    assert spec["kind"] == "process" and spec["space"] == "CMYK"
    assert spec["values"] == [0, 0, 0, 75.0]
    assert spec["mappedFrom"] == "gray->K"
    assert warns == []


def test_gray_maps_to_equal_rgb_in_rgb_document():
    c = Color(type="gray", values=[50])
    spec, warns = to_indesign_spec(c, "RGB")
    assert spec["space"] == "RGB"
    assert spec["values"] == pytest.approx([127.5, 127.5, 127.5])
    assert spec["mappedFrom"] == "gray"
    assert warns == []


def test_spot_keeps_name_tint_and_base_color():
    c = Color(type="spot", name="PANTONE 219 C", tint=80, base=Color(type="cmyk", values=[0, 100, 35, 0]))
    spec, warns = to_indesign_spec(c, "CMYK")
    assert spec == {"kind": "spot", "name": "PANTONE 219 C", "space": "CMYK", "values": [0.0, 100.0, 35.0, 0.0], "tint": 80.0}
    assert warns == []


def test_spot_with_rgb_base_and_blends_are_clamped():
    c = Color(type="spot", name="RGB Spot", tint=150, base=Color(type="rgb", values=[-10, 50, 300]))
    spec, warns = to_indesign_spec(c, "CMYK")
    assert spec["space"] == "RGB"
    assert spec["values"] == [0.0, 50.0, 255.0]
    assert spec["tint"] == 100.0
    assert warns == []


def test_spot_with_unsupported_base_falls_back_with_warning():
    c = Color(type="spot", name="Weird", tint=50, base=Color(type="pattern", name="p"))
    spec, warns = to_indesign_spec(c, "CMYK")
    assert spec["name"] == "Weird" and spec["values"] == [0, 0, 0, 100.0] and spec["tint"] == 50.0
    assert any("unsupported base color" in w for w in warns)


def test_gradient_preserves_stops_origin_length_and_negates_angle():
    grad = Color(
        type="gradient",
        name="Header",
        gradient_type="linear",
        angle=30.0,
        origin=[10.0, -80.0],
        length=200.0,
        stops=[
            GradientStop(ramp=0, mid=50, color=Color(type="rgb", values=[255, 0, 0])),
            GradientStop(ramp=100, mid=35, color=Color(type="cmyk", values=[0, 100, 0, 0])),
        ],
    )
    spec, warns = to_indesign_spec(grad, "CMYK", _transform())
    assert warns == []
    assert spec["kind"] == "gradient" and spec["gradientType"] == "LINEAR"
    assert spec["origin"] == [10.0, 80.0]
    assert spec["length"] == 200.0
    assert spec["angle"] == -30.0
    assert [s["ramp"] for s in spec["stops"]] == [0.0, 100.0]
    assert [s["mid"] for s in spec["stops"]] == [50.0, 35.0]
    assert spec["stops"][0]["color"]["space"] == "RGB"
    assert spec["stops"][1]["color"]["space"] == "CMYK"


def test_gradient_with_radial_type():
    grad = Color(type="gradient", name="Rad", gradient_type="radial", origin=[0, -10], length=50,
                  stops=[GradientStop(0, 50, Color(type="gray", values=[100])), GradientStop(100, 50, Color(type="gray", values=[0]))])
    spec, warns = to_indesign_spec(grad, "CMYK", _transform())
    assert spec["gradientType"] == "RADIAL"
    assert warns == []
    assert [s["color"]["values"] for s in spec["stops"]] == [[0, 0, 0, 0.0], [0, 0, 0, 100.0]]


def test_gradient_with_fewer_than_two_stops_is_dropped_with_warning():
    grad = Color(type="gradient", name="Broken", stops=[GradientStop(0, 50, Color(type="cmyk", values=[0, 0, 0, 100]))])
    spec, warns = to_indesign_spec(grad, "CMYK", _transform())
    assert spec == {"kind": "none"}
    assert any("fewer than two usable stops" in w for w in warns)


def test_pattern_and_unknown_are_reported_not_silently_dropped():
    spec, warns = to_indesign_spec(Color(type="pattern", name="Dots"), "CMYK")
    assert spec == {"kind": "none"} and any("Pattern" in w for w in warns)
    spec, warns = to_indesign_spec(Color(type="lab", values=[1, 2, 3]), "CMYK")
    assert spec == {"kind": "none"} and any("Unknown color type" in w for w in warns)


def test_none_color_and_roundtrip():
    spec, warns = to_indesign_spec(None, "CMYK")
    assert spec == {"kind": "none"} and warns == []
    for raw in [
        {"type": "cmyk", "values": [1, 2, 3, 4]},
        {"type": "rgb", "values": [1, 2, 3]},
        {"type": "gray", "values": [40]},
        {"type": "spot", "name": "S", "tint": 25, "base": {"type": "cmyk", "values": [0, 0, 0, 100]}},
        {"type": "gradient", "name": "G", "gradientType": "linear", "angle": 10, "origin": [1, 2], "length": 5,
         "stops": [{"ramp": 0, "mid": 50, "color": {"type": "rgb", "values": [0, 0, 0]}}]},
        {"type": "none"},
    ]:
        c = Color.from_dict(raw)
        assert Color.from_dict(c.to_dict()).to_dict() == c.to_dict()
    assert Color.from_dict({"type": "cmyk", "values": [1, 2, 3, 4]}).key() == "cmyk:1,2,3,4"
