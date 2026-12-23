"""Generate tests/fixtures/sample_mixed.ai with a real Illustrator script.

The fixture is a small but feature-rich CMYK Illustrator document:
  * live Arabic and mixed Arabic/Latin text (right aligned) with mixed fonts/runs
  * multiple paragraphs, Western date 03-09-2026
  * English LTR text
  * rounded rectangles, dashed stroke, linear gradient, spot colour
  * embedded raster image inside the artboard
The generated .ai is saved as a real Adobe Illustrator file and is used as the
automated integration sample .ai for the ai-to-id project (it is not shipped
in the Windows release ZIP).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
FIXTURES.mkdir(parents=True, exist_ok=True)
PNG = FIXTURES / "sample_image.png"
AI = FIXTURES / "sample_mixed.ai"

from PIL import Image, ImageDraw


def make_png(out_png: Path) -> None:
    w, h = 480, 360
    im = Image.new("RGB", (w, h), "#F4E9DC")
    d = ImageDraw.Draw(im)
    # geometric Arabic-inspired tile pattern
    for gy in range(0, h, 60):
        for gx in range(0, w, 60):
            if ((gx // 60) + (gy // 60)) % 2 == 0:
                d.polygon([(gx + 30, gy + 6), (gx + 54, gy + 30), (gx + 30, gy + 54), (gx + 6, gy + 30)], fill="#ee3968")
                d.ellipse([gx + 20, gy + 20, gx + 40, gy + 40], fill="#F4E9DC")
            else:
                d.rectangle([gx + 8, gy + 8, gx + 52, gy + 52], outline="#450f22", width=3)
                d.ellipse([gx + 18, gy + 18, gx + 42, gy + 42], fill="#f8991d")
    # dark footer strip
    d.rectangle([0, h - 54, w, h], fill="#450f22")
    d.rectangle([0, h - 54, w // 2, h - 48], fill="#ee3968")
    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_png, "PNG")


TEXT_TITLE = "مرحباً بك في ai-to-id"
TEXT_SUBTITLE = "تحويل ملفات إليستريتور إلى إن ديزاين"
TEXT_MIXED = "مرحباً بك في ai-to-id 2026\rالإصدار 2.0 — 03-09-2026"
TEXT_DATE = "03-09-2026"
TEXT_EN = "ai-to-id — Editable text sample"


def j(s: str) -> str:
    return json.dumps(s, ensure_ascii=True)


JSX = r"""
(function () {
    var lines = [];
    var DOC_W = 640, DOC_H = 420;
    var doc = null;
    function log(s) { lines.push(String(s)); }
    function cmyk(c, m, y, k) { var v = new CMYKColor(); v.cyan = c; v.magenta = m; v.yellow = y; v.black = k; return v; }
    function rgb(r, g, b) { var v = new RGBColor(); v.red = r; v.green = g; v.blue = b; return v; }
    function step(label, fn) { try { var r = fn(); log("OK " + label + (r !== undefined ? " -> " + r : "")); } catch (e) { log("ERR " + label + ": " + String(e) + " line " + e.line); } }
    try {
        doc = app.documents.add(DocumentColorSpace.CMYK, DOC_W, DOC_H);
        doc.artboards[0].artboardRect = [0, 0, DOC_W, -DOC_H];
        doc.artboards[0].name = "Sample";
        var layer = doc.layers[0];
        layer.name = "Sample Layer";

        /* background card */
        step("background", function () {
            var bg = layer.pathItems.roundedRectangle(-20, 20, 600, 380, 18, 18);
            bg.name = "Background Card";
            bg.filled = true; bg.fillColor = cmyk(0, 4, 8, 2);
            bg.stroked = true; bg.strokeColor = cmyk(0, 0, 0, 55); bg.strokeWidth = 1.2;
            bg.strokeDashes = [7, 4];
        });

        /* gradient header band */
        step("gradient band", function () {
            var g = doc.gradients.add();
            g.name = "AI2ID Header Gradient";
            g.type = GradientType.LINEAR;
            g.gradientStops[0].rampPoint = 0;
            g.gradientStops[0].color = rgb(238, 57, 104);
            g.gradientStops[1].rampPoint = 100;
            g.gradientStops[1].color = rgb(69, 15, 34);
            var band = layer.pathItems.roundedRectangle(-32, 32, 576, 76, 12, 12);
            band.name = "Header Gradient Band";
            band.stroked = false; band.filled = true;
            var gc = new GradientColor();
            gc.gradient = g; gc.origin = [32, -70]; gc.length = 576; gc.angle = 0;
            band.fillColor = gc;
        });

        /* embedded raster image inside the artboard */
        step("placed+embed image", function () {
            var p = layer.placedItems.add();
            p.file = new File(__PNG__);
            p.width = 200; p.height = 150;
            p.position = [40, -130];
            log("placed count before embed=" + doc.placedItems.length);
            p.embed();
            log("placed after embed=" + doc.placedItems.length + " rasters=" + doc.rasterItems.length);
            if (doc.rasterItems.length) {
                var r = doc.rasterItems[0];
                r.name = "Embedded Sample Image";
                r.position = [40, -130];
                r.width = 200; r.height = 150;
                log("raster bounds=" + r.geometricBounds.join(",") + " embedded=" + r.embedded);
            }
        });

        /* spot colour circle */
        step("spot colour", function () {
            var spot = doc.spots.add();
            spot.name = "ai-to-id Spot Pink";
            spot.colorType = ColorModel.SPOT;
            spot.color = cmyk(0, 93, 50, 0);
            var sc = new SpotColor();
            sc.spot = spot; sc.tint = 80;
            var circ = layer.pathItems.ellipse(-322, 58, 74, 74);
            circ.name = "Spot Accent Circle";
            circ.filled = true; circ.fillColor = sc;
            circ.stroked = true; circ.strokeColor = cmyk(0, 0, 0, 70); circ.strokeWidth = 1.5;
            log("spot tints=" + sc.tint + " spotName=" + sc.spot.name);
        });

        /* compound path: ring made of two circles (even-odd / opposite winding) */
        step("ring", function () {
            var outer = layer.pathItems.ellipse(-322, 150, 74, 74);
            var inner = layer.pathItems.ellipse(-336, 164, 46, 46);
            var cp = layer.compoundPathItems.add();
            inner.move(cp, ElementPlacement.PLACEATEND);
            outer.move(cp, ElementPlacement.PLACEATEND);
            cp.name = "Ring Compound";
            cp.pathItems[0].filled = true; cp.pathItems[0].fillColor = cmyk(70, 15, 20, 5);
            cp.pathItems[0].stroked = false;
            cp.pathItems[0].evenodd = false;
            log("compound paths=" + layer.compoundPathItems.length);
        });

        /* helper for text */
        function addPointText(contents, x, y, fontName, size, color, justification) {
            var tf = layer.textFrames.pointText([x, y]);
            tf.contents = contents;
            var ca = tf.textRange.characterAttributes;
            ca.textFont = app.textFonts.getByName(fontName);
            ca.size = size;
            ca.fillColor = color;
            if (justification) { tf.textRange.paragraphAttributes.justification = justification; }
            tf.name = contents.substring(0, 18);
            return tf;
        }

        step("title", function () {
            var tf = addPointText(__TITLE__, 592, -74, "Arial-BoldMT", 25, rgb(255, 255, 255), Justification.RIGHT);
            tf.textRange.characterAttributes.digitSet = DigitSetType.ARABIC_DIGITS;
            log("title anchor=" + tf.anchor.join(",") + " bounds=" + tf.geometricBounds.join(","));
        });
        step("subtitle", function () {
            addPointText(__SUBTITLE__, 592, -95, "ArialMT", 11.5, rgb(255, 255, 255), Justification.RIGHT);
        });
        step("mixed arabic frame", function () {
            var tf = addPointText(__MIXED__, 592, -156, "ArialMT", 15, cmyk(0, 0, 0, 92), Justification.RIGHT);
            var n = tf.contents.length;
            /* colour the Latin brand name inside the first paragraph */
            var brand = "ai-to-id";
            var idx = __MIXED__.indexOf(brand);
            if (idx >= 0) {
                for (var b = 0; b < brand.length; b++) {
                    var r = tf.characters[idx + b].characterAttributes;
                    r.textFont = app.textFonts.getByName("Arial-BoldMT");
                    r.fillColor = rgb(238, 57, 104);
                    r.size = 16;
                }
            }
            /* highlight the date in the second paragraph */
            var di = __MIXED__.indexOf(__DATE__);
            if (di >= 0) {
                for (var k = 0; k < __DATE__.length; k++) {
                    var ca = tf.characters[di + k].characterAttributes;
                    ca.textFont = app.textFonts.getByName(k === 2 || k === 5 ? "ArialMT" : "Arial-BoldMT");
                    ca.fillColor = cmyk(0, 0, 0, 92);
                    ca.digitSet = DigitSetType.ARABIC_DIGITS;
                }
            }
            log("mixed len=" + n + " paragraphs=" + tf.paragraphs.length + " anchor=" + tf.anchor.join(","));
        });
        step("standalone date", function () {
            var tf = addPointText(__DATE__, 592, -204, "ArialMT", 20, cmyk(0, 0, 0, 92), Justification.RIGHT);
            for (var k = 0; k < __DATE__.length; k++) {
                var ca = tf.characters[k].characterAttributes;
                ca.textFont = app.textFonts.getByName(k === 2 || k === 5 ? "ArialMT" : "Arial-BoldMT");
                ca.size = 20;
                ca.digitSet = DigitSetType.ARABIC_DIGITS;
            }
        });
        step("english frame", function () {
            var tf = addPointText(__EN__, 40, -366, "ArialMT", 14, cmyk(0, 0, 0, 90), Justification.LEFT);
            var s = tf.contents;
            var i = s.indexOf("Editable");
            if (i >= 0) {
                tf.characters[i].characterAttributes.textFont = app.textFonts.getByName("Arial-BoldMT");
                tf.characters[i].characterAttributes.fillColor = rgb(238, 57, 104);
            }
        });

        doc.selection = null;
        var opts = new IllustratorSaveOptions();
        opts.pdfCompatible = false;
        opts.compressed = true;
        opts.embedICCProfile = true;
        doc.saveAs(new File(__AI__), opts);
        log("saved=" + (new File(__AI__)).exists);
    } catch (e) {
        log("FATAL " + String(e) + " line " + e.line);
    } finally {
        try { if (doc) { doc.close(SaveOptions.DONOTSAVECHANGES); } } catch (e2) {}
    }
    return lines.join("\n");
}());
"""


def _scrub_author_metadata(path: Path) -> None:
    """Remove the machine owner's Illustrator author name from the .ai file.

    Illustrator writes ``%%For: (<registered user name>)`` into the PDF-compatible
    header comment. The replacement keeps the exact byte length so all internal
    offsets stay valid.
    """
    data = path.read_bytes()

    def repl(match: re.Match[bytes]) -> bytes:
        prefix, suffix = b"%%For: (", b")"
        body_len = len(match.group(0)) - len(prefix) - len(suffix)
        generic = b"ai-to-id sample"
        body = (generic + b" " * body_len)[:body_len]
        return prefix + body + suffix

    cleaned = re.sub(rb"%%For: \([^)]*\)", repl, data)
    if cleaned != data:
        path.write_bytes(cleaned)


def main() -> int:
    # Build inside a neutral staging directory (not under the user's profile or
    # the developer checkout) so the generated .ai does not embed personal
    # paths in its link/XMP metadata.
    staging = Path(os.environ.get("SystemDrive", "C:") + os.sep) / "ai-to-id-fixture-build"
    try:
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir(parents=True)
    except OSError:
        staging = Path(tempfile.mkdtemp(prefix="ai-to-id-fixture-"))
    build_png = staging / "sample_image.png"
    build_ai = staging / "sample_mixed.ai"
    try:
        make_png(build_png)
        if build_ai.exists():
            build_ai.unlink()
        code = (
            JSX.replace("__PNG__", j(build_png.as_posix()))
            .replace("__AI__", j(build_ai.as_posix()))
            .replace("__TITLE__", j(TEXT_TITLE))
            .replace("__SUBTITLE__", j(TEXT_SUBTITLE))
            .replace("__MIXED__", j(TEXT_MIXED))
            .replace("__DATE__", j(TEXT_DATE))
            .replace("__EN__", j(TEXT_EN))
        )
        # Write the generated ExtendScript into a temporary directory so fixture
        # generation never creates working files inside the repository.
        assert code.isascii(), "generated JSX must stay ASCII for ExtendScript"
        import win32com.client

        with tempfile.TemporaryDirectory(prefix="ai-to-id-fixture-") as tmp:
            jsx_path = Path(tmp) / "_make_fixture.jsx"
            jsx_path.write_text(code, encoding="ascii")
            app = win32com.client.Dispatch("Illustrator.Application")
            print(app.DoJavaScriptFile(str(jsx_path)))
        _scrub_author_metadata(build_ai)
        FIXTURES.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(build_png, PNG)
        shutil.copyfile(build_ai, AI)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    print("fixture exists", AI.exists(), AI.stat().st_size if AI.exists() else 0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
