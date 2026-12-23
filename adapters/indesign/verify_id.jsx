/*
 * AI2ID Studio - InDesign verification adapter (ExtendScript / ES3)
 *
 * Opens the produced .indd read-only (never saves it), reads back what
 * InDesign actually stored, optionally exports a preview PNG, and writes a
 * JSON report for the Python validation layer.
 *
 * Inputs (AI2ID_CFG): inputPath, resultPath, previewPath (optional)
 */
(function () {
    var CFG = AI2ID_CFG || {};
    var INDD = String(CFG.inputPath || '');
    var OUT = String(CFG.resultPath || '');
    var PREVIEW = String(CFG.previewPath || '');
    var MAX_CHARS = 20000;

    function safe(fn, fb) { try { var v = fn(); return v === undefined ? fb : v; } catch (e) { return fb; } }
    function num(v, fb) { return (typeof v === 'number' && isFinite(v)) ? v : fb; }
    function maybeNum(v) { return (typeof v === 'number' && isFinite(v)) ? v : null; }
    function enumName(v) {
        var s = String(v === undefined || v === null ? '' : v);
        var dot = s.indexOf('.');
        return dot >= 0 ? s.substring(dot + 1) : s;
    }

    /* ---------- JSON serializer ---------- */
    function q(s) {
        var o = '"', j, c, n; s = String(s);
        for (j = 0; j < s.length; j++) {
            c = s.charAt(j); n = s.charCodeAt(j);
            if (c === '"') o += '\\"'; else if (c === '\\') o += '\\\\'; else if (c === '\n') o += '\\n';
            else if (c === '\r') o += '\\r'; else if (c === '\t') o += '\\t';
            else if (n < 32) o += '\\u' + ('0000' + n.toString(16)).slice(-4); else o += c;
        }
        return o + '"';
    }
    function J(o) {
        if (o === null || o === undefined) return 'null';
        var t = typeof o, j, k, a = [];
        if (t === 'string') return q(o);
        if (t === 'number') return isFinite(o) ? String(o) : 'null';
        if (t === 'boolean') return o ? 'true' : 'false';
        if (o instanceof Array) { for (j = 0; j < o.length; j++) a.push(J(o[j])); return '[' + a.join(',') + ']'; }
        for (k in o) if (o.hasOwnProperty(k)) a.push(q(k) + ':' + J(o[k]));
        return '{' + a.join(',') + '}';
    }

    function arrNumbers(v) {
        var out = [], i;
        if (v === null || v === undefined) { return out; }
        if (typeof v === 'number') { return [v]; }
        if (v.length === undefined) { return out; }
        for (i = 0; i < v.length; i++) { out.push(num(v[i], 0)); }
        return out;
    }

    function colorDesc(c) {
        if (!c) { return { type: 'none' }; }
        /* InDesign DOM has no useful .typename: process and spot colors both
           come back as Color objects, distinguished by model/space. */
        var ctor = safe(function () { return String(c.constructor.name); }, '');
        if (ctor === 'Swatch' || ctor === 'NoColor') { return { type: 'none' }; }
        if (ctor === 'Gradient' || ctor === 'GradientColor') {
            return { type: 'gradient', name: safe(function () { return String(c.name); }, '') };
        }
        var model = enumName(safe(function () { return c.model; }, ''));
        var space = enumName(safe(function () { return c.space; }, ''));
        var values = safe(function () { return arrNumbers(c.colorValue); }, []);
        var nm = safe(function () { return String(c.name); }, '');
        if (model === 'SPOT') { return { type: 'spot', name: nm, space: space, values: values }; }
        if (space === 'CMYK') { return { type: 'cmyk', values: values, swatch: nm }; }
        if (space === 'RGB') { return { type: 'rgb', values: values, swatch: nm }; }
        return { type: 'other', model: model, space: space, values: values, swatch: nm, ctor: ctor };
    }

    var out = {
        ok: false, error: null,
        document: null, layers: [], links: [], documentFonts: [], textFrames: [],
        stats: {}, preview: null, warnings: [], errors: []
    };
    function warn(code, message, itemId) {
        out.warnings.push({ code: String(code), message: String(message), itemId: itemId ? String(itemId) : null });
    }

    function charAttrs(ch) {
        var font = safe(function () { return ch.appliedFont; }, null);
        var a = {};
        a.font = font ? safe(function () { return String(font.postscriptName); }, '') : '';
        a.fontName = font ? safe(function () { return String(font.name); }, '') : '';
        a.size = maybeNum(safe(function () { return ch.pointSize; }, null));
        a.leading = maybeNum(safe(function () { return ch.leading; }, null));
        a.tracking = maybeNum(safe(function () { return ch.tracking; }, null));
        a.kerning = maybeNum(safe(function () { return ch.kerningValue; }, null));
        a.fill = colorDesc(safe(function () { return ch.fillColor; }, null));
        a.fillTint = maybeNum(safe(function () { return ch.fillTint; }, null));
        a.stroke = colorDesc(safe(function () { return ch.strokeColor; }, null));
        a.strokeWeight = maybeNum(safe(function () { return ch.strokeWeight; }, null));
        a.strokeTint = maybeNum(safe(function () { return ch.strokeTint; }, null));
        a.baselineShift = maybeNum(safe(function () { return ch.baselineShift; }, null));
        a.horizontalScale = maybeNum(safe(function () { return ch.horizontalScale; }, null));
        a.verticalScale = maybeNum(safe(function () { return ch.verticalScale; }, null));
        a.underline = safe(function () { return !!ch.underline; }, false);
        a.strikeThru = safe(function () { return !!ch.strikeThru; }, false);
        a.noBreak = safe(function () { return !!ch.noBreak; }, false);
        a.ligatures = safe(function () { return !!ch.ligatures; }, true);
        a.capitalization = enumName(safe(function () { return ch.capitalization; }, ''));
        a.digitsType = enumName(safe(function () { return ch.digitsType; }, ''));
        a.characterDirection = enumName(safe(function () { return ch.characterDirection; }, ''));
        a.characterRotation = maybeNum(safe(function () { return ch.characterRotation; }, null));
        return a;
    }

    function charSig(a) {
        /* Formatting identity; kerningValue excluded because it reads back as
           auto/mixed in many cases and is not a visible code-point property. */
        return J([a.font, a.size, a.leading, a.tracking, a.fill, a.stroke, a.strokeWeight,
            a.baselineShift, a.horizontalScale, a.verticalScale, a.capitalization, a.digitsType,
            a.characterDirection, a.characterRotation, a.underline, a.strikeThru, a.noBreak, a.ligatures]);
    }

    function readParagraph(p) {
        return {
            text: safe(function () { return String(p.contents); }, ''),
            direction: enumName(safe(function () { return p.paragraphDirection; }, '')),
            justification: enumName(safe(function () { return p.justification; }, '')),
            composer: safe(function () { return String(p.composer); }, ''),
            pointSize: maybeNum(safe(function () { return p.pointSize; }, null)),
            leading: maybeNum(safe(function () { return p.leading; }, null)),
            autoLeading: maybeNum(safe(function () { return p.autoLeading; }, null)),
            leftIndent: maybeNum(safe(function () { return p.leftIndent; }, null)),
            rightIndent: maybeNum(safe(function () { return p.rightIndent; }, null)),
            firstLineIndent: maybeNum(safe(function () { return p.firstLineIndent; }, null)),
            spaceBefore: maybeNum(safe(function () { return p.spaceBefore; }, null)),
            spaceAfter: maybeNum(safe(function () { return p.spaceAfter; }, null)),
            hyphenation: safe(function () { return !!p.hyphenation; }, false)
        };
    }

    function readTextFrame(tf, index) {
        var story = safe(function () { return tf.parentStory; }, null);
        if (!story) { return null; }
        var rec = {};
        rec.index = index;
        rec.id = safe(function () { return num(tf.id, null); }, null);
        rec.label = safe(function () { return String(tf.label); }, '');
        rec.contents = safe(function () { return String(tf.contents); }, '');
        rec.storyContents = safe(function () { return String(story.contents); }, '');
        rec.characters = safe(function () { return num(story.characters.length, 0); }, 0);
        rec.overflows = safe(function () { return !!tf.overflows; }, false);
        rec.geometricBounds = safe(function () { return arrNumbers(tf.geometricBounds); }, []);
        rec.rotationAngle = maybeNum(safe(function () { return tf.rotationAngle; }, null));
        rec.layer = safe(function () { return String(tf.itemLayer.name); }, '');
        rec.storyDirection = enumName(safe(function () { return story.storyPreferences.storyDirection; }, ''));
        rec.frame = {
            firstBaselineOffset: enumName(safe(function () { return tf.textFramePreferences.firstBaselineOffset; }, '')),
            minimumFirstBaselineOffset: maybeNum(safe(function () { return tf.textFramePreferences.minimumFirstBaselineOffset; }, null)),
            autoSizingType: enumName(safe(function () { return tf.textFramePreferences.autoSizingType; }, '')),
            verticalJustification: enumName(safe(function () { return tf.textFramePreferences.verticalJustification; }, '')),
            insetSpacing: safe(function () { return arrNumbers(tf.textFramePreferences.insetSpacing); }, []),
            ignoreWrap: safe(function () { return !!tf.textFramePreferences.ignoreWrap; }, false)
        };
        rec.lineCount = safe(function () { return num(tf.lines.length, 0); }, 0);
        rec.firstLineBaseline = safe(function () { return num(tf.lines[0].baseline, null); }, null);
        rec.firstLineAscent = safe(function () { return num(tf.lines[0].ascent, null); }, null);
        rec.firstLineDescent = safe(function () { return num(tf.lines[0].descent, null); }, null);

        /* paragraphs */
        rec.paragraphs = [];
        var paras = safe(function () { return story.paragraphs; }, []);
        var pcount = safe(function () { return num(paras.length, 0); }, 0), pi;
        for (pi = 0; pi < pcount; pi++) {
            rec.paragraphs.push(safe(function () { return readParagraph(paras[pi]); }, {}));
        }

        /* character runs (merged by complete formatting signature) */
        rec.runs = [];
        var storyText = rec.storyContents;
        var chars = safe(function () { return story.characters; }, null);
        var total = chars ? rec.characters : 0;
        var scanLen = Math.min(total, MAX_CHARS);
        if (total > MAX_CHARS) {
            rec.runsTruncated = true;
            warn('VERIFY_RUN_LIMIT', 'Text frame ' + rec.label + ' has ' + total + ' characters; formatting was verified for the first ' + MAX_CHARS + ' characters only.', rec.label);
        }
        var prevSig = null, prevStart = 0, prevAttr = null, ci;
        for (ci = 0; ci < scanLen; ci++) {
            var ch = safe(function () { return chars[ci]; }, null);
            if (!ch) { continue; }
            var attrs = charAttrs(ch);
            var sig = charSig(attrs);
            if (prevSig === null) {
                prevSig = sig; prevStart = ci; prevAttr = attrs;
            } else if (sig !== prevSig) {
                rec.runs.push({ start: prevStart, end: ci - 1, text: storyText.substring(prevStart, ci), attributes: prevAttr });
                prevSig = sig; prevStart = ci; prevAttr = attrs;
            }
        }
        if (prevSig !== null) {
            var runEnd = scanLen - 1;
            if (scanLen < total) {
                rec.runs.push({ start: prevStart, end: total - 1, text: storyText.substring(prevStart), attributes: prevAttr, truncated: true });
            } else {
                rec.runs.push({ start: prevStart, end: runEnd, text: storyText.substring(prevStart, prevStart === runEnd ? prevStart + 1 : scanLen), attributes: prevAttr });
            }
        }
        return rec;
    }

    var doc = null;
    var prevInteraction = null, prevRedraw = null;
    try {
        prevInteraction = safe(function () { return app.scriptPreferences.userInteractionLevel; }, null);
        prevRedraw = safe(function () { return app.scriptPreferences.enableRedraw; }, null);
        safe(function () { app.scriptPreferences.userInteractionLevel = UserInteractionLevels.NEVER_INTERACT; });
        safe(function () { app.scriptPreferences.enableRedraw = false; });

        var inFile = new File(INDD);
        if (!inFile.exists) { throw new Error('Document does not exist: ' + INDD); }
        doc = app.open(inFile, false);
        if (!doc) { throw new Error('InDesign could not open ' + INDD); }

        out.document = {
            name: safe(function () { return String(doc.name); }, ''),
            pages: safe(function () { return num(doc.pages.length, 0); }, 0),
            pageWidth: safe(function () { return num(doc.documentPreferences.pageWidth, 0); }, 0),
            pageHeight: safe(function () { return num(doc.documentPreferences.pageHeight, 0); }, 0),
            facingPages: safe(function () { return !!doc.documentPreferences.facingPages; }, false),
            pageBounds: safe(function () { return arrNumbers(doc.pages[0].bounds); }, [])
        };

        /* layers */
        var layers = doc.layers, li;
        for (li = 0; li < layers.length; li++) {
            var L = layers[li];
            out.layers.push({
                name: safe(function () { return String(L.name); }, ''),
                visible: safe(function () { return !!L.visible; }, true),
                locked: safe(function () { return !!L.locked; }, false),
                printable: safe(function () { return !!L.printable; }, true),
                opacity: safe(function () { return num(L.opacity, 100); }, 100)
            });
        }

        /* links */
        var links = safe(function () { return doc.links; }, []);
        var lcount = safe(function () { return num(links.length, 0); }, 0), ki;
        for (ki = 0; ki < lcount; ki++) {
            var lk = links[ki];
            out.links.push({
                name: safe(function () { return String(lk.name); }, ''),
                filePath: safe(function () { return String(lk.filePath); }, ''),
                status: enumName(safe(function () { return lk.status; }, '')),
                linkType: safe(function () { return String(lk.linkType); }, '')
            });
        }

        /* fonts used by the document */
        var df = safe(function () { return doc.fonts; }, []);
        var dfcount = safe(function () { return num(df.length, 0); }, 0), fi;
        for (fi = 0; fi < dfcount; fi++) {
            var f = df[fi];
            out.documentFonts.push({
                name: safe(function () { return String(f.name); }, ''),
                postscript: safe(function () { return String(f.postscriptName); }, ''),
                status: safe(function () { return String(f.status); }, '')
            });
        }

        /* page item type breakdown + every text frame. doc.textFrames omits
           text frames nested inside groups, so allPageItems is authoritative. */
        var counts = {};
        var all = safe(function () { return doc.allPageItems; }, []);
        var acount = safe(function () { return num(all.length, 0); }, 0), ai;
        var tfIndex = 0;
        for (ai = 0; ai < acount; ai++) {
            var tn = String(safe(function () { return all[ai].constructor.name; }, 'unknown'));
            counts[tn] = (counts[tn] || 0) + 1;
            if (tn === 'TextFrame') {
                var rec = safe(function () { return readTextFrame(all[ai], tfIndex); }, null);
                if (rec) { out.textFrames.push(rec); tfIndex++; }
            }
        }
        counts.total = acount;
        out.stats = counts;

        /* optional preview export */
        if (PREVIEW) {
            try {
                var pp = app.pngExportPreferences;
                pp.pngExportRange = PNGExportRangeEnum.EXPORT_RANGE;
                pp.pageString = '1';
                pp.exportResolution = 96;
                pp.pngColorSpace = PNGColorSpaceEnum.RGB;
                pp.pngQuality = PNGQualityEnum.HIGH;
                pp.transparentBackground = false;
                pp.antiAlias = true;
                pp.exportingSpread = false;
                doc.exportFile(ExportFormat.PNG_FORMAT, new File(PREVIEW), false);
                var pf = new File(PREVIEW);
                out.preview = { path: PREVIEW, exists: pf.exists, size: pf.exists ? pf.length : 0 };
            } catch (pe) {
                out.preview = { path: PREVIEW, exists: false, error: String(pe) + (pe.line ? ' line ' + pe.line : '') };
            }
        }

        out.ok = true;
    } catch (e) {
        out.error = String(e) + (e.line ? ' line ' + e.line : '');
    } finally {
        if (doc) {
            try { doc.close(SaveOptions.NO); } catch (ce) {}
            doc = null;
        }
        if (prevInteraction !== null && prevInteraction !== undefined) { safe(function () { app.scriptPreferences.userInteractionLevel = prevInteraction; }); }
        if (prevRedraw !== null && prevRedraw !== undefined) { safe(function () { app.scriptPreferences.enableRedraw = prevRedraw; }); }
    }

    try {
        var of = new File(OUT);
        of.encoding = 'UTF-8';
        of.open('w');
        of.write(J(out));
        of.close();
    } catch (we) { /* nothing else we can do */ }
    return 'AI2ID_VERIFY_DONE ok=' + out.ok;
}());
