# ai-to-id — Limitations and Known Behaviour

ai-to-id never hides a limitation: anything it cannot reproduce faithfully is either a documented warning or a reported omission, and the job status reflects it (`SUCCESS WITH WARNINGS`, `PARTIAL`, or `FAILED`). This page lists what is known and why.

## Tested environment

- Verified with **Adobe Illustrator 30.8.2 (2026)** and **Adobe InDesign 22.0.1.10 (2027)** on Windows 11 with Python 3.12.10 and PySide6 6.8.3.
- Only the default COM ProgIDs `Illustrator.Application` and `InDesign.Application` are used. The executable paths in Settings are informational; installs that register different ProgIDs are not auto-detected.
- Other InDesign versions (for example 21.6, also installed on the test machine) expose the same properties used here, but the end-to-end suite was run on 22.0.1.10.
- The real-world regression file (`AI_reference_source.ai`) uses the fonts installed on the test machine (`F37ZagmaArabicTrial-*`, `AdobeArabic-Regular`, `FFShamelFamily-*`). On another machine without those fonts the conversion still succeeds as live text, but font runs are substituted by InDesign and reported (`MISSING_FONT`, `TEXT_FONT_SUBSTITUTED`) → `SUCCESS WITH WARNINGS`. The regression test asserts zero missing fonts and therefore expects those fonts to be installed.

## Text

- **Live text always** — text is never outlined, rasterised, flattened or reordered. This also means that if InDesign on the target machine lacks a font, InDesign falls back to a default font for that run; ai-to-id reports it and keeps the text editable. Install the source fonts for exact typography.
- **Run limit** — Illustrator extraction reads per-character formatting for the first **20,000 characters per frame**. Remaining characters inherit the last formatting and the frame is flagged `TEXT_RUN_LIMIT` (status `PARTIAL`). No text is dropped.
- **Point-text frame boxes** — InDesign point-text frames are created with extra width/bottom slack so text never oversets. Baseline and right/centre/left anchor positions match Illustrator (0.000 pt baseline drift on the reference), but the frame's geometric box is intentionally larger than Illustrator's tight text bounds.
- **Area text** — placed by bounds with the same paragraph/run properties; InDesign's line breaking may differ from Illustrator's because composers and font metrics differ. Text content and formatting are still verified.
- **Text on a path** — transferred as a live straight text frame at the source bounds with `TEXT_ON_PATH` warning. The curved baseline is not reproduced.
- **Rotated text** — the frame rotation is applied; placement is computed from the axis-aligned source bounds and reported as `TEXT_ROTATION_APPROXIMATED` (warning). Skew, envelope distortion, warp effects, 3D, type-on-path effects and text-wrap shapes are not reproduced.
- **Paragraph/character attributes not mapped** — justification, paragraph direction, composer selection, first-line/left/right indents, space before/after, hyphenation flag and auto-leading are mapped. Illustrator concepts such as kashida width, leading type, kinsoku/ Mojikumi options, every-line composer, hyphenation zone/word settings, overprint flags, language tags, discretionary ligatures and baseline-direction controls are extracted but not applied. Some are exposed as warnings only when they affect the frame (for example direction guessing).
- **Tabs, special whitespace, control characters** — text is copied verbatim as UTF-16 code units; unusual control characters or embedded anchored objects are not represented specially and may render differently. No normalisation of diacritics, tatweel, bidi marks or spaces is ever performed.
- **Mixed scripts / bidi** — InDesign's World-Ready composer shapes the text. For RTL frames, numeric-only runs (digits plus numeric separators, and separator runs between numeric runs) are given a left-to-right character-direction override so sequences like split date runs (`03-09-2026`) match Illustrator's visual order. This is the only direction intervention and it never edits the story text, paragraph direction or digit set. Very complex nested bidi cases (mixed Arabic/Hebrew/Latin with neutral punctuation across many runs) follow InDesign's composer, which may differ from Illustrator in edge cases.
- **Clipping groups** — InDesign scripting does not expose creation of a native clipping mask in the importer. A clipped Illustrator group is imported unclipped/unmasked, with its contents and group opacity, and reported as `CLIPPING_MASK_APPROXIMATED` (warning). Artwork outside the intended clip may show; the job is not `SUCCESS` without warnings.

## Vector artwork

- **Paths / compound paths** — Bezier anchor and both handles are converted (`[left, anchor, right]`), including rounded corners. Compound sub-paths are rebuilt.
- **Even-odd fill** — InDesign scripting does not expose a fill-rule switch. Compound paths with `evenodd = true` are imported using InDesign's default winding rule and flagged `COMPOUND_EVENODD` (warning). Holes made by opposite winding (the common case) work.
- **Appearance beyond basic paint** — fills, strokes, stroke weight, caps, joins, miter limit, dashes, opacity and common blend modes are mapped. Illustrator brushes, art brushes, pattern brushes, symbols, meshes, blends, envelopes, live paint, live trace, charts, graph items, 3D/plugin objects and other non-editable objects are reported as `UNSUPPORTED_OBJECT` and skipped → status `PARTIAL`. No text is ever flattened to work around an unsupported object.
- **Layer behaviour** — layer order, name, visibility, lock and printable state are reproduced. Layer-level opacity/blend mode values are recorded in the plan/report but are not applied to InDesign layers by the importer.
- **Off-artboard artwork** — Illustrator files often park artwork far outside the artboard. InDesign rejects page items placed beyond its pasteboard limit, so only artwork intersecting the selected artboard is imported. Each skipped top-level item is reported as `OUTSIDE_ARTBOARD` (warning) and the status is `PARTIAL`. A file whose entire artwork is outside the selected artboard produces an empty (but valid) partial document with warnings (for example `villa_source.ai` in the inspection set).
- **Multiple artboards** — one artboard (default index 0, `options.artboard_index` in the engine) becomes one InDesign page. Other artboards are not converted and the UI does not yet offer an artboard picker.
- **Gradients** — gradient type, angle, origin, length and stops are mapped. Gradient stop midpoints cannot be set through InDesign scripting; if a source midpoint differs from 50 %, it is skipped with `GRADIENT_MIDPOINT_SKIPPED` (warning). Gradient fill on text characters falls back to the gradient's first stop with `TEXT_GRADIENT_FILL` (warning) because scripting cannot apply gradients to characters. Gradient rendering on paths is verified structurally, not with pixel-diff tests.

## Colors

- Swatches/colors are created with the source space: CMYK values stay CMYK, RGB stays RGB. Gray is mapped explicitly to K-only CMYK in CMYK documents or R=G=B in RGB documents and recorded as `mappedFrom`. No silent CMYK→RGB (or reverse) conversion is performed.
- Spot colors keep name, tint and an alternate base color (CMYK or RGB). Spot color rendering depends on the installed color books/profiles in InDesign.
- ICC color management, PDF transparency groups, overprint preview and soft-proof appearance are not part of the verification; values are compared numerically, not against ICC-managed renders.
- Pattern colors and unknown color types are dropped with a `COLOR_FALLBACK` warning.

## Images

- **Embedded rasters** are exported by duplicating the raster into a scratch Illustrator document sized to its bounds and exporting PNG24 at the configured scale (default 200 %). The original image format/encoding is not preserved (e.g. JPEG becomes PNG), so file size and encoding differ; visual content is preserved. Export failures are reported (`RASTER_EXPORT_FAILED`, `IMAGE_ASSET_UNAVAILABLE`) → `PARTIAL`.
- **Placed/linked images** are copied from their source file into `Assets/` when available. Missing links or embedded placed items use the visual PNG fallback; otherwise `LINK_COPY_FAILED` → `PARTIAL`.
- Images are placed in a rectangle matching their source bounds, fitted with `CONTENT_TO_FRAME`. Image opacity and common blend modes are applied to the rectangle. Complex image effects, non-rectangular crops, clipping masks over images, shearing/rotation of images and raster color-space/ICC fidelity are not verified. Because rectangles are axis-aligned, rotated images may not match exactly.
- Exported image filenames get a per-job prefix (`ai-to-id_<token>_raster_0001.png`) and are referenced as `Assets/...` in the plan/package.
- **Link portability** — InDesign stores a link created in the package as an absolute workspace path in its internal data, but resolves the same-named `Assets/` subfolder relative to the document when the original is unavailable. The pipeline verifies links inside the workspace package, and the integration test copies the published folder, hides the original package, and confirms InDesign re-resolves the link to the moved folder's own `Assets/`. If the original workspace package remains on disk and the published folder is moved, InDesign may continue to report the original path because it still exists; keep the package alongside or remove old workspace jobs if you relocate published folders.

## Validation and statuses

- Validation compares the **plan** with what InDesign actually stored (read-back). It does not pixel-compare Illustrator's and InDesign's renderings. Preview PNGs are provided for visual inspection.
- Item counts, links, text contents (exact code points), paragraphs, RTL story/paragraph direction, composer name, per-character font/size/fill/direction/digit set, geometry and baseline are checked. Path fill/stroke values and gradient appearance on shapes are not individually read back in `verify_id.jsx`, so subtle vector paint differences may exist beyond what the summary reports.
- A missing font substitution is a warning (`SUCCESS WITH WARNINGS`), not a hard failure, because the text stays live and the user may install the font.
- `PARTIAL` documents are still published when publishing succeeded, so the user can inspect them; the report and UI explain every omission.
- Verification failures (for example InDesign crashing while re-opening the result) are errors leading to `PARTIAL` if an `.indd` was still packaged and published, never `SUCCESS`.

## Publishing / filesystem

- Existing destination `.indd` files or asset files are **never silently overwritten**. Default `allow_overwrite = false` refuses the whole job at preflight (`OUTPUT_EXISTS` → `FAILED`) before launching Adobe applications.
- Reports (`<stem>_report.json/.md`) and preview (`<stem>_preview.png`) next to a published document are regenerated/overwritten when publishing succeeds.
- Asset collisions are checked only for files this job would copy; other files in a shared destination `Assets/` folder are left alone. Unique per-job asset prefixes prevent collisions between normal ai-to-id jobs.
- The workspace folder keeps all intermediate data (`extract.json`, plans, package, logs). Jobs are not deleted automatically; clean old `workspace\jobs` folders periodically if disk space matters.
- Job IDs are sanitised; path traversal characters are removed.

## GUI / UX

- Conversion and analysis run in background threads; there is no cancel button because interrupting a COM script mid-import could leave InDesign in an inconsistent state. Closing the window while busy is blocked.
- Only `.ai` input is accepted. `.ait`, `.pdf`, `.eps`, `.svg` and `.aep` are rejected as `INVALID_SOURCE_TYPE`.
- The Analysis screen uses Illustrator extraction only (no InDesign font inventory), so it reports the fonts used by the source, not whether InDesign has them installed; missing fonts are detected during conversion.
- The packaged executable is **windowed** (no console). `--convert` works in the packaged app and writes the same reports, but progress is silent; use `python main.py --convert ...` when console output is needed.
- UI strings are available in English and Arabic. The report JSON/Markdown content is generated in English (with source text, messages and issue codes preserved verbatim).
- Offscreen Qt testing on this build machine lacks system fonts and is used only for logic/smoke tests; screenshots for the documentation were captured with the real Windows Qt platform.

## Not included

- Multi-page / multi-artboard batch conversion within one `.indd`.
- Exporting the result to PDF/IDML/EPUB.
- A visual pixel-diff or OCR-based Arabic shaping test.
- Interactive editing of the import plan from the GUI.
