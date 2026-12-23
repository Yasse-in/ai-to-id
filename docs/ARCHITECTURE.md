# ai-to-id — Architecture

## High-level flow

```
Qt UI (ui/)                 CLI (main.py)                Tests (tests/)
      │                           │                             │
      └──────────────┬────────────┴──────────────┬──────────────┘
                     ▼                           ▼
          ConversionEngine (conversion/pipeline.py)
                     │
   ┌─────────────────┼──────────────────────┬───────────────────────┐
   ▼                 ▼                      ▼                       ▼
preflight      Illustrator COM        pure Python plan       InDesign COM
 source check   extract_ai.jsx         conversion/plan.py     import_id.jsx
 SHA-256        (ES3, read-only)       core/coordinates.py    verify_id.jsx (read-only)
 output check         │                core/colors.py                │
                      ▼                core/arabic.py                ▼
               extract.json            core/models.py          verify_result.json
               package/Assets/…        ↓                             │
                                   import_plan.json                 │
                                         │                          │
                                         └──────► core/validation.py ◄┘
                                                       │
                                                       ▼
                                       validation_result.json
                                                       │
                                                       ▼
                                    publish package → report.json + report.md
```

All Python↔Adobe exchange goes through UTF-8 JSON files on disk. The JSX adapters never receive text through COM and never use `JSON` (ExtendScript lacks it); each implements a small serializer. The generated COM runner files (`_run_*.jsx`) contain only an ASCII-escaped config object and the adapter path.

## Modules

### `core/` (pure Python, no COM, unit-tested)

| Module | Responsibility |
| --- | --- |
| `coordinates.py` | `CoordinateSystemInfo`, `CoordinateTransform`, path point conversion, matrix rotation/scale helpers. Artboard origin offset, Y-up→Y-down, optional page scaling, inverse transforms. |
| `colors.py` | `Color`/`GradientStop` models and `to_indesign_spec`. CMYK stays CMYK, RGB stays RGB, gray is mapped explicitly (K-only in CMYK docs, R=G=B in RGB docs with `mappedFrom`), spot keeps name/tint/base, gradients keep stops/ramp/mid/origin/length/angle (angle negated for Y-down page space), pattern/unknown produce warnings and `none`. |
| `arabic.py` | Inspection-only helpers: Arabic ranges, letter vs digit detection, direction guessing, ordered enum normalisation, first-difference, UTF-32 fingerprint. No function mutates or normalises text. |
| `fonts.py` | PostScript/family/style identity helper. |
| `models.py` | Typed dataclasses mirroring the extraction schema 1.0: `Issue`, `PathPoint`, `SubPath`, `PathItem`, `CompoundPathItem`, `TextRun`, `TextParagraph`, `TextItem`, `ImageItem`, `GroupItem`, `UnsupportedItem`, `SourceInfo`, `Artboard`, `Layer`, `AiDocument`. `from_dict`/`to_dict` are round-trip safe. |
| `jsonio.py` | Strict UTF-8 JSON reader (BOM tolerated, invalid/empty rejected) and atomic writers. |
| `validation.py` | Compares `import_plan.json` against `import_result.json` and `verify_result.json`: page size, layers, item counts, links (count, status, existence, inside package), text content/story/length, overset, story/paragraph direction, justification/composer, frame bounds/baseline drift, paragraph text/indents/hyphenation, per-character formatting runs (font, size, leading, fill, stroke, underline, strike, shifts, scales, rotation, tracking, capitalization, digits, character direction, ligatures/noBreak, run coverage). |

### `adapters/`

| File | Responsibility |
| --- | --- |
| `com.py` | `ComApp("illustrator"|"indesign")` context manager, COM error normalisation, generated runner writer. `AdapterError`/`ScriptFailedError` carry stable codes. |
| `ai_adapter.py` | Runs `extract_ai.jsx` through Illustrator COM; validates output exists and parses `AiDocument`. |
| `id_adapter.py` | Runs `import_id.jsx` (`import_plan`, `import_with_app`) and `verify_id.jsx` (`verify_indd`, `verify_with_app`); `list_fonts`. `OutputExistsError` guards the adapter boundary too. |
| `illustrator/extract_ai.jsx` | ES3 extractor. Opens source read-only, reads layers in top→bottom order and items in front-to-back order (the order Illustrator returns them). Text: per-paragraph attributes and per-character attributes merged into runs; caps at 20,000 chars with `TEXT_RUN_LIMIT`. Paths: anchor/left/right handles, fill/stroke, dash, caps/joins, miter, opacity. Compound paths: sub-paths. Groups: recursive children + `clipped`. Raster items: duplicate into scratch doc sized to item bounds, export PNG24 at `imageScale` into `Assets/<prefix>_raster_000N.png`, close scratch without saving. Placed items: copy source file or fall back to visual PNG export. Unsupported items recorded with `UNSUPPORTED_OBJECT`. Writes extraction JSON and summary. |
| `indesign/verify_id.jsx` | Opens `.indd` read-only, walks `allPageItems` (includes text nested in groups), reads frame prefs, per-paragraph data, per-character attributes merged into runs, layers, links, document fonts and item counts; optional PNG preview export at 96 dpi. Closes without saving. |
| `indesign/import_id.jsx` | Executes the plan verbatim: creates a single non-facing page with point coordinates, maps layers, creates items in reverse source order so InDesign (which places new items on top) ends up matching Illustrator stacking, reverses group children then groups them, sets paragraph/run properties, fixed first baseline for point text, creates swatches/gradients/colors, paths via `entirePath` `[left, anchor, right]`, dashed stroke style, rectangles + `place()` for images. Records fonts resolved/missing, warnings and errors. |

### `conversion/`

- `plan.py::PlanBuilder` — transforms `AiDocument` into the executable InDesign plan. Handles page geometry/bounds, point-text frame slack and fixed baseline offset, paragraph and run mapping, enum translation, color specs, image paths (`asset` relative `Assets/...`, `assetPath` absolute inside package), layer order, stats and issues. Applies `_apply_numeric_direction_overrides` for numeric runs in RTL frames. Artwork entirely outside the selected artboard is skipped with `OUTSIDE_ARTBOARD`.
- `pipeline.py` — one job per call. See below.
- `analysis.py` — extraction-only read-only summary for the Analysis screen (counts, fonts, text frames, findings, output collision check); artifacts under `<workspace>/analysis/`.

### `ui/`

- `main_window.py` — controller, navigation, language switching, drag & drop, worker lifecycle, recent list, settings persistence.
- `pages.py` — Home, Analysis, Conversion, Results, Settings pages.
- `worker.py` — `QThread` workers (`ConversionWorker`, `AnalysisWorker`) so COM never blocks the UI event loop. Each worker creates its own COM sessions on its own thread.
- `i18n.py` — English/Arabic strings, status/phase labels, layout direction.
- `theme.py`, `widgets.py` — brand palette/QSS, cards, status badge, stat tiles, issue table, scroll page helper.

## Conversion job (`conversion/pipeline.py`)

Options (`ConversionOptions`): source path, optional output directory, workspace root, job id, artboard index, export images, image scale, allow overwrite, export preview, optional COM ProgIDs. If `output_dir` is omitted the packaged `.indd` remains in the workspace and is returned as output; the UI always supplies a destination.

1. **Job creation** — `<workspace>/jobs/<sanitisedStem>_<timestamp>_<4hex>/`, with `package/Assets/` and `logs/`. A random `asset_prefix` (`ai-to-id_<6hex>`) is used for exported asset filenames so different jobs can safely share one destination `Assets/` folder.
2. **Preflight** — source exists and is `.ai`, SHA-256 recorded, destination directory sanity and existing `<stem>.indd` collision check (unless `allow_overwrite`). Preflight errors short-circuit COM and produce a `FAILED` report.
3. **Extract** — one Illustrator COM session; `extract_with_app` opens the source read-only. Raw warnings/errors become pipeline issues in phase `extract`.
4. **Plan** — `PlanBuilder` + write `import_plan.json`; plan warnings/errors become issues in phase `plan` (even when errors exist the partial plan is still attempted so a `PARTIAL` document can be produced).
5. **Import** — one InDesign COM session; writes package `<stem>.indd` and `import_result.json`. Adapter-level output-exists guard is bypassed only inside the unique job package.
6. **Verify + validate** — a fresh InDesign session opens the package `.indd` read-only, writes `verify_result.json` and preview; `validate_conversion` writes `validation_result.json`. Verification failure is an error and prevents a clean status.
7. **Source integrity** — SHA-256 re-read and compared.
8. **Publish** — `publish_package` checks all destination collisions first, copies assets atomically, then the `.indd` atomically. Refusal raises `OUTPUT_EXISTS` and nothing is written.
9. **Status + reports** — status derivation, `report.json` + `report.md` written to the job workspace, then copied next to the published `.indd` as `<stem>_report.json` / `<stem>_report.md`. Preview is copied as `<stem>_preview.png` when present. When publishing fails, destination reports are not written and the job is `FAILED`.

### Status derivation

```
if publish requested and publish failed           -> FAILED
if no packaged .indd                              -> FAILED
if any error issue
   or any OMISSION_CODES issue                    -> PARTIAL
if any warning issue                              -> SUCCESS WITH WARNINGS
otherwise                                         -> SUCCESS
```

`OMISSION_CODES` include `UNSUPPORTED_OBJECT`, `OUTSIDE_ARTBOARD`, `IMAGE_ASSET_UNAVAILABLE`, `IMAGE_ASSET_MISSING`, `RASTER_EXPORT_FAILED`, `IMAGE_EXPORT_FAILED`, `LINK_COPY_FAILED`, `TEXT_NO_BOUNDS`, `TEXT_NO_RUNS`, `TEXT_RUN_LIMIT`, `EMPTY_PATH`, `EMPTY_COMPOUND_PATH`, `EMPTY_GROUP`, `TEXT_CREATE_FAILED`, `IMAGE_PLACE_FAILED`, `GROUP_CREATE_FAILED`, `ITEM_IMPORT_FAILED`, `ITEM_EXTRACTION_FAILED`.

### Report schema (v1.0)

Top-level keys of `report.json`:

- `schemaVersion`, `reportType` (`ai2id-conversion-report`), `generator`
- `jobId`, `status`, `statusExplanation`
- `startedAt`, `finishedAt`, `durationSeconds`
- `source`: `path`, `name`, `sizeBytes`, `sha256Before`, `sha256After`, `untouched`
- `options`: source/output/workspace paths, artboard index, export flags, image scale, allowOverwrite
- `environment`: `illustrator`, `indesign` versions
- `output`: `inddPath` (deliverable or workspace package when no destination; `null` on failure), `plannedInddPath`, `published`, `publishRequested`, `publishOk`, `packageDir`, `packageInddPath`, `assetsDir`, `assets[{relativePath,path,bytes}]`, preview paths, report JSON/Markdown paths (published if published, else workspace)
- `phases[{name,status,durationSeconds,message}]`
- `summary`: text frame/character planned/verified/matched, `allTextExact`, `allFormattingExact`, style mismatch count, paragraph mismatches, overflows, max baseline/frame drift (pt), image/link counts and statuses, InDesign item counts, verificationPerformed, plan stats, extract summary, missing/resolved fonts, import counts, raw links, document fonts
- `issues[{severity,code,message,itemId,phase}]`, `issueCounts{errors,warnings,info}`
- `artifacts{jobDir,extractJson,planJson,importResultJson,verifyResultJson,validationJson,importLog}`

`report.md` renders the same information as tables/sections for people.

## Text placement details

- **Point text**: InDesign text frame created with `firstBaselineOffset = FIXED_HEIGHT` and `minimumFirstBaselineOffset = (aiTop - anchorY) * scaleY`. The horizontal anchor is the right frame edge for RTL/right-justified text, centre for centre alignment, otherwise left edge. Width slack (≥ 24 pt or 60 % + 12 pt) and bottom slack prevent overset without changing where the baseline/ink sits. `autoSizingType = OFF`. Verified baseline drift on the real reference: 0.000 pt; zero overset.
- **Area text**: frame bounds from artboard-space bounds; paragraph and run properties still applied; no forced baseline.
- **Path text**: imported as a straight live text frame at the source bounds with a `TEXT_ON_PATH` warning (curved baseline not reproduced).
- **Rotation**: matrix rotation is applied to the frame with a `TEXT_ROTATION_APPROXIMATED` warning because placement uses axis-aligned bounds.
- **Numeric direction override**: for RTL frames, runs consisting only of digits and numeric separators (plus separator-only runs between two numeric runs) get `characterDirection = LEFT_TO_RIGHT_DIRECTION`; paragraphs are annotated with `numericDirectionOverride`. Source text, paragraph direction and digit set are untouched. This fixes InDesign World-Ready rendering of split date runs (`03-09-2026`) to match Illustrator.

## Threading and COM

COM objects are apartment-bound; every `ComApp` session is created and closed inside the function that uses it. In the UI, conversion and analysis each run in a `QThread` that constructs its own sessions inside `run()`. The pipeline never touches COM on the Qt main thread. Adobe applications are not quit by the pipeline.

## Official brand assets

`brand/Logo.svg` (horizontal logo, viewBox `0 0 190.12 82.65`) and `brand/Icon.svg` (rounded-square application icon, viewBox `0 0 240 234`) are the approved source of truth for the `ai-to-id` visual identity (colours `#450f22`, `#ee3968`, `#f8991d`, plus `#8b4e21` in the icon). They are preserved unchanged. Derived runtime copies rendered from them live in `assets/`: `ai2id.ico` (multi-size application/EXE icon), `ai2id.png` (512 px transparent icon for the Qt window/sidebar) and `logo.png` (760 px documentation/release logo). `ui/theme.py` loads the official icon via `app_icon()` and uses the official palette; `ai-to-id.spec` embeds `assets/ai2id.ico` and `version_info.txt` into the Windows executable.

## Frozen / packaged mode

`app/paths.py` is PyInstaller-aware: `resource_root()` points at the bundle (`sys._MEIPASS` / `_internal` for one-folder) where `adapters/` and `assets/` are shipped as data; user-writable workspace defaults to `workspace/` next to the executable with a fallback to `%APPDATA%\ai-to-id\workspace` if that location is read-only. `ai-to-id.spec` excludes test/tooling and unused Qt modules. `tools/build_exe.ps1` builds and runs the packaged `--smoke-test`; packaged `--convert` was also exercised against the sample fixture.
