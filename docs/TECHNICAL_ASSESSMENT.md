# ai-to-id — Technical Assessment (Phase 1)

Date: 2026-12-22
Machine: Windows 11 Pro 64-bit

All facts below were verified by running live probes against the installed
applications, not taken from documentation.

---

## 1. Installed Adobe Illustrator

| Item | Value |
| --- | --- |
| Product | Adobe Illustrator 2026 |
| Version (script `app.version`) | **30.8.2** |
| Executable | `C:\Program Files\Adobe\Adobe Illustrator 2026\Support Files\Contents\Windows\Illustrator.exe` |
| Scripting | ExtendScript (ES3), `Application.DoJavaScriptFile()` |
| Running instance | Yes (verified via COM) |

## 2. Installed Adobe InDesign

| Item | Value |
| --- | --- |
| Product | Adobe InDesign 2027 |
| Version (script `app.version`) | **22.0.1.10** |
| Executable | `C:\Program Files\Adobe\Adobe InDesign 2027\InDesign.exe` |
| Alternative installs | `Adobe InDesign 20261` (21.6), `Adobe InDesign 2027ar` (22.0.1) |
| Scripting | ExtendScript, `Application.DoScript(script, 1246973031)` |
| Running instance | Yes (verified via COM) |

The task brief mentioned InDesign 21.6. **21.6 is installed**, but 22.0.1 is the
default registered COM server on this machine. The application detects the
version at runtime and records it in every conversion report. No API used here
differs between 21.6 and 22.0.1 (all properties were probed on 22.0.1; the
subset used also exists in 21.x).

## 3. ExtendScript execution methods (verified)

### Illustrator
- `win32com.client.Dispatch("Illustrator.Application").DoJavaScriptFile(path)`
  — verified working, returns the script's return value.
- A wrapper `.jsx` file is generated per run that defines `AI2ID_*` globals and
  `$.evalFile()`s the real adapter. This keeps the adapter free of Python-built
  string concatenation.
- `app.open(File(path))`, `doc.close(SaveOptions.DONOTSAVECHANGES)` verified.

### InDesign
- `win32com.client.Dispatch("InDesign.Application").DoScript(script, 1246973031)`
  — verified working (`idScriptLanguage.idJavascript`).
- `doc.save(File(path))`, `doc.close(SaveOptions.NO)` verified; a 600×400 pt
  test document saved to a 925,696-byte `.indd`.

### BridgeTalk
Not required and **not used**. Direct COM automation is validated on this
machine for both applications and avoids BridgeTalk's known reliability
problems. BridgeTalk remains a documented fallback only.

## 4. Can both applications be automated?

Yes. Verified end-to-end:
- Illustrator opened a copy of a real production `.ai` file, walked the layer
  tree, read 8 live Arabic text frames, per-character formatting, gradients,
  compound paths, and closed the file without saving.
- InDesign created a new document, live Arabic text with per-character runs,
  RTL paragraph direction, CMYK/RGB/spot colors, bezier paths, and saved a
  native `.indd`.

## 5. Python environment

| Item | Value |
| --- | --- |
| Python | 3.12.x on PATH (`python` / `py -3.12`) or via `AI_TO_ID_PYTHON`; verified with 3.12.10 |
| pywin32 | 312 (installed) |
| Pillow | 13.0.0 (installed) |
| PySide6 | installed for this project (`PySide6-Essentials`) |
| pytest | installed for this project |

A second interpreter (3.11.9) exists but is not used.

## 6. Recommended orchestration

```
PySide6 UI
   └── ConversionEngine (Python)
         ├── IllustratorAdapter  --COM--> Illustrator.Application
         │       extract_ai.jsx  (ES3, reads DOM, writes JSON + assets)
         ├── conversion (pure Python, unit-tested)
         └── InDesignAdapter     --COM--> InDesign.Application
                 import_id.jsx  (ES3, reads JSON, writes .indd)
                 verify_id.jsx  (ES3, re-reads .indd, writes verification JSON)
```

- JSX adapters are standalone files, never assembled from Python strings.
- All interchange is UTF-8 JSON on disk; no text is passed through COM.
- Every run is isolated in a workspace folder:
  `workspace/<job-id>/source/`, `extract.json`, `Assets/`, `output/`, `logs/`.

## 7. Verified API facts that shaped the design

Illustrator:
- Script geometry is always in **points** (artboard 841.89 × 595.28 = A4).
- Artboard rect is `[left, top, right, bottom]` with **top > bottom** (Y grows
  upward); the artboard origin is **not** necessarily (0,0). A real file had
  artboard rect `[-2115.77, -222.15, -1285.17, -598.88]`.
- `textRange.characterAttributes.kerning` **throws** when no manual kerning is
  set — must be guarded.
- `paragraphAttributes.paragraphDirection` **exists** (World-Ready text) and is
  the correct RTL source. `characterAttributes` also exposes
  `baselineDirection`, `dirOverride`, `alignment`, `digitSet`.
- Point text exposes `textFrame.anchor` (the baseline origin); area text does
  not ("property not available for this type of text frame").
- Text kind is `TextType.POINTTEXT / AREATEXT / PATHTEXT`.
- Gradients expose `gradientStops[].rampPoint`, `.color`, `.midPoint`.
- `pageItems` collection order is front-to-back (index 0 is the topmost object); `zOrderPosition`
  is document-wide and unreliable inside groups — collection order is used, and the
  InDesign importer iterates it in reverse because InDesign places each newly created item
  on top. (Corrected during implementation; an earlier note had this backwards.)

InDesign:
- Script geometry is interpreted in the document's current measurement units;
  the adapter sets `viewPreferences` to **POINTS** first for determinism.
- Page bounds are `[y1, x1, y2, x2]` (Y grows downward).
- Paragraph direction is **`paragraphDirection`** with
  `ParagraphDirectionOptions.RIGHT_TO_LEFT_DIRECTION`; there is **no**
  `direction` property (it throws).
- Story direction is `parentStory.storyPreferences.storyDirection`
  (`StoryDirectionOptions.RIGHT_TO_LEFT_DIRECTION`).
- Default composer is already `Adobe World-Ready Paragraph Composer`.
- Fonts are addressed as `"Family\tStyle"` (e.g. `Arial\tRegular`); the
  PostScript-style name (`FFShamelFamily-SansOneBold`) is also accepted by
  `fonts.itemByName`.
- Colors: `doc.colors.add({model: ColorModel.PROCESS, space: ColorSpace.CMYK,
  colorValue: [...]})`; RGB and SPOT verified.
- Paths: `polygon.paths[0].entirePath` accepts `[[anchor, left, right], ...]`;
  `graphicLines` accepts open paths; `pathType` is `OPEN_PATH`/`CLOSED_PATH`.
- `doc.textFrames`, `doc.polygons`, `doc.graphicLines`, `doc.allPageItems`
  counts are available for validation.
- Save verified. `File.length` gives the saved size for non-zero checks.

## 8. Technical blockers / risks

| Risk | Mitigation |
| --- | --- |
| Missing fonts (`F37ZagmaArabicTrial-*`, `FFShamelFamily-*` in the samples) | Text is always imported live; the exact font name is recorded, a warning is raised, and the user is told which font to install. No silent substitution, no outlining. |
| Embedded raster export from AI | RasterItem is duplicated into a scratch AI document sized to the item and exported as PNG at 2×; falls back to a documented "not exported" warning. |
| Point-text vertical position | `anchor` gives the true baseline; InDesign `firstBaselineOffset = FIXED_HEIGHT` pins the baseline exactly. |
| Rotated text | Rotation is read from the AI matrix and applied with `rotationAngle`; residual offset is reported as a warning. |
| Compound paths | Rebuilt from sub-paths; verified against sample files. |
| Arabic shaping | Never re-ordered or normalized in Python. RTL comes from the source `paragraphDirection`; the World-Ready composer does the shaping. |
| InDesign 21.6 vs 22.0.1 | Version detected and recorded; only properties present in both are used. |

## 9. Proposed project directory

```
ai-to-id/
  main.py                  entry point
  app\                     config, logging, paths
  core\                    models, coordinates, colors, fonts, validation, reports
  adapters\illustrator\    extract_ai.jsx + Python adapter
  adapters\indesign\       import_id.jsx, verify_id.jsx + Python adapter
  conversion\              conversion engine / pipeline
  ui\                      PySide6 desktop application
  schemas\                 versioned JSON schema
  tests\                   unit + integration tests
  workspace\               per-job isolated workspaces
  logs\                    application logs
  docs\                    assessment, schema, limitations, dev log
  assets\                  icons / branding
```

## 10. Implementation status (added after phases 2–6)

The proof of concept grew into the full application described in `README.md`.
Highlights that supersede the provisional layout above:

- Actual directories: `core/`, `adapters/{illustrator,indesign}/`, `conversion/`, `ui/`, `tests/`, `tools/`, `assets/`, `docs/`, `schemas/`.
- Jobs live in `workspace/jobs/<jobId>/` with `package/<stem>.indd` + `package/Assets/`, and are published to the user's destination folder with reports and preview.
- Verification and validation are implemented (`verify_id.jsx`, `core/validation.py`); real reference `AI_reference_source.ai` converts with `SUCCESS`, 8/8 frames and 235/235 characters formatted exactly.
- Windows one-folder build is in `dist\AI2ID Studio\`; tests are in `tests/` (unit, offscreen UI, real Adobe integration).
- See `docs/ARCHITECTURE.md`, `docs/LIMITATIONS.md`, `docs/DEV_LOG.md` and `README.md` for the final state.
