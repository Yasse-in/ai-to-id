# ai-to-id — Development Log

## 2026-12-22

### Phase 1 — Environment and architecture
- Verified installed applications via COM: Illustrator 30.8.2 (2026), InDesign 22.0.1.10 (2027; 21.6 also registered). Recorded API facts in `docs/TECHNICAL_ASSESSMENT.md`.
- Chose direct COM orchestration (`adapters/com.py`): Illustrator via `DoJavaScriptFile`, InDesign via `DoScript(..., 1246973031)`. BridgeTalk rejected as unnecessary.
- Established pure-Python core modules (`coordinates`, `colors`, `arabic`, `fonts`, `models`, `jsonio`) and app scaffolding (`paths`, `config`, `logging_setup`).
- Intermediate format: typed dataclasses with round-trip schema 1.0 JSON.

### Phase 2 — Illustrator extraction
- Wrote ES3 `extract_ai.jsx` with custom JSON serializer: artboards, layers, item tree, text runs (merged per-character attributes up to 20k chars/frame), paragraphs, paths, compounds, groups, rasters (scratch-document PNG export into `Assets/`), placed images, unsupported items.
- Verified extraction on real files:
  - `AI_reference_source.ai`: A4 artboard `(0, 0, 841.89, -595.28)`, 8 live Arabic frames, 235 characters, CMYK, gradients, compounds, dashed rounded card.
  - `asset1_source.ai`: negative-offset artboard `(-2115.77, -222.15, -1285.17, -598.88)` mapping confirmed.
  - `villa_source.ai`: artboard region is blank and all 7 artwork items lie thousands of points outside it; led to explicit `OUTSIDE_ARTBOARD` skipping/reporting instead of failing InDesign placement.
- Discovered Illustrator collection order is front-to-back (topmost first).

### Phase 3 — InDesign import / plan
- Wrote `conversion/plan.py` and ES3 `import_id.jsx`.
- Verified and fixed several InDesign behaviours live:
  - `entirePath` triples are `[leftDirection, anchor, rightDirection]`.
  - New items are placed on top → create layer/group children in reverse order, then reverse before `groups.add`.
  - `groups.add([single])` is invalid → single-child groups flatten with `GROUP_SINGLE_CHILD` warning.
  - Font lookup must use bulk arrays (per-font COM access takes tens of seconds); resolution order PostScript exact → family+style → full name, never silent identity mismatch.
  - Gradients: stops created 2 by default; first stop midpoint not scriptable → warning if not 50 %; assign `stopColor` then `location`.
  - Dashed strokes require `strokeType = strokeStyles.itemByName("Dashed")` before dash/gap.
  - `doc.textFrames` omits frames inside groups → use `allPageItems` and constructor checks in both importer summary and verifier.
  - Color read-back uses constructor (`Color`/`Swatch`/`Gradient`) + `model`/`space`/`colorValue` because InDesign has no useful `.typename` for colors.
- RTL date fix: World-Ready composer reordered split numeric runs `03-09-2026` in RTL paragraphs. Added `_apply_numeric_direction_overrides` (LTR character-direction override on numeric runs only; story/paragraph/digit set untouched). Verified date renders as in Illustrator.
- Baseline placement: fixed first baseline from `minimumFirstBaselineOffset = (aiTop - anchorY) * scale`; real reference drift 0.000 pt, zero overset.

### Phase 4 — Verification / validation
- Wrote `verify_id.jsx` (read-only reopen, allPageItems text frames, paragraphs, merged per-char runs, frame prefs, layers, links, document fonts, optional PNG preview) and `core/validation.py`.
- Fixed validation bugs found by tests: verify run expansion now passes `verify=True` (attributes vs run wrapper), multi-paragraph InDesign `Paragraph.contents` trailing `\r` accepted, one placed image produces a `Rectangle` + child `Image` page item, missing run formatting no longer counts as matched (coverage error).
- Real reference validation: 8/8 frames, 235/235 characters and runs matched, 0 errors/warnings.
- Sample fixture `tests/fixtures/sample_mixed.ai` generated via real Illustrator script (`tools/make_sample_fixture.py`): 640×420 CMYK, 5 live text frames (149 chars after final branding refresh, mixed runs, 2 paragraphs), embedded raster, gradient, spot colour, compound ring, dashed rounded card. Validation initially flagged `Image` item type and multi-paragraph CR; both fixed.

### Phase 5 — Pipeline, UI
- `conversion/pipeline.py`: job workspace, preflight, extraction, plan, import, verify, validate, source hash integrity, atomic publish (assets first, `.indd` last, collision pre-check, default no-overwrite), statuses, JSON + Markdown reports, progress callback.
- `conversion/analysis.py`: read-only analysis for the UI.
- UI built with PySide6: Home, Analysis, Conversion, Results, Settings; English/Arabic with mirrored RTL layout; official brand colours `#ee3968`, `#450f22`, `#f8991d` (from `brand/`); background QThread workers; settings + recent persisted under `%APPDATA%\ai-to-id`; drag & drop; preview display; open-file buttons.
- Real reference pipeline run: `SUCCESS` in ~38 s cold (Illustrator + InDesign sessions + preview), all reports written, published package clean.
- Sample pipeline run: `SUCCESS`, 1 image/link NORMAL, `Assets/ai-to-id_<token>_raster_0001.png` published; moved-folder test with workspace package hidden proved InDesign resolves the link from the moved document's own `Assets/`.
- Portability finding: InDesign retains absolute link paths internally while the original exists, but falls back to the document-relative `Assets/` folder when it does not. Documented in limitations and covered by integration test.
- Discovered and fixed a real RTL/LTR bug during tests: `normalize_ai_direction` matched `"RIGHT" in v and "LEFT" in v` first, so explicit LTR directions were classified as RTL. It now matches ordered enum tokens; LTR and RTL are both respected (sample fixture frames are LTR source, real reference frames are RTL source).
- UI screenshots captured with the real Windows Qt platform in `docs/screenshots/` (offscreen Qt in this environment lacks system fonts, used only for smoke tests).

### Phase 6 — Packaging
- Added brand icon (`assets/ai2id.ico`), PyInstaller spec `ai-to-id.spec` (one-folder, windowed, adapters/assets bundled, unused Qt modules excluded), `tools/build_exe.ps1`.
- Built `dist\AI2ID Studio\AI2ID Studio.exe` (91 MB one-folder, PyInstaller 6.22.3) and passed packaged `--smoke-test`.
- Also ran packaged `--convert` on `tests\fixtures\sample_mixed.ai`: exit code 0, `SUCCESS`, 0 errors/warnings, 5 frames / 149 chars, `.indd` + report JSON/MD + asset PNG produced.

### Test suite at hand-off (2026-12-22)
- `pytest -m "not integration"`: **82 passed** (unit core, plan, validation, pipeline helpers/preflight, offscreen UI smoke).
- `pytest -m integration`: real reference regression + sample fixture + portability + analysis (**8 passed** when run together; each test module also passes standalone).
- Sample and reference integration runs use the real installed Adobe applications and take roughly 30–40 seconds total.

## 2026-12-23 — v1.0.0 official identity, cleanup and release

- Official project identity set to **`ai-to-id`** — description "Adobe Illustrator to Adobe InDesign Conversion Studio", version **1.0.0**.
- Audited `brand/`: official `Logo.svg` (viewBox 190.12×82.65, transparent vector, `#450f22`/`#ee3968`/`#f8991d`) and `Icon.svg` (viewBox 240×234, rounded square) are now the brand source of truth. Originals are preserved unchanged.
- Derived runtime copies: `assets/ai2id.png`, multi-size `assets/ai2id.ico` and `assets/logo.png` rendered from the official SVGs; UI theme/icons and executable now use the official palette and icon. UI/report/package metadata renamed to `ai-to-id`.
- Windows EXE rebuilt with official icon and version resource (`ProductName ai-to-id`, `FileVersion 1.0.0`, description) via `ai-to-id.spec`; internal executable name remains `AI2ID Studio.exe` at `dist\AI2ID Studio\`.
- Added `version_info.txt`, `.gitignore`, release packaging ZIP `ai-to-id-v1.0.0-windows-x64.zip`; source repository `Yasse-in/ai-to-id` (private) and GitHub Release `v1.0.0` published.
- Project cleanup: removed `workspace/` (personal/sample `.ai`/`.indd`/probe JSONs), old screenshots, caches and build intermediates; backup kept outside the repository. `tests/fixtures/sample_mixed.ai` is the only shipped sample and is required by integration tests; reference regression auto-skips when its local source is absent.
- Branded sample fixture regenerated (`ai-to-id` texts, official colours, 149 chars) and all automated tests, packaged `--smoke-test` (EN/AR) and packaged `--convert` re-validated.
- **Personal-path cleanup + fresh history (follow-up same day):** removed the hard-coded per-machine Python path from `tools/build_exe.ps1` (now `AI_TO_ID_PYTHON` override → Windows `py -3.12` → `python` on PATH); replaced machine/checkout paths in docs and the handover with repo-relative/generic wording; sanitized `tests/fixtures/sample_mixed.ai` metadata (built in a neutral staging folder and scrubbed the registered Illustrator author name/link path); regenerated screenshots through a neutral demo path. Binary scan of the working tree found no personal paths (only generic third-party user-directory placeholder strings inside Qt/Python DLLs). Runtime code, `dist\`, the release ZIP and its checksum were intentionally left unchanged. Git history was reinitialized as a clean single-commit `v1.0.0` repository; because the available GitHub token lacks `delete_repo`, the existing private repository's release was deleted and `main`/tag/release were rebuilt in place with the clean single-commit history and the same release assets. Old history remains only in the external backup.

### Known follow-ups (not blocking delivery)
- Pixel-diff regression between Illustrator and InDesign renders.
- Vector paint read-back (path fill/stroke/gradient values) in verification.
- Multi-artboard picker/batch conversion and PDF/IDML export.
- Cancel support for long conversions (would require graceful COM interruption design).
