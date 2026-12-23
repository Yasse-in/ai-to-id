/*
 * AI2ID Studio - Illustrator extraction adapter (ExtendScript / ES3)
 *
 * Reads an Illustrator document (never saves it) and writes a versioned JSON
 * intermediate model plus exported raster assets.
 *
 * Inputs (globals defined by the generated bootstrap):
 *   AI2ID_CFG = {
 *     sourcePath : absolute path of the .ai file
 *     outputPath : absolute path of the intermediate JSON file
 *     assetsDir  : absolute path of the Assets directory (may not exist yet)
 *     artboard   : index of the artboard to use as the destination page (0)
 *     imageScale : raster export scale in percent (200)
 *     exportImages : boolean
 *   }
 *
 * The script never calls doc.save() on the source document and always closes
 * it with SaveOptions.DONOTSAVECHANGES.
 */
(function () {
    var CFG = AI2ID_CFG || {};
    var SRC = String(CFG.sourcePath || '');
    var OUT = String(CFG.outputPath || '');
    var ASSETS = String(CFG.assetsDir || '');
    var ARTBOARD_INDEX = CFG.artboard === undefined ? 0 : Number(CFG.artboard);
    var IMAGE_SCALE = CFG.imageScale === undefined ? 200 : Number(CFG.imageScale);
    var EXPORT_IMAGES = CFG.exportImages !== false;
    var ASSET_PREFIX = CFG.assetPrefix ? String(CFG.assetPrefix) + '_' : '';

    var warnings = [];
    var errors = [];
    var counters = { layers: 0, items: 0, texts: 0, characters: 0, paths: 0, compoundPaths: 0, groups: 0, rasters: 0, placed: 0, unsupported: 0, gradients: 0, spotColors: 0, exportedAssets: 0 };

    function warn(code, message, itemId) {
        warnings.push({ code: String(code), message: String(message), itemId: itemId ? String(itemId) : null });
    }
    function fail(code, message, itemId) {
        errors.push({ code: String(code), message: String(message), itemId: itemId ? String(itemId) : null });
    }
    function safe(fn, fallback) {
        try { var v = fn(); return v === undefined ? fallback : v; } catch (e) { return fallback; }
    }
    function num(v, fallback) {
        if (typeof v === 'number' && isFinite(v)) { return v; }
        return fallback;
    }

    /* ---------- minimal JSON serializer (ExtendScript has no JSON) ---------- */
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
        for (k in o) {
            if (o.hasOwnProperty(k)) { a.push(q(k) + ':' + J(o[k])); }
        }
        return '{' + a.join(',') + '}';
    }

    /* ---------- enum / color helpers ---------- */
    function enumName(v) {
        var s = safe(function () { return String(v); }, '');
        var dot = s.indexOf('.');
        return dot >= 0 ? s.substring(dot + 1) : s;
    }
    function stripPrefix(s) {
        s = String(s);
        var dot = s.indexOf('.');
        return dot >= 0 ? s.substring(dot + 1) : s;
    }

    function colorObject(c) {
        if (!c) { return { type: 'none' }; }
        var t = safe(function () { return String(c.typename); }, '');
        if (t === 'NoColor') { return { type: 'none' }; }
        if (t === 'CMYKColor') {
            return { type: 'cmyk', values: [num(c.cyan, 0), num(c.magenta, 0), num(c.yellow, 0), num(c.black, 0)] };
        }
        if (t === 'RGBColor') {
            return { type: 'rgb', values: [num(c.red, 0), num(c.green, 0), num(c.blue, 0)] };
        }
        if (t === 'GrayColor') {
            return { type: 'gray', values: [num(c.gray, 0)] };
        }
        if (t === 'SpotColor') {
            counters.spotColors++;
            return {
                type: 'spot',
                name: safe(function () { return String(c.spot.name); }, ''),
                tint: num(c.tint, 100),
                base: safe(function () { return colorObject(c.spot.color); }, { type: 'none' })
            };
        }
        if (t === 'GradientColor') {
            counters.gradients++;
            var stops = [];
            var g = safe(function () { return c.gradient; }, null);
            if (g) {
                var gs = safe(function () { return g.gradientStops; }, []);
                var i;
                for (i = 0; i < gs.length; i++) {
                    stops.push({
                        ramp: num(safe(function () { return gs[i].rampPoint; }, 0), 0),
                        mid: num(safe(function () { return gs[i].midPoint; }, 50), 50),
                        color: safe(function () { return colorObject(gs[i].color); }, { type: 'none' })
                    });
                }
            }
            return {
                type: 'gradient',
                name: safe(function () { return String(g.name); }, ''),
                gradientType: enumName(safe(function () { return g.type; }, 'LINEAR')).toLowerCase(),
                angle: num(safe(function () { return c.angle; }, 0), 0),
                origin: safe(function () { return [num(c.origin[0], 0), num(c.origin[1], 0)]; }, [0, 0]),
                length: num(safe(function () { return c.length; }, 0), 0),
                stops: stops
            };
        }
        if (t === 'PatternColor') {
            return { type: 'pattern', name: safe(function () { return String(c.pattern ? c.pattern.name : ''); }, '') };
        }
        return { type: 'unknown', typename: t };
    }

    function matrixOf(item) {
        var m = safe(function () { return item.matrix; }, null);
        if (!m) { return [1, 0, 0, 1, 0, 0]; }
        return [
            num(safe(function () { return m.mValueA; }, 1), 1),
            num(safe(function () { return m.mValueB; }, 0), 0),
            num(safe(function () { return m.mValueC; }, 0), 0),
            num(safe(function () { return m.mValueD; }, 1), 1),
            num(safe(function () { return m.mValueTX; }, 0), 0),
            num(safe(function () { return m.mValueTY; }, 0), 0)
        ];
    }

    function boundsOf(item) {
        var b = safe(function () { return item.geometricBounds; }, null);
        if (!b || b.length < 4) { return null; }
        return [num(b[0], 0), num(b[1], 0), num(b[2], 0), num(b[3], 0)];
    }

    /* ---------- path extraction ---------- */
    function extractPoints(pathItem, cap) {
        var pts = [], np = safe(function () { return pathItem.pathPoints.length; }, 0), i;
        for (i = 0; i < np; i++) {
            if (cap && pts.length >= cap) { break; }
            var pt = pathItem.pathPoints[i];
            var a = pt.anchor, l = pt.leftDirection, r = pt.rightDirection;
            pts.push({
                anchor: [num(a[0], 0), num(a[1], 0)],
                left: [num(l[0], 0), num(l[1], 0)],
                right: [num(r[0], 0), num(r[1], 0)],
                type: enumName(safe(function () { return pt.pointType; }, 'CORNER'))
            });
        }
        return pts;
    }

    function pathAppearance(pathItem) {
        var o = {};
        o.filled = safe(function () { return !!pathItem.filled; }, false);
        o.stroked = safe(function () { return !!pathItem.stroked; }, false);
        o.fill = safe(function () { return colorObject(pathItem.fillColor); }, { type: 'none' });
        o.stroke = safe(function () { return colorObject(pathItem.strokeColor); }, { type: 'none' });
        o.strokeWeight = safe(function () { var v = pathItem.strokeWidth; return (v === undefined || v === null) ? null : num(v, null); }, null);
        o.strokeCap = enumName(safe(function () { return pathItem.strokeCap; }, ''));
        o.strokeJoin = enumName(safe(function () { return pathItem.strokeJoin; }, ''));
        o.miterLimit = safe(function () { var v = pathItem.strokeMiterLimit; return (v === undefined || v === null) ? null : num(v, null); }, null);
        o.dashes = safe(function () {
            var d = pathItem.strokeDashes, out = [], k;
            if (d && d.length !== undefined) { for (k = 0; k < d.length; k++) { out.push(num(d[k], 0)); } }
            return out;
        }, []);
        o.evenodd = safe(function () { return !!pathItem.evenodd; }, false);
        o.opacity = safe(function () { return num(pathItem.opacity, 100); }, 100);
        o.blendMode = enumName(safe(function () { return pathItem.blendingMode; }, 'NORMAL'));
        return o;
    }

    /* ---------- text extraction ---------- */
    function paragraphAttributes(pa) {
        var o = {};
        function e(key, enumVal) {
            o[key] = safe(function () { return stripPrefix(String(pa[enumVal])); }, '');
        }
        function n(key) {
            o[key] = safe(function () { return num(pa[key], null); }, null);
        }
        function b(key) {
            o[key] = safe(function () { return !!pa[key]; }, false);
        }
        e('justification', 'justification');
        e('paragraphDirection', 'paragraphDirection');
        e('leadingType', 'leadingType');
        e('composerEngine', 'composerEngine');
        e('kashidaWidth', 'kashidaWidth');
        e('kinsokuOrder', 'kinsokuOrder');
        e('burasagariType', 'burasagariType');
        n('firstLineIndent'); n('leftIndent'); n('rightIndent');
        n('spaceBefore'); n('spaceAfter'); n('autoLeadingAmount');
        n('hyphenationZone'); n('minimumHyphenatedWordSize'); n('minimumBeforeHyphen'); n('minimumAfterHyphen');
        b('hyphenation'); b('hyphenateCapitalizedWords'); b('everyLineComposer'); b('romanHanging');
        return o;
    }

    function characterAttributes(ca) {
        var o = {};
        var font = safe(function () { return ca.textFont; }, null);
        o.font = font ? safe(function () { return String(font.name); }, '') : '';
        o.fontFamily = font ? safe(function () { return String(font.family); }, '') : '';
        o.fontStyle = font ? safe(function () { return String(font.style); }, '') : '';
        o.size = safe(function () { return num(ca.size, null); }, null);
        o.horizontalScale = safe(function () { return num(ca.horizontalScale, 100); }, 100);
        o.verticalScale = safe(function () { return num(ca.verticalScale, 100); }, 100);
        o.tracking = safe(function () { return num(ca.tracking, 0); }, 0);
        var k = safe(function () { return ca.kerning; }, null);
        o.kerning = (typeof k === 'number' && isFinite(k)) ? k : null;
        o.kerningMethod = enumName(safe(function () { return ca.kerningMethod; }, ''));
        o.baselineShift = safe(function () { return num(ca.baselineShift, 0); }, 0);
        o.leading = safe(function () { return num(ca.leading, null); }, null);
        o.autoLeading = safe(function () { return !!ca.autoLeading; }, true);
        o.fill = safe(function () { return colorObject(ca.fillColor); }, { type: 'none' });
        o.stroke = safe(function () { return colorObject(ca.strokeColor); }, { type: 'none' });
        o.strokeWeight = safe(function () { return num(ca.strokeWeight, null); }, null);
        o.underline = safe(function () { return !!ca.underline; }, false);
        o.strikeThrough = safe(function () { return !!ca.strikeThrough; }, false);
        o.rotation = safe(function () { return num(ca.rotation, 0); }, 0);
        o.capitalization = enumName(safe(function () { return ca.capitalization; }, 'NORMALCAPS'));
        o.language = enumName(safe(function () { return ca.language; }, ''));
        o.ligature = safe(function () { return !!ca.ligature; }, true);
        o.discretionaryLigature = safe(function () { return !!ca.discretionaryLigature; }, false);
        o.contextualLigature = safe(function () { return !!ca.contextualLigature; }, true);
        o.noBreak = safe(function () { return !!ca.noBreak; }, false);
        o.digitSet = enumName(safe(function () { return ca.digitSet; }, ''));
        o.dirOverride = enumName(safe(function () { return ca.dirOverride; }, ''));
        o.baselineDirection = enumName(safe(function () { return ca.baselineDirection; }, ''));
        o.alignment = enumName(safe(function () { return ca.alignment; }, ''));
        o.overprintFill = safe(function () { return !!ca.overprintFill; }, false);
        o.overprintStroke = safe(function () { return !!ca.overprintStroke; }, false);
        return o;
    }

    /* Canonical text for a color so runs only merge when paint is identical. */
    function colorSig(c) {
        if (!c) { return 'none'; }
        var t = c.type || '';
        if (t === 'cmyk' || t === 'rgb' || t === 'gray') { return t + '(' + (c.values || []).join(',') + ')'; }
        if (t === 'spot') { return 'spot(' + c.name + ',' + c.tint + ',' + colorSig(c.base) + ')'; }
        if (t === 'gradient') {
            var parts = [], k;
            for (k = 0; k < (c.stops || []).length; k++) {
                parts.push(c.stops[k].ramp + '/' + c.stops[k].mid + '/' + colorSig(c.stops[k].color));
            }
            return 'gradient(' + c.gradientType + ',' + c.angle + ',' + parts.join(';') + ')';
        }
        return t + (t === 'pattern' ? '(' + (c.name || '') + ')' : '');
    }

    /* Signature used to merge consecutive characters with identical formatting. */
    function charSignature(a) {
        return [a.font, a.size, colorSig(a.fill), colorSig(a.stroke), a.strokeWeight,
            a.tracking, a.kerning, a.kerningMethod, a.horizontalScale, a.verticalScale, a.baselineShift,
            a.leading, a.autoLeading, a.underline, a.strikeThrough, a.rotation, a.capitalization,
            a.ligature, a.noBreak, a.digitSet, a.dirOverride, a.overprintFill, a.overprintStroke,
            a.language, a.alignment].join('|');
    }

    function extractTextFrame(tf, id, MAX_CHARS) {
        var rec = {};
        rec.type = 'text';
        rec.textType = (function () {
            var kind = enumName(safe(function () { return tf.kind; }, ''));
            if (kind === 'AREATEXT') { return 'area'; }
            if (kind === 'PATHTEXT') { return 'path'; }
            return 'point';
        }());
        var contents = safe(function () { return String(tf.contents); }, '');
        rec.contents = contents;
        rec.characters = contents.length;
        rec.orientation = enumName(safe(function () { return tf.orientation; }, 'HORIZONTAL'));
        if (rec.textType === 'point') {
            rec.anchor = safe(function () { var a = tf.anchor; return [num(a[0], 0), num(a[1], 0)]; }, null);
        } else {
            rec.anchor = null;
        }
        rec.matrix = matrixOf(tf);

        /* paragraphs */
        rec.paragraphs = [];
        var paras = safe(function () { return tf.paragraphs; }, []);
        var pi;
        for (pi = 0; pi < paras.length; pi++) {
            var pa = paras[pi];
            rec.paragraphs.push({
                index: pi,
                text: safe(function () { return String(pa.contents); }, ''),
                length: safe(function () { return num(pa.length, 0); }, 0),
                attributes: safe(function () { return paragraphAttributes(pa.paragraphAttributes); }, {})
            });
        }

        /* character runs */
        rec.runs = [];
        var total = contents.length;
        var scan = Math.min(total, MAX_CHARS);
        if (total > MAX_CHARS) {
            warn('TEXT_RUN_LIMIT', 'Text frame "' + id + '" has ' + total + ' characters; per-character formatting was analysed for the first ' + MAX_CHARS + ' characters only.', id);
        }
        var runStart = 0, prevSig = null, prevAttr = null, ci;
        for (ci = 0; ci < scan; ci++) {
            var attr = safe(function () { return characterAttributes(tf.characters[ci].characterAttributes); }, null);
            if (!attr) { continue; }
            var sig = charSignature(attr);
            if (prevSig === null) {
                prevSig = sig; prevAttr = attr; runStart = ci;
            } else if (sig !== prevSig) {
                rec.runs.push({ start: runStart, end: ci - 1, text: contents.substring(runStart, ci), attributes: prevAttr });
                prevSig = sig; prevAttr = attr; runStart = ci;
            }
        }
        if (prevSig !== null) {
            var endIndex = scan - 1;
            if (scan < total) {
                /* remainder beyond the scan cap inherits the last seen formatting and is flagged */
                rec.runs.push({ start: runStart, end: total - 1, text: contents.substring(runStart), attributes: prevAttr, truncated: true });
            } else {
                rec.runs.push({ start: runStart, end: endIndex, text: contents.substring(runStart), attributes: prevAttr });
            }
        }

        /* per-frame formatting summary (first character) for the analysis screen */
        rec.primaryFont = rec.runs.length ? rec.runs[0].attributes.font : '';
        rec.size = rec.runs.length ? rec.runs[0].attributes.size : null;
        rec.paragraphCount = rec.paragraphs.length;
        rec.lineCount = safe(function () { return num(tf.lines.length, 0); }, 0);

        if (rec.textType === 'path') {
            var tpath = safe(function () { return tf.textPath; }, null);
            rec.textPath = tpath ? { points: safe(function () { return extractPoints(tpath, 2000); }, []) } : null;
            warn('TEXT_ON_PATH', 'Text frame "' + id + '" is text on a path. It is transferred as live text in a straight frame; the curved baseline is not reproduced.', id);
        }
        return rec;
    }

    /* ---------- raster export ---------- */
    function pad4(n) { var s = String(n); while (s.length < 4) { s = '0' + s; } return s; }
    function assetFileName(prefix, index, ext) { return ASSET_PREFIX + prefix + '_' + pad4(index) + '.' + ext; }

    var exportSeq = 0;
    function exportRaster(item, id, index) {
        var res = { asset: null, error: null };
        if (!EXPORT_IMAGES) { res.error = 'image export disabled'; return res; }
        exportSeq++;
        var tmp = null;
        try {
            var w = num(safe(function () { return item.width; }, 0), 0);
            var h = num(safe(function () { return item.height; }, 0), 0);
            if (w <= 0 || h <= 0) { res.error = 'invalid raster size'; return res; }
            tmp = app.documents.add(DocumentColorSpace.RGB, w + 40, h + 40);
            var dup = item.duplicate(tmp, ElementPlacement.PLACEATEND);
            var b = safe(function () { return dup.geometricBounds; }, null);
            if (!b) { res.error = 'duplicate failed'; }
            tmp.artboards[0].artboardRect = [b[0], b[1], b[2], b[3]];
            var opts = new ExportOptionsPNG24();
            opts.antiAliasing = true;
            opts.transparency = true;
            opts.artBoardClipping = true;
            opts.horizontalScale = IMAGE_SCALE;
            opts.verticalScale = IMAGE_SCALE;
            var name = assetFileName('raster', exportSeq, 'png');
            var f = new File(ASSETS + '/' + name);
            tmp.exportFile(f, ExportType.PNG24, opts);
            if (!f.exists || f.length <= 0) { res.error = 'export produced no file'; }
            else {
                res.asset = 'Assets/' + name;
                res.pixelWidth = Math.round(w * IMAGE_SCALE / 100);
                res.pixelHeight = Math.round(h * IMAGE_SCALE / 100);
                res.scale = IMAGE_SCALE;
                counters.exportedAssets++;
            }
        } catch (e) {
            res.error = String(e) + ' line ' + e.line;
        } finally {
            if (tmp) { try { tmp.close(SaveOptions.DONOTSAVECHANGES); } catch (e2) {} }
        }
        return res;
    }

    /* ---------- item walker ---------- */
    function walkContainer(container, layerIndex, pathPrefix, out) {
        var items = safe(function () { return container.pageItems; }, []);
        var count = safe(function () { return items.length; }, 0), i;
        for (i = 0; i < count; i++) {
            var item = items[i];
            var id = pathPrefix + '-' + i;
            try {
                var rec = extractItem(item, layerIndex, id, i);
                if (rec) { out.push(rec); }
            } catch (e) {
                fail('ITEM_EXTRACTION_FAILED', 'Item ' + id + ' could not be extracted: ' + String(e), id);
            }
        }
    }

    function extractItem(item, layerIndex, id, index) {
        var type = safe(function () { return String(item.typename); }, '');
        counters.items++;
        var rec = {
            id: id,
            index: index,
            name: safe(function () { return String(item.name); }, ''),
            bounds: boundsOf(item),
            hidden: safe(function () { return !!item.hidden; }, false),
            locked: safe(function () { return !!item.locked; }, false),
            opacity: safe(function () { return num(item.opacity, 100); }, 100),
            blendMode: enumName(safe(function () { return item.blendingMode; }, 'NORMAL'))
        };

        if (type === 'TextFrame') {
            counters.texts++;
            rec = mergeText(rec, extractTextFrame(item, id, 20000));
            if (rec.characters) { counters.characters += rec.characters; }
            return rec;
        }

        if (type === 'PathItem') {
            counters.paths++;
            rec.type = 'path';
            rec.note = safe(function () { return String(item.note); }, '');
            rec.matrix = matrixOf(item);
            rec.guides = safe(function () { return !!item.guides; }, false);
            rec.clipping = safe(function () { return !!item.clipping; }, false);
            rec.closed = safe(function () { return !!item.closed; }, false);
            rec.points = extractPoints(item, 0);
            var ap = pathAppearance(item);
            var k; for (k in ap) { if (ap.hasOwnProperty(k)) { rec[k] = ap[k]; } }
            return rec;
        }

        if (type === 'CompoundPathItem') {
            counters.compoundPaths++;
            rec.type = 'compoundPath';
            rec.subPaths = [];
            var subItems = safe(function () { return item.pathItems; }, []);
            var si;
            for (si = 0; si < subItems.length; si++) {
                var sub = subItems[si];
                rec.subPaths.push({
                    index: si,
                    closed: safe(function () { return !!sub.closed; }, true),
                    points: extractPoints(sub, 0),
                    evenodd: safe(function () { return !!sub.evenodd; }, false)
                });
            }
            if (subItems.length > 0) {
                var cap = pathAppearance(subItems[0]);
                var k2; for (k2 in cap) { if (cap.hasOwnProperty(k2)) { rec[k2] = cap[k2]; } }
            } else {
                rec.filled = false; rec.stroked = false; rec.fill = { type: 'none' }; rec.stroke = { type: 'none' };
            }
            rec.opacity = safe(function () { return num(subItems[0].opacity, rec.opacity); }, rec.opacity);
            rec.matrix = matrixOf(subItems[0] || item);
            return rec;
        }

        if (type === 'GroupItem') {
            counters.groups++;
            rec.type = 'group';
            rec.clipped = safe(function () { return !!item.clipped; }, false);
            rec.children = [];
            walkContainer(item, layerIndex, id, rec.children);
            return rec;
        }

        if (type === 'RasterItem') {
            counters.rasters++;
            rec.type = 'raster';
            rec.embedded = safe(function () { return !!item.embedded; }, true);
            rec.imageColorSpace = enumName(safe(function () { return item.imageColorSpace; }, ''));
            rec.bitsPerChannel = safe(function () { return num(item.bitsPerChannel, null); }, null);
            rec.channels = safe(function () { return num(item.channels, null); }, null);
            rec.pixelWidth = safe(function () { return num(item.width, null); }, null);
            rec.pixelHeight = safe(function () { return num(item.height, null); }, null);
            rec.matrix = matrixOf(item);
            var ex = exportRaster(item, id, counters.rasters);
            rec.asset = ex.asset; rec.assetError = ex.error; rec.assetScale = ex.scale || null;
            if (!ex.asset) {
                warn('RASTER_EXPORT_FAILED', 'Embedded image ' + id + ' could not be exported: ' + (ex.error || 'unknown error'), id);
            }
            return rec;
        }

        if (type === 'PlacedItem') {
            counters.placed++;
            rec.type = 'placed';
            rec.embedded = safe(function () { return !!item.embedded; }, false);
            rec.file = safe(function () { return item.file ? String(item.file.fsName) : null; }, null);
            rec.fileExists = safe(function () { return item.file ? !!item.file.exists : false; }, false);
            rec.pixelWidth = safe(function () { return num(item.width, null); }, null);
            rec.pixelHeight = safe(function () { return num(item.height, null); }, null);
            rec.matrix = matrixOf(item);
            var srcFile = safe(function () { return item.file; }, null);
            if (rec.embedded || !srcFile || !rec.fileExists) {
                /* embedded or missing link: try visual fallback export */
                var ex2 = exportRaster(item, id, counters.rasters + 1);
                rec.asset = ex2.asset; rec.assetError = ex2.error; rec.assetScale = ex2.scale || null;
                if (!ex2.asset) { warn('IMAGE_EXPORT_FAILED', 'Linked/embedded image ' + id + ' could not be exported: ' + (ex2.error || 'unknown error'), id); }
            } else {
                var ext = 'bin';
                var fn = rec.file;
                var dot = fn.lastIndexOf('.');
                if (dot > fn.lastIndexOf('\\') && dot > fn.lastIndexOf('/')) { ext = fn.substring(dot + 1).toLowerCase(); }
                var name = assetFileName('linked', counters.placed, ext);
                var dst = new File(ASSETS + '/' + name);
                var copied = safe(function () { return srcFile.copy(dst.fsName); }, false);
                if (copied && dst.exists) {
                    rec.asset = 'Assets/' + name;
                    counters.exportedAssets++;
                } else {
                    rec.asset = null;
                    warn('LINK_COPY_FAILED', 'Linked image ' + id + ' (' + rec.file + ') could not be copied into the workspace.', id);
                }
            }
            return rec;
        }

        /* Everything else is recorded as unsupported but kept in paint order. */
        counters.unsupported++;
        rec.type = 'unsupported';
        rec.illustratorType = type;
        warn('UNSUPPORTED_OBJECT', 'Object ' + id + ' of type "' + type + '" is not editable; it is reported and skipped.', id);
        return rec;
    }

    function mergeText(base, text) {
        var k;
        for (k in text) { if (text.hasOwnProperty(k)) { base[k] = text[k]; } }
        return base;
    }

    /* ============================ main ============================ */
    var out = {
        schemaVersion: '1.0',
        generator: { application: 'AI2ID Studio', adapter: 'illustrator', adapterVersion: '1.0' },
        source: null,
        coordinateSystem: null,
        layers: [],
        summary: null,
        warnings: warnings,
        errors: errors,
        ok: false
    };

    var prevUI = app.userInteractionLevel;
    var prevCoord = null;
    var doc = null;
    try {
        app.userInteractionLevel = UserInteractionLevel.DONTDISPLAYALERTS;
        if (!SRC) { throw new Error('No source path supplied'); }
        var srcFile = File(SRC);
        if (!srcFile.exists) { throw new Error('Source file does not exist: ' + SRC); }

        doc = app.open(srcFile);
        out.generator.illustratorVersion = String(app.version);

        /* ---- document metadata ---- */
        var abs = doc.artboards;
        var artboards = [], i;
        for (i = 0; i < abs.length; i++) {
            var ab = abs[i];
            var r = ab.artboardRect;
            artboards.push({
                index: i, name: safe(function () { return String(ab.name); }, 'Artboard ' + (i + 1)),
                rect: [num(r[0], 0), num(r[1], 0), num(r[2], 0), num(r[3], 0)],
                width: num(r[2], 0) - num(r[0], 0),
                height: num(r[1], 0) - num(r[3], 0),
                rulerOrigin: safe(function () { return [num(ab.rulerOrigin[0], 0), num(ab.rulerOrigin[1], 0)]; }, null)
            });
        }
        var active = (ARTBOARD_INDEX >= 0 && ARTBOARD_INDEX < artboards.length) ? ARTBOARD_INDEX : 0;
        if (active !== ARTBOARD_INDEX) {
            warn('ARTBOARD_INDEX_RANGE', 'Requested artboard index ' + ARTBOARD_INDEX + ' is out of range; artboard 0 was used instead.', null);
        }
        for (i = 0; i < artboards.length; i++) { artboards[i].active = (i === active); }

        var docCS = enumName(safe(function () { return doc.documentColorSpace; }, ''));
        out.source = {
            path: SRC,
            name: safe(function () { return String(doc.name); }, srcFile.name),
            application: 'Adobe Illustrator',
            applicationVersion: String(app.version),
            documentColorSpace: docCS,
            rulerUnits: enumName(safe(function () { return doc.rulerUnits; }, '')),
            width: artboards[active].width,
            height: artboards[active].height,
            artboards: artboards,
            artboardCount: artboards.length,
            activeArtboard: active
        };
        out.coordinateSystem = {
            units: 'points',
            yAxis: 'up',
            artboardIndex: active,
            artboardRect: artboards[active].rect,
            documentWidth: artboards[active].width,
            documentHeight: artboards[active].height,
            note: 'Illustrator script coordinates are always points; Y increases upward. Artboard origin is artboardRect[0], artboardRect[1].'
        };

        /* ---- layers and items ---- */
        var layers = doc.layers;
        for (i = 0; i < layers.length; i++) {
            var L = layers[i];
            counters.layers++;
            var lrec = {
                index: i,
                name: safe(function () { return String(L.name); }, 'Layer ' + (i + 1)),
                visible: safe(function () { return !!L.visible; }, true),
                locked: safe(function () { return !!L.locked; }, false),
                printable: safe(function () { return !!L.printable; }, true),
                opacity: safe(function () { return num(L.opacity, 100); }, 100),
                blendMode: enumName(safe(function () { return L.blendingMode; }, 'NORMAL')),
                items: []
            };
            walkContainer(L, i, 'L' + i, lrec.items);
            out.layers.push(lrec);
        }

        out.summary = {
            layers: counters.layers,
            items: counters.items,
            textFrames: counters.texts,
            characters: counters.characters,
            paths: counters.paths,
            compoundPaths: counters.compoundPaths,
            groups: counters.groups,
            rasters: counters.rasters,
            placed: counters.placed,
            images: counters.rasters + counters.placed,
            unsupported: counters.unsupported,
            gradients: counters.gradients,
            spotColors: counters.spotColors,
            exportedAssets: counters.exportedAssets
        };
        out.ok = true;
    } catch (e) {
        out.ok = false;
        fail('EXTRACTION_FAILED', String(e) + (e.line ? ' (line ' + e.line + ')' : ''), null);
    } finally {
        if (doc) { try { doc.close(SaveOptions.DONOTSAVECHANGES); } catch (e2) {} }
        try { app.userInteractionLevel = prevUI; } catch (e3) {}
    }

    var f = new File(OUT);
    f.encoding = 'UTF-8';
    f.open('w');
    f.write(J(out));
    f.close();
    return 'AI2ID_EXTRACT_DONE ok=' + out.ok;
}());
