#!/usr/bin/env python3
"""Genera tools/native/classes4.dex: la MainActivity del APK + la puente nativa GaxNative.

Por que existe: el APK es Capacitor sin plugins, y un WebView solo no puede guardar archivos en el celular
(no hay DownloadListener, ni navigator.share con archivos). GaxNative le da a la pantalla (JS) dos cosas:

    GaxNative.saveFile(nombre, texto)  -> "OK" o el texto del error. Guarda en Descargas (MediaStore, Android 10+,
                                          no pide ningun permiso).
    GaxNative.openWireGuard()          -> true si pudo abrir la app WireGuard.

No hay javac/d8 en todos lados, asi que este script arma el dex a mano (formato DEX 035).
Uso:  python tools/native/make_native_dex.py            (escribe tools/native/classes4.dex)
      python tools/native/check_dex.py tools/native/classes4.dex   (revisa que el dex este bien formado)

Equivalente en Java (lo que hace el bytecode de abajo):

    public class MainActivity extends BridgeActivity {
        @Override protected void onCreate(Bundle b) {
            super.onCreate(b);
            try { GaxNative.install(this); } catch (Throwable t) { }   // si algo falla, la app abre igual
        }
    }
    public class GaxNative {
        private final Activity a;
        GaxNative(Activity a) { this.a = a; }
        public static void install(BridgeActivity act) {
            act.getBridge().getWebView().addJavascriptInterface(new GaxNative(act), "GaxNative");
        }
        @JavascriptInterface public String saveFile(String name, String text) {
            try {
                ContentResolver r = a.getContentResolver();
                ContentValues v = new ContentValues();
                v.put("_display_name", name); v.put("mime_type", "application/octet-stream"); v.put("relative_path", "Download");
                Uri u = r.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
                OutputStream o = r.openOutputStream(u);
                o.write(text.getBytes("UTF-8")); o.close();
                return "OK";
            } catch (Throwable t) { return t.toString(); }
        }
        @JavascriptInterface public boolean openWireGuard() {
            try {
                Intent i = new Intent("android.intent.action.MAIN");
                i.addCategory("android.intent.category.LAUNCHER");
                i.setClassName("com.wireguard.android", "com.wireguard.android.activity.MainActivity");
                a.startActivity(i); return true;
            } catch (Throwable t) { return false; }
        }
    }
"""
import hashlib, os, struct, sys, zlib

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "classes4.dex")

# ----------------------------------------------------------------------------- tipos de ayuda
ACT = "Landroid/app/Activity;"
BRACT = "Lcom/getcapacitor/BridgeActivity;"
BRIDGE = "Lcom/getcapacitor/Bridge;"
MAIN = "Lcom/gax/panel/MainActivity;"
GAX = "Lcom/gax/panel/GaxNative;"
OBJ = "Ljava/lang/Object;"
STR = "Ljava/lang/String;"
THR = "Ljava/lang/Throwable;"
BUNDLE = "Landroid/os/Bundle;"
WEBVIEW = "Landroid/webkit/WebView;"
CR = "Landroid/content/ContentResolver;"
CV = "Landroid/content/ContentValues;"
URI = "Landroid/net/Uri;"
OS = "Ljava/io/OutputStream;"
INTENT = "Landroid/content/Intent;"
PROC = "Landroid/os/Process;"
JSI = "Landroid/webkit/JavascriptInterface;"
DOWNLOADS = "Landroid/provider/MediaStore$Downloads;"


def M(cls, name, ret, params=()):
    return ("m", cls, name, ret, tuple(params))


def F(cls, name, typ):
    return ("f", cls, name, typ)


# ----------------------------------------------------------------------------- bytecode (Dalvik) de cada metodo
PUBLIC, PRIVATE, PROTECTED, STATIC, FINAL, CONSTRUCTOR = 1, 2, 4, 8, 0x10, 0x10000

# GaxNative.<init>(Activity)            v0 = this, v1 = act
INIT_GAX = dict(
    name="<init>", ret="V", params=[ACT], flags=PUBLIC | CONSTRUCTOR, regs=2, ins=2, outs=1,
    code=[
        ("invoke-direct", (0,), M(OBJ, "<init>", "V")),
        ("iput-object", 1, 0, F(GAX, "a", ACT)),
        ("return-void",),
    ])

# GaxNative.install(BridgeActivity)     v0..v2 locales, v3 = act
INSTALL = dict(
    name="install", ret="V", params=[BRACT], flags=PUBLIC | STATIC, regs=4, ins=1, outs=3,
    code=[
        ("invoke-virtual", (3,), M(BRACT, "getBridge", BRIDGE)),
        ("move-result-object", 0),
        ("invoke-virtual", (0,), M(BRIDGE, "getWebView", WEBVIEW)),
        ("move-result-object", 0),
        ("new-instance", 1, GAX),
        ("invoke-direct", (1, 3), M(GAX, "<init>", "V", [ACT])),
        ("const-string", 2, "GaxNative"),
        ("invoke-virtual", (0, 1, 2), M(WEBVIEW, "addJavascriptInterface", "V", [OBJ, STR])),
        ("return-void",),
    ])

# String saveFile(String name, String text)   v0..v4 locales, v5 = this, v6 = name, v7 = text
SAVE = dict(
    name="saveFile", ret=STR, params=[STR, STR], flags=PUBLIC, regs=8, ins=3, outs=3, annotated=True,
    try_=("t0", "t1", "h", THR),
    code=[
        ("label", "t0"),
        ("iget-object", 0, 5, F(GAX, "a", ACT)),
        ("invoke-virtual", (0,), M(ACT, "getContentResolver", CR)),
        ("move-result-object", 0),                                   # v0 = ContentResolver
        ("new-instance", 1, CV),
        ("invoke-direct", (1,), M(CV, "<init>", "V")),               # v1 = ContentValues
        ("const-string", 2, "_display_name"),
        ("invoke-virtual", (1, 2, 6), M(CV, "put", "V", [STR, STR])),
        ("const-string", 2, "mime_type"),
        ("const-string", 3, "application/octet-stream"),
        ("invoke-virtual", (1, 2, 3), M(CV, "put", "V", [STR, STR])),
        ("const-string", 2, "relative_path"),
        ("const-string", 3, "Download"),
        ("invoke-virtual", (1, 2, 3), M(CV, "put", "V", [STR, STR])),
        ("sget-object", 2, F(DOWNLOADS, "EXTERNAL_CONTENT_URI", URI)),
        ("invoke-virtual", (0, 2, 1), M(CR, "insert", URI, [URI, CV])),
        ("move-result-object", 2),                                   # v2 = Uri nueva
        ("invoke-virtual", (0, 2), M(CR, "openOutputStream", OS, [URI])),
        ("move-result-object", 3),                                   # v3 = OutputStream
        ("const-string", 4, "UTF-8"),
        ("invoke-virtual", (7, 4), M(STR, "getBytes", "[B", [STR])),
        ("move-result-object", 4),
        ("invoke-virtual", (3, 4), M(OS, "write", "V", ["[B"])),
        ("invoke-virtual", (3,), M(OS, "close", "V")),
        ("const-string", 0, "OK"),
        ("label", "t1"),
        ("return-object", 0),
        ("label", "h"),
        ("move-exception", 0),
        ("invoke-virtual", (0,), M(THR, "toString", STR)),
        ("move-result-object", 0),
        ("return-object", 0),
    ])

# boolean openWireGuard()                     v0..v2 locales, v3 = this
# (v63) Ademas de setPackage se pone el componente EXPLICITO com.wireguard.android/.activity.MainActivity: en Android 11+
# (visibilidad de paquetes) un intent implicito hacia otra app que no esta en <queries> falla; uno con componente explicito no.
OPENWG = dict(
    name="openWireGuard", ret="Z", params=[], flags=PUBLIC, regs=4, ins=1, outs=3, annotated=True,
    try_=("t0", "t1", "h", THR),
    code=[
        ("label", "t0"),
        ("new-instance", 0, INTENT),
        ("const-string", 1, "android.intent.action.MAIN"),
        ("invoke-direct", (0, 1), M(INTENT, "<init>", "V", [STR])),
        ("const-string", 1, "android.intent.category.LAUNCHER"),
        ("invoke-virtual", (0, 1), M(INTENT, "addCategory", INTENT, [STR])),
        ("const-string", 1, "com.wireguard.android"),
        ("const-string", 2, "com.wireguard.android.activity.MainActivity"),
        ("invoke-virtual", (0, 1, 2), M(INTENT, "setClassName", INTENT, [STR, STR])),
        ("iget-object", 1, 3, F(GAX, "a", ACT)),
        ("invoke-virtual", (1, 0), M(ACT, "startActivity", "V", [INTENT])),
        ("const/4", 0, 1),
        ("label", "t1"),
        ("return", 0),
        ("label", "h"),
        ("move-exception", 0),
        ("const/4", 0, 0),
        ("return", 0),
    ])

# MainActivity.<init>()                       v0 = this
INIT_MAIN = dict(
    name="<init>", ret="V", params=[], flags=PUBLIC | CONSTRUCTOR, regs=1, ins=1, outs=1,
    code=[
        ("invoke-direct", (0,), M(BRACT, "<init>", "V")),
        ("return-void",),
    ])

# void onCreate(Bundle)                       v0 local, v1 = this, v2 = savedInstanceState
ONCREATE = dict(
    name="onCreate", ret="V", params=[BUNDLE], flags=PROTECTED, regs=3, ins=2, outs=2,
    try_=("t0", "t1", "h", THR),
    code=[
        ("invoke-super", (1, 2), M(BRACT, "onCreate", "V", [BUNDLE])),
        ("label", "t0"),
        ("invoke-static", (1,), M(GAX, "install", "V", [BRACT])),
        ("label", "t1"),
        ("return-void",),
        ("label", "h"),
        ("move-exception", 0),
        ("return-void",),
    ])

# void finish()   (v73) cierra el proceso al salir para que la app se cierre al instante: v0 local, v1 = this
FINISH = dict(
    name="finish", ret="V", params=[], flags=PUBLIC, regs=2, ins=1, outs=1,
    code=[
        ("invoke-super", (1,), M(BRACT, "finish", "V")),
        ("invoke-static", (), M(PROC, "myPid", "I")),
        ("move-result", 0),
        ("invoke-static", (0,), M(PROC, "killProcess", "V", ["I"])),
        ("return-void",),
    ])

CLASSES = [
    dict(name=MAIN, sup=BRACT, flags=PUBLIC, fields=[], methods=[INIT_MAIN, ONCREATE, FINISH]),
    dict(name=GAX, sup=OBJ, flags=PUBLIC | FINAL,
         fields=[("a", ACT, PRIVATE | FINAL)], methods=[INIT_GAX, INSTALL, SAVE, OPENWG]),
]

OPC = {  # opcode, formato
    "invoke-virtual": 0x6E, "invoke-super": 0x6F, "invoke-direct": 0x70, "invoke-static": 0x71,
    "const-string": 0x1A, "new-instance": 0x22, "sget-object": 0x62, "iget-object": 0x54, "iput-object": 0x5B,
    "move-result-object": 0x0C, "move-exception": 0x0D, "return-object": 0x11, "return": 0x0F,
    "return-void": 0x0E, "const/4": 0x12, "move-result": 0x0A,
}


# ----------------------------------------------------------------------------- utilidades del formato
def uleb(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def sleb(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if (n == 0 and not b & 0x40) or (n == -1 and b & 0x40):
            out.append(b)
            return bytes(out)
        out.append(b | 0x80)


def shorty(t):
    return "L" if t[0] in "L[" else t


def build():
    # ---- 1) juntar todo lo que se referencia
    strings, types, protos, fields, methods = set(), set(), set(), set(), set()

    def T(t):
        types.add(t)
        strings.add(t)

    def P(ret, params):
        T(ret)
        for p in params:
            T(p)
        strings.add(shorty(ret) + "".join(shorty(p) for p in params))
        protos.add((ret, tuple(params)))

    def MR(m):
        _, cls, name, ret, params = m
        T(cls)
        strings.add(name)
        P(ret, params)
        methods.add((cls, name, ret, tuple(params)))

    def FR(f):
        _, cls, name, typ = f
        T(cls)
        T(typ)
        strings.add(name)
        fields.add((cls, name, typ))

    for c in CLASSES:
        T(c["name"])
        T(c["sup"])
        for fname, ftyp, _ in c["fields"]:
            FR(F(c["name"], fname, ftyp))
        for m in c["methods"]:
            MR(M(c["name"], m["name"], m["ret"], m["params"]))
            if m.get("try_"):
                T(m["try_"][3])
            if m.get("annotated"):
                T(JSI)
            for ins in m["code"]:
                for a in ins[1:]:
                    if isinstance(a, tuple) and a and a[0] == "m":
                        MR(a)
                    elif isinstance(a, tuple) and a and a[0] == "f":
                        FR(a)
                if ins[0] == "const-string":
                    strings.add(ins[2])
                if ins[0] == "new-instance":
                    T(ins[2])

    # ---- 2) ordenar y numerar (el formato exige estos ordenes)
    S = sorted(strings)
    sidx = {s: i for i, s in enumerate(S)}
    TY = sorted(types, key=lambda t: sidx[t])
    tidx = {t: i for i, t in enumerate(TY)}
    PR = sorted(protos, key=lambda p: (tidx[p[0]], [tidx[x] for x in p[1]]))
    pidx = {p: i for i, p in enumerate(PR)}
    FL = sorted(fields, key=lambda f: (tidx[f[0]], sidx[f[1]], tidx[f[2]]))
    fidx = {f: i for i, f in enumerate(FL)}
    MT = sorted(methods, key=lambda m: (tidx[m[0]], sidx[m[1]], pidx[(m[2], m[3])]))
    midx = {m: i for i, m in enumerate(MT)}

    def mref(m):
        return midx[(m[1], m[2], m[3], tuple(m[4]))]

    def fref(f):
        return fidx[(f[1], f[2], f[3])]

    # ---- 3) ensamblar el codigo de cada metodo
    def assemble(m):
        units, labels = [], {}
        for ins in m["code"]:
            op = ins[0]
            if op == "label":
                labels[ins[1]] = len(units)
                continue
            o = OPC[op]
            if op.startswith("invoke-"):
                regs, ref = ins[1], mref(ins[2])
                assert len(regs) <= 4 and all(r < 16 for r in regs)
                r = list(regs) + [0] * (4 - len(regs))
                units += [(len(regs) << 12) | o, ref, (r[3] << 12) | (r[2] << 8) | (r[1] << 4) | r[0]]
            elif op == "const-string":
                units += [(ins[1] << 8) | o, sidx[ins[2]]]
            elif op == "new-instance":
                units += [(ins[1] << 8) | o, tidx[ins[2]]]
            elif op == "sget-object":
                units += [(ins[1] << 8) | o, fref(ins[2])]
            elif op in ("iget-object", "iput-object"):
                a, b = ins[1], ins[2]
                assert a < 16 and b < 16
                units += [(b << 12) | (a << 8) | o, fref(ins[3])]
            elif op in ("move-result", "move-result-object", "move-exception", "return-object", "return"):
                units += [(ins[1] << 8) | o]
            elif op == "return-void":
                units += [o]
            elif op == "const/4":
                assert -8 <= ins[2] <= 7
                units += [((ins[2] & 0xF) << 12) | (ins[1] << 8) | o]
            else:
                raise SystemExit("opcode sin soporte: " + op)
        return units, labels

    # ---- 4) disposicion del archivo
    n_s, n_t, n_p, n_f, n_m, n_c = len(S), len(TY), len(PR), len(FL), len(MT), len(CLASSES)
    off_s = 0x70
    off_t = off_s + 4 * n_s
    off_p = off_t + 4 * n_t
    off_f = off_p + 12 * n_p
    off_m = off_f + 8 * n_f
    off_c = off_m + 8 * n_m
    data_off = off_c + 32 * n_c
    data = bytearray()

    def pos():
        return data_off + len(data)

    def align(n):
        while pos() % n:
            data.append(0)

    section = {}  # tipo -> [offset, cantidad]

    def note(t, off):
        e = section.setdefault(t, [off, 0])
        e[1] += 1

    # string_data_item
    s_offs = []
    for s in S:
        assert all(0 < ord(ch) < 0x80 for ch in s), "solo ASCII"
        s_offs.append(pos())
        note(0x2002, pos())
        data += uleb(len(s)) + s.encode("ascii") + b"\0"

    # type_list (sin repetir)
    tl_off, tl_cache = {}, {}
    for pr in PR:
        if not pr[1] or pr[1] in tl_cache:
            continue
        align(4)
        tl_cache[pr[1]] = pos()
        note(0x1001, pos())
        data += struct.pack("<I", len(pr[1])) + b"".join(struct.pack("<H", tidx[t]) for t in pr[1])

    # code_item
    code_off = {}
    for c in CLASSES:
        for m in c["methods"]:
            units, labels = assemble(m)
            m["_units"], m["_labels"] = units, labels
            align(4)
            code_off[(c["name"], m["name"], tuple(m["params"]), m["ret"])] = pos()
            note(0x2001, pos())
            t = m.get("try_")
            blob = struct.pack("<HHHHII", m["regs"], m["ins"], m["outs"], 1 if t else 0, 0, len(units))
            blob += b"".join(struct.pack("<H", u) for u in units)
            if t:
                if len(units) % 2:
                    blob += b"\0\0"
                start, end, h, ctype = labels[t[0]], labels[t[1]], labels[t[2]], t[3]
                blob += struct.pack("<IHH", start, end - start, 1)         # try_item: handler en offset 1
                blob += uleb(1) + sleb(1) + uleb(tidx[ctype]) + uleb(h)    # lista con 1 handler tipado
            data += blob

    # anotacion @JavascriptInterface (RUNTIME) y su conjunto
    ann_set = None
    if any(m.get("annotated") for c in CLASSES for m in c["methods"]):
        ann_off = pos()
        note(0x2004, ann_off)
        data += b"\x01" + uleb(tidx[JSI]) + uleb(0)
        align(4)
        ann_set = pos()
        note(0x1003, ann_set)
        data += struct.pack("<II", 1, ann_off)

    # class_data_item
    cd_off = {}
    for c in CLASSES:
        cd_off[c["name"]] = pos()
        note(0x2000, pos())
        fl = sorted(c["fields"], key=lambda f: fidx[(c["name"], f[0], f[1])])
        direct = [m for m in c["methods"] if m["flags"] & (STATIC | PRIVATE | CONSTRUCTOR)]
        virt = [m for m in c["methods"] if m not in direct]
        key = lambda m: midx[(c["name"], m["name"], m["ret"], tuple(m["params"]))]
        direct.sort(key=key)
        virt.sort(key=key)
        blob = uleb(0) + uleb(len(fl)) + uleb(len(direct)) + uleb(len(virt))
        prev = 0
        for f in fl:                                   # son campos de instancia
            i = fidx[(c["name"], f[0], f[1])]
            blob += uleb(i - prev) + uleb(f[2])
            prev = i
        for group in (direct, virt):
            prev = 0
            for m in group:
                i = key(m)
                blob += uleb(i - prev) + uleb(m["flags"]) + uleb(code_off[(c["name"], m["name"], tuple(m["params"]), m["ret"])])
                prev = i
        data += blob

    # annotations_directory_item
    ad_off = {}
    for c in CLASSES:
        ann = sorted((midx[(c["name"], m["name"], m["ret"], tuple(m["params"]))] for m in c["methods"] if m.get("annotated")))
        if not ann:
            continue
        align(4)
        ad_off[c["name"]] = pos()
        note(0x2006, pos())
        data += struct.pack("<IIII", 0, 0, len(ann), 0)
        for i in ann:
            data += struct.pack("<II", i, ann_set)

    # map_list
    align(4)
    map_off = pos()
    entries = [(0x0000, 1, 0), (0x0001, n_s, off_s), (0x0002, n_t, off_t), (0x0003, n_p, off_p)]
    if n_f:
        entries.append((0x0004, n_f, off_f))
    entries += [(0x0005, n_m, off_m), (0x0006, n_c, off_c)]
    entries += [(t, v[1], v[0]) for t, v in section.items()]
    entries.append((0x1000, 1, map_off))
    entries.sort(key=lambda e: e[2])
    data += struct.pack("<I", len(entries)) + b"".join(struct.pack("<HHII", t, 0, n, o) for t, n, o in entries)

    # ---- 5) tablas de ids
    tab = bytearray()
    for o in s_offs:
        tab += struct.pack("<I", o)
    for t in TY:
        tab += struct.pack("<I", sidx[t])
    for ret, params in PR:
        tab += struct.pack("<III", sidx[shorty(ret) + "".join(shorty(p) for p in params)], tidx[ret],
                           tl_cache.get(params, 0))
    for cls, name, typ in FL:
        tab += struct.pack("<HHI", tidx[cls], tidx[typ], sidx[name])
    for cls, name, ret, params in MT:
        tab += struct.pack("<HHI", tidx[cls], pidx[(ret, params)], sidx[name])
    for c in CLASSES:
        tab += struct.pack("<IIIIIIII", tidx[c["name"]], c["flags"], tidx[c["sup"]], 0, 0xFFFFFFFF,
                           ad_off.get(c["name"], 0), cd_off[c["name"]], 0)
    assert len(tab) == data_off - 0x70, (len(tab), data_off)

    # ---- 6) cabecera, checksum y firma
    body = bytes(tab) + bytes(data)
    size = 0x70 + len(body)
    hdr = bytearray(0x70)
    hdr[0:8] = b"dex\n035\0"
    struct.pack_into("<IIIII", hdr, 32, size, 0x70, 0x12345678, 0, 0)
    struct.pack_into("<I", hdr, 52, map_off)
    struct.pack_into("<II", hdr, 56, n_s, off_s)
    struct.pack_into("<II", hdr, 64, n_t, off_t)
    struct.pack_into("<II", hdr, 72, n_p, off_p)
    struct.pack_into("<II", hdr, 80, n_f, off_f if n_f else 0)
    struct.pack_into("<II", hdr, 88, n_m, off_m)
    struct.pack_into("<II", hdr, 96, n_c, off_c)
    struct.pack_into("<II", hdr, 104, len(data), data_off)
    blob = bytearray(hdr) + body
    blob[12:32] = hashlib.sha1(bytes(blob[32:])).digest()
    struct.pack_into("<I", blob, 8, zlib.adler32(bytes(blob[12:])) & 0xFFFFFFFF)
    return bytes(blob)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else OUT
    b = build()
    open(out, "wb").write(b)
    print("%s: %d bytes, sha256 %s" % (out, len(b), hashlib.sha256(b).hexdigest()))
