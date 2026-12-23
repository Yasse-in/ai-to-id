# ai-to-id

<p align="center">
  <img src="brand/Logo.svg" alt="ai-to-id — Adobe Illustrator to Adobe InDesign Conversion Studio" width="340">
</p>

**Adobe Illustrator to Adobe InDesign Conversion Studio**

`ai-to-id` is a Windows desktop application that converts Adobe Illustrator `.ai` files into native, editable Adobe InDesign `.indd` documents through the installed Adobe Illustrator and Adobe InDesign COM automation interfaces.

The highest priority is **live text — especially Arabic and RTL text**. Nothing is outlined, flattened or reordered. Every saved document is re-opened read-only in InDesign and verified character-by-character before a conversion status is reported.

**Current release:** `v1.0.0` (Windows x64, private repository)

---

## Features

- **Live, editable text** — Illustrator text frames, paragraphs and per-character runs are mapped to native InDesign text frames with matching contents, fonts, sizes, leading, tracking, fills, strokes, digits, ligatures and paragraph properties. Text is never converted to outlines.
- **Arabic and RTL support** — right-to-left paragraph direction, Adobe World-Ready Paragraph Composer, Arabic-Indic / Hindi digit sets, tatweel, diacritics and whitespace are preserved exactly. There is no manual string reversal and no text normalisation.
- **Correct numeric sequences in RTL text** — dates and other Western numeric runs split across separately formatted runs (for example `03-09-2026`) are kept in Illustrator's visual order using a character-direction override; the story text, paragraph direction and digit set stay unchanged.
- **Vector artwork** — paths and compound paths with cubic Bezier handles, rounded corners, fills/strokes, caps, joins, miter limits, dashes, opacity, common blend modes, groups with correct stacking order, CMYK/RGB/Gray/Spot colors and gradients. CMYK is never silently converted to RGB.
- **Images and assets** — embedded rasters are exported into the job package `Assets/` folder; linked images are copied there. The package is published with relative `Assets/...` references and verified to resolve from a moved published folder.
- **Honest statuses** — `SUCCESS`, `SUCCESS WITH WARNINGS`, `PARTIAL`, `FAILED`, derived from verification evidence rather than assumption.
- **Reports for every job** — machine-readable `report.json` and human-readable `report.md`.
- **Source safety** — the source `.ai` is opened read-only and never written to; its SHA-256 is checked before and after conversion.
- **No silent overwrite** — an existing destination `.indd` or asset file stops the job with `OUTPUT_EXISTS` unless overwriting is explicitly enabled.
- **Bilingual desktop UI** — English and Arabic interface (mirrored RTL layout) with Home, Analysis, Conversion, Results and Settings screens.
- **Official branding** — approved logo and application icon from `brand/` are used in the UI, executable and documentation.

| Home (English) | Home (العربية) |
| --- | --- |
| ![Home EN](docs/screenshots/home-en.png) | ![Home AR](docs/screenshots/home-ar.png) |

| Source analysis | Conversion results |
| --- | --- |
| ![Analysis EN](docs/screenshots/analysis-en.png) | ![Results EN](docs/screenshots/results-en.png) |

---

## Supported conversion workflow

```
Illustrator .ai
   │  Adobe Illustrator COM (read-only extraction)
   ▼
extract.json + exported Assets/
   │  pure-Python plan (geometry, colours, typography, RTL rules)
   ▼
import_plan.json
   │  Adobe InDesign COM (native document creation)
   ▼
package/<name>.indd + package/Assets/
   │  read-only InDesign verification + validation against the plan
   ▼
publish → destination/<name>.indd
          destination/Assets/...
          destination/<name>_report.json
          destination/<name>_report.md
          destination/<name>_preview.png
```

The pipeline runs: **preflight → extract → plan → import → verify → validate → source-integrity check → publish → report**.

### Editable InDesign output

The generated `.indd` is a normal InDesign document:

- Text remains live in text frames and can be edited with the Type tool. Arabic frames keep RTL story/paragraph direction and the World-Ready composer; per-character formatting stays in live runs.
- Vector objects are native InDesign paths, compound paths, groups and colors; they are not embedded previews.
- Placed images are linked to the `Assets/` folder next to the `.indd` (InDesign resolves this document-relative folder when the package is moved).
- A preview PNG is rendered from the saved `.indd` for quick visual inspection.

### Status meanings

| Status | Meaning |
| --- | --- |
| `SUCCESS` | Document created, verified and validated with zero warnings or errors. |
| `SUCCESS WITH WARNINGS` | Verified and validated, but documented warnings remain (for example single-child group simplified, clipping mask imported unclipped, missing font substitution, gradient on text replaced by first stop). |
| `PARTIAL` | An `.indd` exists, but something is incomplete or not fully verified (unsupported object skipped, off-artboard artwork skipped, missing asset, overset/missing text, validation error, run-limit reached, verification failure). |
| `FAILED` | No usable deliverable was produced or published (source missing/invalid, destination exists without overwrite permission, Adobe COM failure, import failure, publish failure). |

`PARTIAL` output is still published when publishing succeeded, with the report explaining every omission. A clean status is never reported when validation errors or omissions exist.

---

## Arabic and RTL text

- Text contents are copied verbatim as Unicode; no diacritics, tatweel, whitespace, bidi marks or punctuation are removed or normalised.
- RTL paragraph direction and Arabic framing come from Illustrator's paragraph attributes. Missing/unknown direction is inferred only when necessary and reported as `TEXT_DIRECTION_GUESSED`.
- Per-character runs keep font, size, leading, fill, stroke, tracking, baseline shift, scales, rotation, underline, strikethrough, capitalization, digit set, character direction, ligatures and no-break flags.
- Numeric sequences in RTL frames are handled by `_apply_numeric_direction_overrides` (documented above).
- Missing fonts do not destroy text: the text stays live and editable, and the report tells you which font InDesign lacked so it can be installed for exact typography.

---

## Requirements

### Running the Windows release

- Windows 10 or 11, 64-bit
- Adobe Illustrator with COM/ExtendScript scripting (verified with **Illustrator 30.8.2 / 2026**)
- Adobe InDesign with COM scripting (verified with **InDesign 22.0.1.10 / 2027**; 21.6 is installed on the test machine but was not the end-to-end test target)
- The fonts used by your source document should be installed for exact typography; otherwise the conversion reports missing/substituted fonts.

### Running from source

- Python 3.12 (verified with 3.12.10)
- Packages in [`requirements.txt`](requirements.txt): `PySide6>=6.6` (verified 6.8.3), `pywin32>=306` (build 312), `Pillow>=10.0`, `pytest>=8.0`, `pyinstaller>=6.10` (verified 6.22.3)

---

## Installation and launch

### Option A — Download the Windows release (recommended)

1. Open the release page: **https://github.com/Yasse-in/ai-to-id/releases/tag/v1.0.0**
2. Download **`ai-to-id-v1.0.0-windows-x64.zip`**.
3. Extract the ZIP to a writable folder of your choice.
4. Run **`AI2ID Studio.exe`** from the extracted `AI2ID Studio` folder.

Direct asset URL: `https://github.com/Yasse-in/ai-to-id/releases/download/v1.0.0/ai-to-id-v1.0.0-windows-x64.zip`

> The ZIP contains the complete one-folder runtime (EXE + `_internal` runtime files + adapters + official icon assets). No Python installation is needed. The executable is not code-signed, so Windows SmartScreen may ask for confirmation on first launch. Keep the `_internal` folder next to the EXE.

### Option B — Run from source

```powershell
git clone https://github.com/Yasse-in/ai-to-id.git
cd ai-to-id
pip install -r requirements.txt

python main.py
```

Headless conversion from source:

```powershell
python -X utf8 main.py --convert "C:\path\to\file.ai" --output "C:\path\to\destination"
```

Exit codes: `0` = `SUCCESS` / `SUCCESS WITH WARNINGS`, `2` = `PARTIAL`, `1` = `FAILED`.

Optional flags: `--workspace DIR`, `--overwrite`, `--image-scale 50..600`, `--no-images`, `--no-preview`, `--verbose`.

---

## How to use the application

1. **Home** — choose or drag-and-drop a source `.ai` file, choose a destination folder, then select **Analyze source** or **Convert to InDesign**.
2. **Analysis** — read-only Illustrator extraction: artboard size, color space, layers, object counts, live text frames, fonts used, findings and destination-collision check.
3. **Conversion** — choose raster export scale, image export, preview rendering and explicit overwrite permission (off by default), then start the conversion and follow the live progress log.
4. **Results** — see the status badge and explanation, verification summary, issues table, rendered InDesign preview, and open the `.indd`, output folder, JSON report or Markdown report.
5. **Settings** — choose English/العربية, workspace folder, default destination folder, reference executable paths, log level, default raster scale and export behaviour. Preferences are stored per user under `%APPDATA%\ai-to-id\`.

The interface language can also be switched from the sidebar at any time.

---

## Output and workspace layout

Published files (for source `poster.ai` and destination `D:\Output`):

```
D:\Output\
  poster.indd
  poster_report.json
  poster_report.md
  poster_preview.png
  Assets\
    ai-to-id_<token>_raster_0001.png ...
    ai-to-id_<token>_linked_0001.ext ...
```

Job workspace (default `workspace\jobs\<jobId>\` next to the project/executable, with fallback to `%APPDATA%\ai-to-id\workspace` if not writable):

```
jobs\<jobId>\
  extract.json                 Illustrator extraction (schema 1.0)
  import_plan.json             executable InDesign import plan
  import_result.json           InDesign import summary
  verify_result.json           read-only read-back of the saved .indd
  validation_result.json       plan-vs-document validation metrics/issues
  package\
    poster.indd                first save; links to package\Assets
    Assets\...
  preview.png
  report.json / report.md
  logs\import_progress.log
```

Publishing checks all destination collisions before writing anything, copies assets first and the `.indd` last using atomic replacement. When overwriting is not allowed, existing destination `.indd`/asset files are never touched.

---

## Project layout

```
ai-to-id/
├── main.py                   GUI / CLI / isolated packaging smoke-test entry point
├── app/                      config, logging, portable & PyInstaller-aware paths
├── core/                     coordinates, colors, Arabic helpers, models, JSON IO, validation
├── adapters/
│   ├── com.py                direct COM sessions for Illustrator & InDesign
│   ├── ai_adapter.py         Illustrator extraction adapter
│   ├── id_adapter.py         InDesign import/verification adapter
│   ├── illustrator/          extract_ai.jsx (ES3 extractor)
│   └── indesign/             import_id.jsx, verify_id.jsx, list_fonts.jsx (ES3)
├── conversion/               plan.py (pure mapping), pipeline.py, analysis.py
├── ui/                       PySide6 pages, theme, i18n, workers, widgets
├── brand/                    official approved brand identity (source of truth)
│   ├── Logo.svg              official horizontal logo
│   └── Icon.svg              official application icon
├── assets/                   derived runtime copies of the official brand assets + icon
├── tests/                    unit, offscreen UI, integration tests + generated fixture
├── tools/                    build_exe.ps1, make_sample_fixture.py
├── docs/                     architecture, limitations, technical assessment, dev log, screenshots
├── dist/AI2ID Studio/        Windows one-folder application (AI2ID Studio.exe + _internal)
├── ai-to-id.spec             PyInstaller build definition
├── version_info.txt          Windows EXE version resource (ProductName ai-to-id, 1.0.0)
├── requirements.txt, pytest.ini
├── README.md, AI_HANDOVER.md
```

`AI_HANDOVER.md` is the developer handover for future AI agents working on this repository.

### Brand assets

`brand/Logo.svg` and `brand/Icon.svg` are the authoritative approved brand identity and are never modified:

- **Logo.svg** — horizontal logo, `viewBox 0 0 190.12 82.65`, vector SVG, transparent background, colors `#450f22`, `#ee3968`, `#f8991d`.
- **Icon.svg** — rounded-square application icon, `viewBox 0 0 240 234`, vector SVG, transparent outside rounded corners, colors `#450f22`, `#ee3968`, `#f8991d`, `#8b4e21`.

Derived copies generated from those SVGs live in `assets/` (`ai2id.png`, `ai2id.ico` multi-size icon, `logo.png`) and are used for the desktop window icon, executable icon and documentation. The originals in `brand/` are preserved unchanged.

---

## Tests

Last verified on Windows 11 with Illustrator 30.8.2 and InDesign 22.0.1.10:

```powershell
# Fast unit + offscreen UI tests
$env:QT_QPA_PLATFORM='offscreen'
python -X utf8 -m pytest -q -m "not integration"

# Adobe integration tests that need only the generated fixture
python -X utf8 -m pytest -q -m integration

# Everything (real-world reference regression auto-skips if its local source is absent)
python -X utf8 -m pytest -q
```

- **Unit tests** cover coordinate conversion (including negative-offset artboards), colors, Arabic helpers, models/JSON, plan mapping, validation, publishing/no-overwrite, status derivation, reports, preflight failures and publishing helpers.
- **UI smoke tests** (offscreen Qt) cover the bilingual window, RTL layout direction, navigation, settings persistence, results rendering and recent list.
- **Integration tests** use the real installed Adobe applications:
  - `tests/fixtures/sample_mixed.ai` (generated by `tools/make_sample_fixture.py`): live Arabic/Latin text with mixed runs, embedded raster export, `Assets/` link publishing, moved-folder portability and read-only analysis.
  - Optional local real-world regression on a production Arabic `.ai` file (`workspace/inspect/AI_reference_source.ai`) is not shipped in this repository; when that file is present locally the suite verifies 8/8 live Arabic frames, 235/235 characters and run formatting, RTL, fixed baselines and no-overwrite behaviour. It was verified during development before release cleanup.

The Windows release was validated with the packaged executable: isolated `--smoke-test` in English and Arabic, and a real packaged `--convert` run on the sample fixture (`SUCCESS`, 0 errors/warnings).

---

## Build the Windows executable

```powershell
powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1
```

This runs PyInstaller with `ai-to-id.spec`, embeds the official application icon and version resource (`ProductName ai-to-id`, `FileVersion 1.0.0`), uses the internal executable filename `AI2ID Studio.exe` inside `dist\AI2ID Studio\`, removes caches/intermediates and runs the packaged `--smoke-test` with an isolated temporary config/workspace.

---

## Known limitations

`ai-to-id` reports what it cannot reproduce faithfully instead of hiding it. Full list: [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md). Key points for `v1.0.0`:

- **One artboard → one page per run.** Multi-artboard / multi-page `.ai` conversion is not implemented yet; the engine supports selecting a single artboard index programmatically, but the UI/CLI currently convert artboard 0.
- Clipping groups are imported unclipped with a `CLIPPING_MASK_APPROXIMATED` warning (no native clipping mask creation in the importer).
- Text on a path becomes a straight live text frame (`TEXT_ON_PATH`); rotated text uses axis-aligned bounds with rotation applied (`TEXT_ROTATION_APPROXIMATED`).
- Per-character formatting is read for the first 20,000 characters per frame; the remainder inherits the last formatting and is flagged `TEXT_RUN_LIMIT` (`PARTIAL`).
- Unsupported plugin/mesh/chart/brush-like objects are skipped and reported (`UNSUPPORTED_OBJECT` → `PARTIAL`).
- Artwork lying entirely outside the selected artboard is skipped and reported (`OUTSIDE_ARTBOARD` → `PARTIAL`).
- Embedded rasters are exported as PNG at the chosen scale (original encoding is not preserved); linked images are copied as-is; complex image crops/effects/ICC profiles are not verified.
- Gradient stop midpoints other than 50% cannot be scripted in InDesign; gradients on text fall back to the first stop (warnings).
- Missing fonts keep text live but InDesign substitutes a fallback font until the font is installed (warning → `SUCCESS WITH WARNINGS`).
- Validation compares the plan with InDesign's read-back (contents, runs, geometry, links, layers, fonts); it does not pixel-diff Illustrator versus InDesign renders, and path paint/gradient values on shapes are not individually read back.
- No cancel button for in-flight conversions; the window cannot be closed while a job is running.
- The executable is unsigned; Windows SmartScreen may warn on first launch.
- Reports are generated in English (source text and messages are preserved verbatim, including Arabic); the UI is bilingual.

---

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — modules, data flow, pipeline, report schema, design decisions.
- [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md) — detailed known behaviour and limitations.
- [`docs/TECHNICAL_ASSESSMENT.md`](docs/TECHNICAL_ASSESSMENT.md) — verified Adobe scripting facts.
- [`docs/DEV_LOG.md`](docs/DEV_LOG.md) — development history and verification notes.
- [`AI_HANDOVER.md`](AI_HANDOVER.md) — compact technical handover for future AI agents.

---

## ملخص عربي

**ai-to-id** (الاسم الرسمي للمشروع، ويُعرف تطبيق الويندوز داخلياً باسم `AI2ID Studio.exe`) هو تطبيق سطح مكتب لويندوز يحوّل ملفات Adobe Illustrator ‎.ai‎ إلى مستندات Adobe InDesign ‎.indd‎ أصلية قابلة للتحرير، مع الحفاظ على النصوص العربية والمختلطة كنص حي بالكامل — دون تحويلها إلى مسارات أو دمجها أو عكسها يدوياً.

- **المميزات:** نص حي قابل للتحرير، دعم RTL وWorld-Ready، ألوان CMYK/RGB/Spot/تدرجات دون تحويل صامت، مسارات ومنحنيات ومجموعات وطبقات، صور وأصول في مجلد `Assets/`، حالات دقيقة (`SUCCESS` / `SUCCESS WITH WARNINGS` / `PARTIAL` / `FAILED`)، تقارير JSON وMarkdown، عدم تعديل الملف المصدر، وعدم استبدال أي ‎.indd‎ موجود دون إذن صريح.
- **التحميل:** من صفحة الإصدارات: https://github.com/Yasse-in/ai-to-id/releases/tag/v1.0.0 — نزّل `ai-to-id-v1.0.0-windows-x64.zip` ثم فك الضغط وشغّل `AI2ID Studio.exe`.
- **التشغيل من المصدر:** `pip install -r requirements.txt` ثم `python main.py`، أو من سطر الأوامر: `python -X utf8 main.py --convert file.ai --output DIR`.
- **القيد الأساسي الحالي:** يحوّل لوحة رسم واحدة (Artboard) إلى صفحة InDesign واحدة في كل تشغيل؛ دعم عدة صفحات/لوحات غير مفعّل بعد.
- **القيود والتفاصيل:** راجع [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md) و[`README.md`](README.md) (English).
