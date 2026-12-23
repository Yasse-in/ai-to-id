/*
 * AI2ID Studio - InDesign import adapter (ExtendScript / ES3)
 *
 * Executes an import plan produced by conversion/plan.py against the running
 * InDesign application and saves a native .INDD document.
 *
 * Inputs (globals defined by the generated bootstrap):
 *   AI2ID_CFG = {
 *     planPath     : absolute path of the import plan JSON
 *     outputPath   : absolute path of the .indd file to create
 *     resultPath   : absolute path of the import result JSON
 *     allowOverwrite: boolean (default false)
 *   }
 *
 * The script never overwrites an existing output unless allowOverwrite is true.
 */
(function () {
    var CFG = AI2ID_CFG || {};
    var PLAN_PATH = String(CFG.planPath || '');
    var OUTPUT_PATH = String(CFG.outputPath || '');
    var RESULT_PATH = String(CFG.resultPath || '');
    var ALLOW_OVERWRITE = CFG.allowOverwrite === true;
    var LOG_PATH = String(CFG.logPath || '');
    var progressLines = [];
    var progressStart = (new Date()).getTime();
    function progress(msg) {
        progressLines.push(((new Date()).getTime() - progressStart) + 'ms ' + msg);
        if (!LOG_PATH) { return; }
        try {
            var lf = new File(LOG_PATH);
            lf.encoding = 'UTF-8';
            lf.open('w');
            lf.write(progressLines.join('\n'));
            lf.close();
        } catch (le) { /* progress is best-effort only */ }
    }

    var result = {
        ok: false,
        outputPath: OUTPUT_PATH,
        fileExists: false,
        fileSize: 0,
        counts: {},
        textFrames: [],
        fontsResolved: [],
        missingFonts: [],
        warnings: [],
        errors: [],
        inDesignVersion: '',
        document: null
    };

    function warn(code, message, itemId) {
        result.warnings.push({ code: String(code), message: String(message), itemId: itemId ? String(itemId) : null });
    }
    function fail(code, message, itemId) {
        result.errors.push({ code: String(code), message: String(message), itemId: itemId ? String(itemId) : null });
    }
    function safe(fn, fallback) {
        try { var v = fn(); return v === undefined ? fallback : v; } catch (e) { return fallback; }
    }
    function trim(s) { return String(s).replace(/^\s+|\s+$/g, ''); }
    function norm(s) { return trim(String(s || '')).toLowerCase(); }
    function normKey(s) { return norm(s).replace(/[\s\-_\t]+/g, ''); }

    /* ---------- JSON output ---------- */
    function q(s) {
        var o = '"', j, c, n;
        s = String(s);
        for (j = 0; j < s.length; j++) {
            c = s.charAt(j); n = s.charCodeAt(j);
            if (c === '"') { o += '\\"'; }
            else if (c === '\\') { o += '\\\\'; }
            else if (c === '\n') { o += '\\n'; }
            else if (c === '\r') { o += '\\r'; }
            else if (c === '\t') { o += '\\t'; }
            else if (n < 32) { o += '\\u' + ('0000' + n.toString(16)).slice(-4); }
            else { o += c; }
        }
        return o + '"';
    }
    function J(o) {
        if (o === null || o === undefined) { return 'null'; }
        var t = typeof o, j, k, a = [];
        if (t === 'string') { return q(o); }
        if (t === 'number') { return isFinite(o) ? String(o) : 'null'; }
        if (t === 'boolean') { return o ? 'true' : 'false'; }
        if (o instanceof Array) {
            for (j = 0; j < o.length; j++) { a.push(J(o[j])); }
            return '[' + a.join(',') + ']';
        }
        for (k in o) { if (o.hasOwnProperty(k)) { a.push(q(k) + ':' + J(o[k])); } }
        return '{' + a.join(',') + '}';
    }

    function readText(path) {
        var f = new File(path);
        f.encoding = 'UTF-8';
        if (!f.exists) { throw new Error('File not found: ' + path); }
        if (!f.open('r')) { throw new Error('Cannot open file: ' + path); }
        var text = f.read();
        f.close();
        return text;
    }

    function writeResult() {
        try {
            var f = new File(RESULT_PATH);
            f.encoding = 'UTF-8';
            f.open('w');
            f.write(J(result));
            f.close();
        } catch (e) { /* cannot do more */ }
    }

    /* ---------- font resolution ---------- */
    /* InDesign exposes app.fonts as a list of Font objects. Per-item property
       access is slow (tens of seconds for ~700 fonts), but bulk everyItem()
       property reads are fast (~0.3s), so the index is built from bulk arrays.

       Resolution priority:
         1. exact PostScript name (case/separator insensitive)
         2. family + style (style whitespace trimmed; some fonts ship styles
            with trailing spaces, e.g. "Regular ")
         3. full display name
       A requested PostScript name is never silently replaced by a different
       one: if it is not installed, a family+style match is only accepted with
       an explicit FONT_IDENTITY_MISMATCH warning, otherwise the font is
       reported missing. */
    var fontRecords = [];
    var fontByPs = {}, fontByPsLoose = {}, fontByFamilyStyle = {}, fontByFull = {};
    var fontsIndexed = false;
    function normStyle(s) { return norm(String(s === null || s === undefined ? '' : s).replace(/\s+/g, ' ')); }
    function indexFonts() {
        if (fontsIndexed) { return; }
        fontsIndexed = true;
        var fl = app.fonts;
        var names = safe(function () { return fl.everyItem().name; }, []);
        var pss = safe(function () { return fl.everyItem().postscriptName; }, []);
        var fams = safe(function () { return fl.everyItem().fontFamily; }, []);
        var stys = safe(function () { return fl.everyItem().fontStyleName; }, []);
        if (!names || names.length === undefined) { return; }
        var flen = names.length, i;
        for (i = 0; i < flen; i++) {
            var full = safe(function () { return String(names[i] === null || names[i] === undefined ? '' : names[i]); }, '');
            var ps = safe(function () { return String(pss[i] === null || pss[i] === undefined ? '' : pss[i]); }, '');
            var fam = safe(function () { return String(fams[i] === null || fams[i] === undefined ? '' : fams[i]); }, '');
            var sty = safe(function () { return String(stys[i] === null || stys[i] === undefined ? '' : stys[i]); }, '');
            if (!full && !ps) { continue; }
            var rec = { index: i, full: full, ps: ps, family: fam, style: sty, obj: null };
            fontRecords.push(rec);
            if (ps) {
                if (!fontByPs[norm(ps)]) { fontByPs[norm(ps)] = rec; }
                if (!fontByPsLoose[normKey(ps)]) { fontByPsLoose[normKey(ps)] = rec; }
            }
            if (full && !fontByFull[norm(full)]) { fontByFull[norm(full)] = rec; }
            if (fam || sty) {
                var fk = norm(fam) + '|' + normStyle(sty);
                if (!fontByFamilyStyle[fk]) { fontByFamilyStyle[fk] = rec; }
            }
        }
    }
    function fontObject(rec) {
        if (!rec) { return null; }
        if (rec.obj) { return rec.obj; }
        var f = safe(function () { return app.fonts.itemByName(rec.full); }, null);
        if (!f || !safe(function () { return f.isValid; }, false)) {
            f = safe(function () { return app.fonts[rec.index]; }, null);
        }
        if (f && safe(function () { return f.isValid; }, false)) { rec.obj = f; return f; }
        return null;
    }
    var resolvedFontCache = {};
    function fontCacheKey(font) {
        return normKey(font.postscript || '') + '|' + norm(font.family || '') + '|' + normStyle(font.style || '');
    }
    function resolveFontEx(font) {
        var postscript = String(font.postscript || '');
        var family = String(font.family || '');
        var style = String(font.style || '');
        var cacheKey = fontCacheKey(font);
        if (resolvedFontCache.hasOwnProperty(cacheKey)) { return resolvedFontCache[cacheKey]; }
        indexFonts();
        var rec = null, how = '';
        if (postscript) {
            rec = fontByPs[norm(postscript)] || null;
            if (rec) { how = 'postscript'; }
            if (!rec) {
                rec = fontByPsLoose[normKey(postscript)] || null;
                if (rec) { how = 'postscript-loose'; }
            }
        }
        if (!rec && family) {
            rec = fontByFamilyStyle[norm(family) + '|' + normStyle(style)] || null;
            if (rec) { how = 'family-style'; }
        }
        if (!rec && postscript) {
            rec = fontByFull[norm(postscript)] || null;
            if (rec) { how = 'full-name'; }
        }
        var obj = rec ? fontObject(rec) : null;
        var res = { obj: obj, rec: rec, how: obj ? how : '' };
        resolvedFontCache[cacheKey] = res;
        return res;
    }
    function resolveFont(font) {
        return resolveFontEx(font).obj;
    }
    var missingFontSeen = {};
    function recordMissingFont(font) {
        var key = normKey(font.postscript) + '|' + norm(font.family) + '|' + norm(font.style);
        if (missingFontSeen[key]) { return; }
        missingFontSeen[key] = true;
        result.missingFonts.push({ postscript: font.postscript, family: font.family, style: font.style });
    }

    /* ---------- colors ---------- */
    var processColorCache = {}, spotColorCache = {}, gradientCache = {};
    function colorKeyOf(spec) {
        if (spec.id) { return String(spec.id); }
        if (spec.kind === 'process') { return spec.space + ':' + spec.values.join(','); }
        if (spec.kind === 'spot') { return 'spot:' + spec.name + ':' + spec.values.join(','); }
        return String(spec.kind);
    }
    function uniqueColorName(base) {
        var name = base, n = 2;
        while (true) {
            var existing = safe(function () { return doc.colors.itemByName(name); }, null);
            if (!existing || !safe(function () { return existing.isValid; }, false)) { return name; }
            name = base + ' ' + n; n++;
        }
    }
    function getProcessColor(space, values) {
        var key = space + ':' + values.join(',');
        if (processColorCache[key]) { return processColorCache[key]; }
        var c = null;
        try {
            c = doc.colors.add({ name: uniqueColorName('AI2ID ' + space + ' ' + values.join('_')), model: ColorModel.PROCESS, space: ColorSpace[space], colorValue: values });
        } catch (e) {
            fail('COLOR_CREATE_FAILED', 'Could not create ' + space + ' color [' + values.join(',') + ']: ' + e.message, null);
            c = doc.swatches.itemByName('Black');
        }
        processColorCache[key] = c;
        return c;
    }
    function getSpotColor(name, space, values) {
        var key = name + '|' + space + '|' + values.join(',');
        if (spotColorCache[key]) { return spotColorCache[key]; }
        var c = null;
        try {
            var existing = doc.colors.itemByName(name);
            if (existing && existing.isValid) { c = existing; }
            else { c = doc.colors.add({ name: name, model: ColorModel.SPOT, space: ColorSpace[space], colorValue: values }); }
        } catch (e) {
            fail('SPOT_CREATE_FAILED', 'Could not create spot color ' + name + ': ' + e.message, null);
            c = getProcessColor(space, values);
        }
        spotColorCache[key] = c;
        return c;
    }
    function getGradient(spec) {
        var key = colorKeyOf(spec) + '|' + spec.gradientType + '|' + (spec.stops ? spec.stops.length : 0);
        if (gradientCache[key]) { return gradientCache[key]; }
        var g = null;
        try {
            var gname = 'AI2ID Gradient ' + (doc.gradients.length + 1);
            var guard = 0;
            while (guard < 500 && safe(function () { var e = doc.gradients.itemByName(gname); return !!(e && e.isValid); }, false)) {
                gname += '_'; guard++;
            }
            g = doc.gradients.add({ name: gname, type: GradientType[spec.gradientType || 'LINEAR'] });
            var stops = g.gradientStops;
            var si, baseColor;
            for (si = 0; si < spec.stops.length; si++) {
                var st = spec.stops[si];
                baseColor = getColorSpec(st.color);
                var stopObj;
                if (si < 2) { stopObj = stops[si]; }
                else { stopObj = stops.add(); }
                /* Note (verified): gradientStops[0].midpoint throws "property is not
                   applicable in the current state" in InDesign 22; the first stop's
                   default midpoint is 50% and cannot be scripted. */
                try { stopObj.stopColor = baseColor; } catch (e1) { fail('GRADIENT_STOP_COLOR', 'Could not set gradient stop color: ' + e1.message, null); }
                try { stopObj.location = st.ramp; } catch (e2) { fail('GRADIENT_STOP_LOCATION', 'Could not set gradient stop location: ' + e2.message, null); }
                if (si > 0) {
                    try { stopObj.midpoint = st.mid; } catch (e3) { warn('GRADIENT_MIDPOINT_SKIPPED', 'Could not set gradient midpoint for stop ' + si + ': ' + e3.message, null); }
                } else if (Math.abs(Number(st.mid) - 50) > 0.01) {
                    warn('GRADIENT_MIDPOINT_SKIPPED', 'InDesign scripting cannot change the midpoint of a gradient\'s first stop; 50% was used.', null);
                }
            }
        } catch (e) {
            fail('GRADIENT_CREATE_FAILED', 'Could not create gradient: ' + e.message, null);
            g = null;
        }
        gradientCache[key] = g;
        return g;
    }
    function getColorSpec(spec) {
        if (!spec || spec.kind === 'none') { return noneSwatch; }
        if (spec.kind === 'process') { return getProcessColor(spec.space, spec.values); }
        if (spec.kind === 'spot') { return getSpotColor(spec.name, spec.space, spec.values); }
        if (spec.kind === 'gradient') { return getGradient(spec); }
        return noneSwatch;
    }
    /* Text characters cannot take a gradient fill through scripting: use the first stop. */
    function getTextColor(spec) {
        if (!spec || spec.kind === 'none') { return noneSwatch; }
        if (spec.kind === 'gradient' && spec.stops && spec.stops.length) {
            return getColorSpec(spec.stops[0].color);
        }
        if (spec.kind === 'gradient') { return noneSwatch; }
        return getColorSpec(spec);
    }

    /* ---------- appearance ---------- */
    var noneSwatch = null, doc = null, pg = null;

    function applyAppearance(item, spec, itemId) {
        var fill = spec.fill || { kind: 'none' };
        if (fill.kind === 'none') {
            item.fillColor = noneSwatch;
        } else if (fill.kind === 'gradient') {
            var g = getGradient(fill);
            if (g) {
                item.fillColor = g;
                safe(function () { item.gradientFillAngle = fill.angle; });
                if (fill.origin) { safe(function () { item.gradientFillStart = fill.origin; }); }
                safe(function () { item.gradientFillLength = fill.length; });
            } else { item.fillColor = noneSwatch; }
        } else {
            var fc = getColorSpec(fill);
            item.fillColor = fc;
            if (fill.kind === 'spot') { safe(function () { item.fillTint = fill.tint; }); }
        }
        var stroke = spec.stroke || { kind: 'none' };
        if (stroke.kind === 'none' || !spec.strokeWeight || spec.strokeWeight <= 0) {
            item.strokeColor = noneSwatch;
            safe(function () { item.strokeWeight = 0; });
        } else {
            var sc = getColorSpec(stroke);
            item.strokeColor = sc;
            item.strokeWeight = spec.strokeWeight;
            if (stroke.kind === 'spot') { safe(function () { item.strokeTint = stroke.tint; }); }
            if (spec.strokeCap) { safe(function () { item.endCap = EndCap[spec.strokeCap]; }); }
            if (spec.strokeJoin) { safe(function () { item.endJoin = EndJoin[spec.strokeJoin]; }); }
            if (spec.miterLimit) { safe(function () { item.miterLimit = spec.miterLimit; }); }
            if (spec.dashes && spec.dashes.length) {
                safe(function () {
                    /* InDesign requires the stroke type to be a dashed style
                       before strokeDashAndGap can be assigned. */
                    var style = null, styles = doc.strokeStyles, si, nm;
                    for (si = 0; si < styles.length; si++) {
                        nm = String(safe(function () { return styles[si].name; }, ''));
                        if (nm === 'Dashed') { style = styles[si]; break; }
                    }
                    if (!style) { style = safe(function () { return doc.strokeStyles.itemByName('Dashed'); }, null); }
                    if (style && safe(function () { return style.isValid; }, true)) { item.strokeType = style; }
                    item.strokeDashAndGap = spec.dashes;
                });
            }
        }
        if (spec.opacity !== undefined && spec.opacity < 100) {
            safe(function () { item.transparencySettings.blendingSettings.opacity = spec.opacity; });
        }
        if (spec.blendMode && spec.blendMode !== 'NORMAL') {
            safe(function () { item.transparencySettings.blendingSettings.blendMode = BlendMode[spec.blendMode]; });
        }
    }

    /* ---------- items ---------- */
    var itemCounts = { textFrames: 0, polygons: 0, graphicLines: 0, groups: 0, rectangles: 0, images: 0, compoundPaths: 0 };
    var layerObjs = [];

    function convertPoints(points) {
        /* InDesign Path.entirePath / pathPoints arrays are ordered
           [leftDirection, anchor, rightDirection]. The plan stores them
           keyed (a, l, r) in a Y-down page coordinate system. */
        var out = [], i;
        for (i = 0; i < points.length; i++) {
            out.push([points[i].l, points[i].a, points[i].r]);
        }
        return out;
    }

    function setPathPoints(path, points, closed) {
        path.entirePath = convertPoints(points);
        path.pathType = closed ? PathType.CLOSED_PATH : PathType.OPEN_PATH;
    }

    function createPath(node, layer, itemId) {
        var item = null;
        try {
            if (node.closed) {
                item = pg.polygons.add();
                setPathPoints(item.paths[0], node.points, true);
                itemCounts.polygons++;
            } else {
                item = pg.graphicLines.add();
                setPathPoints(item.paths[0], node.points, false);
                itemCounts.graphicLines++;
            }
            item.itemLayer = layer;
            item.label = itemId;
            applyAppearance(item, node, itemId);
            return item;
        } catch (e) {
            fail('PATH_CREATE_FAILED', 'Path ' + itemId + ' could not be created: ' + e.message, itemId);
            return null;
        }
    }

    function createCompound(node, layer, itemId) {
        try {
            var poly = pg.polygons.add();
            var i, sub;
            for (i = 0; i < node.subPaths.length; i++) {
                sub = node.subPaths[i];
                var path;
                if (i === 0) { path = poly.paths[0]; }
                else { path = poly.paths.add(); }
                setPathPoints(path, sub.points, sub.closed !== false);
            }
            poly.itemLayer = layer;
            poly.label = itemId;
            applyAppearance(poly, node, itemId);
            itemCounts.compoundPaths++;
            if (node.evenodd) {
                warn('COMPOUND_EVENODD', 'Compound path ' + itemId + ' uses even-odd fill in the source; InDesign scripting does not expose a fill-rule switch, so the sub-paths are imported with default winding.', itemId);
            }
            return poly;
        } catch (e) {
            fail('COMPOUND_CREATE_FAILED', 'Compound path ' + itemId + ' could not be created: ' + e.message, itemId);
            return null;
        }
    }

    function createImage(node, layer, itemId) {
        try {
            var b = node.bounds;
            var rect = pg.rectangles.add({ geometricBounds: b });
            rect.fillColor = noneSwatch;
            rect.strokeColor = noneSwatch;
            rect.strokeWeight = 0;
            rect.itemLayer = layer;
            rect.label = itemId;
            var f = new File(String(node.assetPath || ''));
            if (!f.exists && node.asset) {
                f = new File(String(node.asset));
            }
            if (!f.exists) {
                fail('IMAGE_ASSET_MISSING', 'Image asset for ' + itemId + ' was not found on disk: ' + String(node.assetPath), itemId);
                rect.remove();
                return null;
            }
            rect.place(f);
            rect.fit(FitOptions.CONTENT_TO_FRAME);
            if (node.opacity !== undefined && node.opacity < 100) {
                rect.transparencySettings.blendingSettings.opacity = node.opacity;
            }
            if (node.blendMode && node.blendMode !== 'NORMAL') {
                rect.transparencySettings.blendingSettings.blendMode = BlendMode[node.blendMode];
            }
            itemCounts.rectangles++;
            itemCounts.images++;
            result.counts.images = itemCounts.images;
            return rect;
        } catch (e) {
            fail('IMAGE_PLACE_FAILED', 'Image ' + itemId + ' could not be placed: ' + e.message, itemId);
            return null;
        }
    }

    function createGroup(node, layer, itemId) {
        var items = [], i, child, kids = node.children || [];
        /* Illustrator collection order is front-to-back (index 0 is the topmost
           object). InDesign places each newly created page item on top of the
           previous ones, so children are created in reverse order to preserve
           the source stacking. */
        for (i = kids.length - 1; i >= 0; i--) {
            child = createNode(kids[i], layer);
            if (child) { items.push(child); }
        }
        items.reverse();
        if (!items.length) { return null; }
        if (items.length === 1) {
            /* InDesign refuses Groups.add() with a single item ("Invalid parameter").
               A one-child group is visually identical to the bare item, so keep
               the item and record the structural simplification. */
            warn('GROUP_SINGLE_CHILD', 'Group ' + itemId + ' contains only one importable object; it was imported as a plain item.', itemId);
            return items[0];
        }
        progress('    grouping ' + items.length + ' items for ' + itemId);
        try {
            var grp = pg.groups.add(items);
            progress('    grouped ' + itemId + ' n=' + items.length);
            grp.itemLayer = layer;
            grp.label = itemId;
            itemCounts.groups++;
            if (node.opacity !== undefined && node.opacity < 100) {
                safe(function () { grp.transparencySettings.blendingSettings.opacity = node.opacity; });
            }
            if (node.blendMode && node.blendMode !== 'NORMAL') {
                safe(function () { grp.transparencySettings.blendingSettings.blendMode = BlendMode[node.blendMode]; });
            }
            return grp;
        } catch (e) {
            fail('GROUP_CREATE_FAILED', 'Group ' + itemId + ' could not be grouped: ' + e.message, itemId);
            return items.length ? items[0] : null;
        }
    }

    function applyParagraphStyle(para, pa) {
        safe(function () { para.justification = Justification[pa.justification]; });
        if (pa.direction) {
            safe(function () { para.paragraphDirection = ParagraphDirectionOptions[pa.direction]; });
        }
        if (pa.composer) { safe(function () { para.composer = pa.composer; }); }
        if (pa.firstLineIndent !== undefined && pa.firstLineIndent !== null) { safe(function () { para.firstLineIndent = pa.firstLineIndent; }); }
        if (pa.leftIndent !== undefined && pa.leftIndent !== null) { safe(function () { para.leftIndent = pa.leftIndent; }); }
        if (pa.rightIndent !== undefined && pa.rightIndent !== null) { safe(function () { para.rightIndent = pa.rightIndent; }); }
        if (pa.spaceBefore !== undefined && pa.spaceBefore !== null) { safe(function () { para.spaceBefore = pa.spaceBefore; }); }
        if (pa.spaceAfter !== undefined && pa.spaceAfter !== null) { safe(function () { para.spaceAfter = pa.spaceAfter; }); }
        safe(function () { para.hyphenation = !!pa.hyphenation; });
        if (pa.autoLeading !== undefined && pa.autoLeading !== null) { safe(function () { para.autoLeading = Number(pa.autoLeading); }); }
    }

    function applyRunStyle(range, run, itemId, fontReportSeen) {
        var fspec = run.font || {};
        var fres = resolveFontEx(fspec);
        var font = fres.obj;
        if (font) {
            progress('      font resolved: ' + safe(function () { return String(font.name); }, '?') + ' via ' + fres.how);
            var resolvedPs = fres.rec ? fres.rec.ps : '';
            var gotPs = String(safe(function () { return font.postscriptName; }, resolvedPs));
            var fk = fontCacheKey(fspec);
            if (!fontReportSeen[fk]) {
                fontReportSeen[fk] = true;
                result.fontsResolved.push({
                    requested: fspec,
                    resolved: String(safe(function () { return font.name; }, '')),
                    resolvedPostscript: gotPs,
                    matchedBy: fres.how
                });
            }
            if (fspec.postscript && gotPs && norm(fspec.postscript) !== norm(gotPs)) {
                warn('FONT_IDENTITY_MISMATCH', 'Font requested as PostScript "' + fspec.postscript + '" is not installed; matched installed font "' + gotPs + '" by ' + fres.how + '.', itemId);
            }
            safe(function () { range.appliedFont = font; });
            progress('      font applied');
        } else {
            recordMissingFont(fspec);
            warn('MISSING_FONT', 'Font "' + (fspec.postscript || fspec.family) + '" is not installed in InDesign; text in item ' + itemId + ' is preserved but uses the default font for this run.', itemId);
        }
        if (run.size !== undefined && run.size !== null) { safe(function () { range.pointSize = run.size; }); }
        if (run.leading !== undefined && run.leading !== null) { safe(function () { range.leading = run.leading; }); }
        if (run.tracking !== undefined && run.tracking !== null) { safe(function () { range.tracking = run.tracking; }); }
        if (run.kerningValue !== undefined && run.kerningValue !== null) {
            safe(function () { range.kerningValue = run.kerningValue; });
        } else if (run.kerningMethod) {
            safe(function () { range.kerningMethod = run.kerningMethod; });
        }
        if (run.fill && run.fill.kind !== 'none') {
            var fillSpec = run.fill;
            if (fillSpec.kind === 'gradient') {
                warn('TEXT_GRADIENT_FILL', 'Gradient fill on text in item ' + itemId + ' was replaced by the gradient\'s first stop color (InDesign scripting cannot apply gradients to characters).', itemId);
            }
            var fc = getTextColor(fillSpec);
            if (fc) {
                safe(function () { range.fillColor = fc; });
                if (fillSpec.kind === 'spot') { safe(function () { range.fillTint = fillSpec.tint; }); }
            }
        }
        if (run.stroke && run.stroke.kind !== 'none' && run.strokeWeight > 0) {
            var sc = getTextColor(run.stroke);
            if (sc) {
                safe(function () { range.strokeColor = sc; });
                safe(function () { range.strokeWeight = run.strokeWeight; });
            }
        }
        if (run.baselineShift !== undefined) { safe(function () { range.baselineShift = run.baselineShift; }); }
        if (run.horizontalScale !== undefined) { safe(function () { range.horizontalScale = run.horizontalScale; }); }
        if (run.verticalScale !== undefined) { safe(function () { range.verticalScale = run.verticalScale; }); }
        if (run.characterRotation !== undefined) { safe(function () { range.characterRotation = run.characterRotation; }); }
        if (run.underline !== undefined) { safe(function () { range.underline = !!run.underline; }); }
        if (run.strikeThru !== undefined) { safe(function () { range.strikeThru = !!run.strikeThru; }); }
        if (run.capitalization) { safe(function () { range.capitalization = Capitalization[run.capitalization]; }); }
        if (run.ligatures !== undefined) { safe(function () { range.ligatures = !!run.ligatures; }); }
        if (run.noBreak !== undefined) { safe(function () { range.noBreak = !!run.noBreak; }); }
        if (run.digitsType) { safe(function () { range.digitsType = DigitsTypeOptions[run.digitsType]; }); }
        if (run.characterDirection) { safe(function () { range.characterDirection = CharacterDirectionOptions[run.characterDirection]; }); }
        progress('      run style complete');
    }

    function createText(node, layer, itemId, fontReportSeen) {
        try {
            var tf = pg.textFrames.add({ geometricBounds: node.frameBounds });
            progress('    tf added');
            tf.itemLayer = layer;
            tf.label = itemId;
            tf.contents = String(node.contents === undefined ? '' : node.contents);
            progress('    tf contents set len=' + tf.contents.length);
            var story = tf.parentStory;
            if (node.storyDirection) {
                safe(function () { story.storyPreferences.storyDirection = StoryDirectionOptions[node.storyDirection]; });
            }
            progress('    story direction set');
            var i;
            if (node.contents && node.contents.length) {
                var paraCount = story.paragraphs.length;
                for (i = 0; i < paraCount; i++) {
                    var pa = (node.paragraphs && node.paragraphs.length) ? node.paragraphs[Math.min(i, node.paragraphs.length - 1)] : null;
                    if (pa) { applyParagraphStyle(story.paragraphs[i], pa); }
                }
                progress('    paragraphs styled: ' + paraCount);
                var storyLen = story.characters.length;
                for (i = 0; i < node.runs.length; i++) {
                    var run = node.runs[i];
                    var start = Math.max(0, run.start);
                    var end = Math.min(storyLen - 1, run.end);
                    if (start > end) { continue; }
                    progress('    run ' + i + ' [' + start + '..' + end + '] font=' + (run.font && run.font.postscript));
                    var range = story.characters.itemByRange(start, end);
                    applyRunStyle(range, run, itemId, fontReportSeen);
                    progress('    run ' + i + ' styled');
                }
            }
            progress('    setting frame prefs');
            tf.textFramePreferences.insetSpacing = [0, 0, 0, 0];
            safe(function () { tf.textFramePreferences.ignoreWrap = true; });
            if (node.firstBaselineOffset !== undefined && node.firstBaselineOffset !== null) {
                tf.textFramePreferences.firstBaselineOffset = FirstBaseline.FIXED_HEIGHT;
                tf.textFramePreferences.minimumFirstBaselineOffset = node.firstBaselineOffset;
            }
            tf.textFramePreferences.autoSizingType = AutoSizingTypeEnum.OFF;
            progress('    frame prefs set baseline=' + node.firstBaselineOffset);
            if (node.rotation && Math.abs(node.rotation) > 0.01) {
                safe(function () { tf.rotationAngle = -node.rotation; });
            }
            if (node.opacity !== undefined && node.opacity < 100) {
                safe(function () { tf.transparencySettings.blendingSettings.opacity = node.opacity; });
            }
            itemCounts.textFrames++;
            return tf;
        } catch (e) {
            fail('TEXT_CREATE_FAILED', 'Text frame ' + itemId + ' could not be created: ' + e.message, itemId);
            return null;
        }
    }

    var fontReportSeen = {};

    function createNode(node, layer) {
        var kind = node.kind;
        var id = node.id;
        progress('  create ' + kind + ' ' + id);
        if (kind === 'text') { return createText(node, layer, id, fontReportSeen); }
        if (kind === 'path') { return createPath(node, layer, id); }
        if (kind === 'compoundPath') { return createCompound(node, layer, id); }
        if (kind === 'group') { return createGroup(node, layer, id); }
        if (kind === 'image') { return createImage(node, layer, id); }
        warn('UNKNOWN_NODE', 'Unknown plan node kind "' + kind + '" for ' + id + ' was skipped.', id);
        return null;
    }

    /* ============================ main ============================ */
    var prevInteraction = null, prevRedraw = null, prevUnit = null;
    var saved = false;
    try {
        result.inDesignVersion = String(safe(function () { return app.version; }, ''));
        prevInteraction = safe(function () { return app.scriptPreferences.userInteractionLevel; }, null);
        prevRedraw = safe(function () { return app.scriptPreferences.enableRedraw; }, null);
        safe(function () { app.scriptPreferences.userInteractionLevel = UserInteractionLevels.NEVER_INTERACT; });
        safe(function () { app.scriptPreferences.enableRedraw = false; });

        if (!PLAN_PATH) { throw new Error('No plan path supplied'); }
        progress('reading plan');
        var planText = readText(PLAN_PATH);
        if (planText.charCodeAt(0) === 0xFEFF) { planText = planText.substring(1); }
        var plan = eval('(' + planText + ')');
        if (!plan || !plan.document) { throw new Error('Import plan is empty or malformed'); }
        progress('plan parsed; version=' + String(plan.schemaVersion));

        var outFile = new File(OUTPUT_PATH);
        if (outFile.exists && !ALLOW_OVERWRITE) {
            fail('OUTPUT_EXISTS', 'Output file already exists and overwriting is disabled: ' + OUTPUT_PATH, null);
            writeResult();
            restoreApp(prevInteraction, prevRedraw);
            return 'AI2ID_IMPORT_DONE ok=false OUTPUT_EXISTS';
        }

        doc = app.documents.add();
        progress('document added: ' + doc.name);
        noneSwatch = doc.swatches.itemByName('None');
        doc.viewPreferences.horizontalMeasurementUnits = MeasurementUnits.POINTS;
        doc.viewPreferences.verticalMeasurementUnits = MeasurementUnits.POINTS;
        doc.viewPreferences.rulerOrigin = RulerOrigin.PAGE_ORIGIN;
        var dp = doc.documentPreferences;
        dp.facingPages = false;
        dp.pageWidth = plan.document.pageWidth;
        dp.pageHeight = plan.document.pageHeight;
        dp.pagesPerDocument = 1;
        pg = doc.pages[0];
        progress('page setup done: ' + plan.document.pageWidth + ' x ' + plan.document.pageHeight);

        /* layers: source order is top -> bottom, same as InDesign */
        var srcLayers = plan.document.layers || [];
        var i;
        if (srcLayers.length) {
            doc.layers[0].name = srcLayers[srcLayers.length - 1].name || 'Layer 1';
            layerObjs[srcLayers.length - 1] = doc.layers[0];
            for (i = srcLayers.length - 2; i >= 0; i--) {
                layerObjs[i] = doc.layers.add({ name: srcLayers[i].name || ('Layer ' + (i + 1)) });
            }
            for (i = 0; i < srcLayers.length; i++) {
                var layerPlan = srcLayers[i];
                var layerObj = layerObjs[i];
                var items = layerPlan.items || [];
                var j;
                /* Source order is front-to-back; create back-to-front so the
                   topmost source item ends up on top in InDesign. */
                for (j = items.length - 1; j >= 0; j--) {
                    progress('layer ' + i + ' item ' + items[j].id + ' kind=' + items[j].kind);
                    try {
                        createNode(items[j], layerObj);
                    } catch (ie) {
                        progress('ITEM EXCEPTION ' + items[j].id + ': ' + String(ie));
                        fail('ITEM_IMPORT_FAILED', 'Item ' + items[j].id + ' could not be imported: ' + String(ie), items[j].id);
                    }
                    progress('layer ' + i + ' item ' + items[j].id + ' finished');
                }
            }
            /* apply visibility / lock state only after items exist */
            for (i = 0; i < srcLayers.length; i++) {
                var lp = srcLayers[i], lo = layerObjs[i];
                safe(function () { lo.printable = lp.printable !== false; });
                safe(function () { lo.visible = lp.visible !== false; });
                if (lp.locked) { safe(function () { lo.locked = true; }); }
            }
        } else {
            warn('NO_LAYERS', 'The import plan contains no layers.', null);
        }

        safe(function () { doc.metadataPreferences.documentTitle = String(plan.document.title || ''); });

        /* text frame summaries: doc.textFrames omits frames nested in groups,
           so walk allPageItems instead */
        var allItemsForSummary = safe(function () { return doc.allPageItems; }, []);
        for (i = 0; i < allItemsForSummary.length; i++) {
            var itemForSummary = allItemsForSummary[i];
            var ctorName = String(safe(function () { return itemForSummary.constructor.name; }, ''));
            if (ctorName !== 'TextFrame') { continue; }
            result.textFrames.push({
                label: String(safe(function () { return itemForSummary.label; }, '')),
                chars: safe(function () { return num(itemForSummary.parentStory.characters.length, 0); }, 0),
                overflows: safe(function () { return !!itemForSummary.overflows; }, false)
            });
        }

        /* save */
        progress('saving to ' + OUTPUT_PATH);
        doc.save(outFile);
        progress('save returned');
        saved = true;
        result.fileExists = outFile.exists;
        result.fileSize = outFile.exists ? outFile.length : 0;
        if (!result.fileExists || result.fileSize <= 0) {
            fail('SAVE_FAILED', 'InDesign reported a save but the output file is missing or empty: ' + OUTPUT_PATH, null);
        }

        result.document = {
            pages: doc.pages.length,
            pageWidth: plan.document.pageWidth,
            pageHeight: plan.document.pageHeight,
            layerNames: safe(function () { return doc.layers.everyItem().name; }, []),
            sourceColorSpace: plan.document.sourceColorSpace
        };
        result.counts = {
            textFrames: itemCounts.textFrames,
            polygons: itemCounts.polygons,
            graphicLines: itemCounts.graphicLines,
            groups: itemCounts.groups,
            rectangles: itemCounts.rectangles,
            images: itemCounts.images,
            compoundPaths: itemCounts.compoundPaths,
            allPageItems: doc.allPageItems.length,
            docTextFrames: doc.textFrames.length
        };
        result.ok = result.errors.length === 0 && result.fileExists && result.fileSize > 0;
        progress('done ok=' + result.ok);
    } catch (e) {
        fail('IMPORT_FAILED', String(e) + (e.line ? ' (line ' + e.line + ')' : ''), null);
        progress('FAILED: ' + String(e) + (e.line ? ' line ' + e.line : ''));
        result.ok = false;
    } finally {
        try { if (doc && !saved) { doc.close(SaveOptions.NO); } else if (doc && saved) { doc.close(SaveOptions.NO); } } catch (e2) {}
        doc = null;
        restoreApp(prevInteraction, prevRedraw);
    }
    writeResult();
    return 'AI2ID_IMPORT_DONE ok=' + result.ok;

    function restoreApp(interaction, redraw) {
        if (interaction !== null && interaction !== undefined) { safe(function () { app.scriptPreferences.userInteractionLevel = interaction; }); }
        if (redraw !== null && redraw !== undefined) { safe(function () { app.scriptPreferences.enableRedraw = redraw; }); }
    }
}());
