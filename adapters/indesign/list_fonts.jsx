/*
 * AI2ID Studio - list fonts installed for InDesign.
 * Writes { ok, fonts: [{name, family, style, postscript, status}] } to resultPath.
 */
(function () {
    var CFG = AI2ID_CFG || {};
    var OUT = String(CFG.resultPath || '');
    function safe(fn, fb) { try { var v = fn(); return v === undefined ? fb : v; } catch (e) { return fb; } }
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
    var out = { ok: false, fonts: [], count: 0, error: null };
    try {
        var fl = app.fonts, i;
        for (i = 0; i < fl.length; i++) {
            var f = fl[i];
            out.fonts.push({
                name: safe(function () { return String(f.name); }, ''),
                family: safe(function () { return String(f.fontFamily); }, ''),
                style: safe(function () { return String(f.fontStyleName); }, ''),
                postscript: safe(function () { return String(f.postscriptName); }, ''),
                status: safe(function () { return String(f.status); }, '')
            });
        }
        out.count = out.fonts.length;
        out.ok = true;
    } catch (e) { out.error = String(e); }
    var file = new File(OUT); file.encoding = 'UTF-8'; file.open('w'); file.write(J(out)); file.close();
    return 'AI2ID_FONTS_DONE ok=' + out.ok + ' count=' + out.count;
}());
