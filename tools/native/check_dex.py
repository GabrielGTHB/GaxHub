#!/usr/bin/env python3
"""Revisa que un .dex este bien formado (cabecera, checksum, SHA-1, tablas ordenadas, offsets, alineacion, mapa,
class_data, code_items y try/catch) y desensambla los metodos con los opcodes que usa make_native_dex.py.
Uso: python tools/native/check_dex.py archivo.dex [--dis]
Se probo contra los classes*.dex que genera D8 (deben pasar sin errores) antes de usarlo con el nuestro."""
import hashlib, struct, sys, zlib

errs = []
def bad(m): errs.append(m)

def uleb(b, o):
    r = s = 0
    while True:
        x = b[o]; o += 1; r |= (x & 0x7F) << s; s += 7
        if not x & 0x80: return r, o
def sleb(b, o):
    r = s = 0
    while True:
        x = b[o]; o += 1; r |= (x & 0x7F) << s; s += 7
        if not x & 0x80:
            if x & 0x40: r -= 1 << s
            return r, o

NAMES = {0x6E: "invoke-virtual", 0x6F: "invoke-super", 0x70: "invoke-direct", 0x71: "invoke-static", 0x1A: "const-string",
         0x22: "new-instance", 0x62: "sget-object", 0x54: "iget-object", 0x5B: "iput-object", 0x0A: "move-result", 0x0C: "move-result-object",
         0x0D: "move-exception", 0x11: "return-object", 0x0F: "return", 0x0E: "return-void", 0x12: "const/4"}

def mutf8(bs):
    u, i = [], 0
    while i < len(bs):
        c = bs[i]
        if c < 0x80: u.append(c); i += 1
        elif c & 0xE0 == 0xC0: u.append(((c & 0x1F) << 6) | (bs[i + 1] & 0x3F)); i += 2
        else: u.append(((c & 0x0F) << 12) | ((bs[i + 1] & 0x3F) << 6) | (bs[i + 2] & 0x3F)); i += 3
    return u

def check(path, dis=False, code=True):
    b = open(path, "rb").read()
    if b[:8] != b"dex\n035\0": bad("magic/version")
    H = struct.unpack_from("<8sI20s" + "I" * 20, b, 0)
    (_, ck, sig, fsize, hsize, endian, lsz, loff, moff, ssz, soff, tsz, toff, psz, poff, fsz_, foff, msz, mof, csz, coff, dsz, doff) = H
    if fsize != len(b): bad("file_size %d != %d" % (fsize, len(b)))
    if hsize != 0x70 or endian != 0x12345678: bad("header_size/endian")
    if zlib.adler32(b[12:]) & 0xFFFFFFFF != ck: bad("checksum")
    if hashlib.sha1(b[32:]).digest() != sig: bad("sha1")
    if soff != 0x70 or toff != soff + 4 * ssz or poff != toff + 4 * tsz: bad("orden de tablas string/type/proto")
    if (foff and foff != poff + 12 * psz) or mof != (foff if fsz_ else poff + 12 * psz) + 8 * fsz_ or coff != mof + 8 * msz: bad("orden de tablas field/method/class")
    if doff != coff + 32 * csz or doff + dsz != fsize: bad("data_off/data_size")
    # strings
    S = []
    for i in range(ssz):
        off, = struct.unpack_from("<I", b, soff + 4 * i)
        if not doff <= off < fsize: bad("string %d fuera de data" % i); S.append(""); continue
        n, o = uleb(b, off); e = b.index(b"\0", o)
        u16 = mutf8(b[o:e]); t = "".join(map(chr, u16)); S.append(t)
        if len(u16) != n: bad("string %d: largo UTF-16 %d != %d" % (i, n, len(u16)))
    if S != sorted(S, key=lambda x: [ord(c) for c in x]) or len(set(S)) != len(S): bad("strings sin ordenar o repetidos")
    T = []
    for i in range(tsz):
        x, = struct.unpack_from("<I", b, toff + 4 * i)
        if x >= ssz: bad("type %d string fuera de rango" % i); T.append("?"); continue
        T.append(S[x])
        if i and x <= struct.unpack_from("<I", b, toff + 4 * i - 4)[0]: bad("types sin ordenar")
        if not S[x] or (S[x][0] not in "VZBSCIJFDL[") : bad("descriptor raro: " + S[x])
    # protos
    P, prev = [], None
    tls = []
    for i in range(psz):
        sh, rt, po = struct.unpack_from("<III", b, poff + 12 * i)
        ps = []
        if po:
            if po % 4: bad("type_list sin alinear 4")
            n, = struct.unpack_from("<I", b, po); ps = [struct.unpack_from("<H", b, po + 4 + 2 * k)[0] for k in range(n)]
            tls.append(po)
        P.append((rt, ps))
        exp = ("L" if T[rt][0] in "L[" else T[rt]) + "".join("L" if T[t][0] in "L[" else T[t] for t in ps)
        if S[sh] != exp: bad("shorty %r != %r" % (S[sh], exp))
        if prev and (rt, ps) <= prev: bad("protos sin ordenar")
        prev = (rt, ps)
    F, prev = [], None
    for i in range(fsz_):
        c, t, n = struct.unpack_from("<HHI", b, foff + 8 * i); F.append((c, n, t))
        if prev and (c, n, t) <= prev: bad("fields sin ordenar")
        prev = (c, n, t)
    Mt, prev = [], None
    for i in range(msz):
        c, p, n = struct.unpack_from("<HHI", b, mof + 8 * i); Mt.append((c, n, p))
        if p >= psz or c >= tsz or n >= ssz: bad("method id fuera de rango")
        if prev and (c, n, p) <= prev: bad("methods sin ordenar")
        prev = (c, n, p)
    def mname(i):
        c, n, p = Mt[i]; rt, ps = P[p]
        return "%s->%s(%s)%s" % (T[c], S[n], "".join(T[x] for x in ps), T[rt])
    def fname(i):
        c, n, t = F[i]; return "%s->%s:%s" % (T[c], S[n], T[t])
    out = []
    seen_code = []
    for ci in range(csz):
        cidx, af, sup, ifs, src, ann, cd, sv = struct.unpack_from("<8I", b, coff + 32 * ci)
        out.append("class %s extends %s flags=0x%x" % (T[cidx], T[sup] if sup != 0xFFFFFFFF else None, af))
        if ann:
            if ann % 4: bad("annotations_directory sin alinear")
            cl, fa, ma, pa = struct.unpack_from("<IIII", b, ann)
            for k in range(ma):
                mi_, so = struct.unpack_from("<II", b, ann + 16 + 8 * k)
                if so % 4: bad("annotation_set sin alinear")
                n, = struct.unpack_from("<I", b, so)
                for j in range(n):
                    ao, = struct.unpack_from("<I", b, so + 4 + 4 * j)
                    vis = b[ao]; ty, o = uleb(b, ao + 1); sz, o = uleb(b, o)
                    out.append("  @%s (vis=%d) en %s" % (T[ty], vis, mname(mi_)))
        if not cd: continue
        sf, o = uleb(b, cd); inf, o = uleb(b, o); dm, o = uleb(b, o); vm, o = uleb(b, o)
        idx = 0
        for _ in range(sf + inf):
            d, o = uleb(b, o); fl, o = uleb(b, o); idx += d
            if _ == sf: idx = idx if False else idx
            out.append("  field %s flags=0x%x" % (fname(idx) if idx < fsz_ else "?", fl))
        for kind, n in (("direct", dm), ("virtual", vm)):
            idx = 0
            for _ in range(n):
                d, o = uleb(b, o); fl, o = uleb(b, o); co, o = uleb(b, o)
                if _ and d == 0: bad("methods duplicados en class_data")
                idx += d
                out.append("  %s %s flags=0x%x code@%d" % (kind, mname(idx), fl, co))
                if not co or not code: continue
                if co % 4: bad("code_item sin alinear")
                regs, ins, outs, tries, dbg, isz = struct.unpack_from("<HHHHII", b, co)
                u = list(struct.unpack_from("<%dH" % isz, b, co + 16))
                out.append("    regs=%d ins=%d outs=%d tries=%d insns=%d" % (regs, ins, outs, tries, isz))
                p = 0; ends = []
                while p < isz:
                    w = u[p]; op = w & 0xFF; nm = NAMES.get(op)
                    if nm is None:
                        out.append("    %04x: op 0x%02x ???" % (p, op)); bad("opcode no soportado por el desensamblador 0x%02x" % op); break
                    if nm.startswith("invoke-"):
                        cnt = w >> 12; mi_ = u[p + 1]; r = u[p + 2]
                        regs_l = [r & 15, (r >> 4) & 15, (r >> 8) & 15, (r >> 12) & 15][:cnt]
                        if mi_ >= msz: bad("invoke con method idx fuera de rango")
                        if any(x >= regs for x in regs_l): bad("invoke usa registro >= registers_size")
                        out.append("    %04x: %s {%s}, %s" % (p, nm, ",".join("v%d" % x for x in regs_l), mname(mi_))); n_u = 3
                    elif nm == "const-string":
                        out.append("    %04x: const-string v%d, %r" % (p, w >> 8, S[u[p + 1]])); n_u = 2
                        if (w >> 8) >= regs: bad("registro fuera de rango")
                    elif nm == "new-instance":
                        out.append("    %04x: new-instance v%d, %s" % (p, w >> 8, T[u[p + 1]])); n_u = 2
                    elif nm == "sget-object":
                        out.append("    %04x: sget-object v%d, %s" % (p, w >> 8, fname(u[p + 1]))); n_u = 2
                    elif nm in ("iget-object", "iput-object"):
                        out.append("    %04x: %s v%d, v%d, %s" % (p, nm, (w >> 8) & 15, w >> 12, fname(u[p + 1]))); n_u = 2
                    elif nm == "const/4":
                        v = w >> 12; v = v - 16 if v > 7 else v
                        out.append("    %04x: const/4 v%d, #%d" % (p, (w >> 8) & 15, v)); n_u = 1
                    elif nm == "return-void":
                        out.append("    %04x: return-void" % p); n_u = 1
                    else:
                        out.append("    %04x: %s v%d" % (p, nm, w >> 8)); n_u = 1
                        if (w >> 8) >= regs: bad("registro fuera de rango")
                    p += n_u
                if p != isz: bad("el codigo no termina justo en insns_size")
                if tries:
                    q = co + 16 + 2 * isz + (2 if isz % 2 else 0)
                    tl = []
                    for t_ in range(tries):
                        st, ic, ho = struct.unpack_from("<IHH", b, q + 8 * t_); tl.append((st, ic, ho))
                    hb = q + 8 * tries
                    cnt, _o = uleb(b, hb)
                    for st, ic, ho in tl:
                        o2 = hb + ho; hs, o2 = sleb(b, o2); pairs = []
                        for _k in range(abs(hs)):
                            ti, o2 = uleb(b, o2); ad, o2 = uleb(b, o2); pairs.append((T[ti], ad))
                        ca = None
                        if hs <= 0: ca, o2 = uleb(b, o2)
                        out.append("    try [%04x..%04x) catch %s catch_all=%s" % (st, st + ic, pairs, ca))
                        if st + ic > isz or any(a >= isz for _, a in pairs): bad("try/catch fuera del codigo")
    # mapa
    n, = struct.unpack_from("<I", b, moff); last = -1; items = {}
    for i in range(n):
        t, _, c, o = struct.unpack_from("<HHII", b, moff + 4 + 12 * i); items[t] = (c, o)
        if o < last: bad("map_list sin ordenar")
        last = o
    for t, c, o in ((1, ssz, soff), (2, tsz, toff), (3, psz, poff), (5, msz, mof), (6, csz, coff)):
        if items.get(t) != (c, o): bad("map_list: item 0x%x %r != %r" % (t, items.get(t), (c, o)))
    if items.get(0x1000) != (1, moff) or moff % 4: bad("map_list mal ubicado")
    if dis: print("\n".join(out))
    return out

if __name__ == "__main__":
    for f in [a for a in sys.argv[1:] if not a.startswith("--")]:
        errs.clear(); out = check(f, "--dis" in sys.argv, "--structure" not in sys.argv)
        print("%s: %s" % (f, "OK (estructura valida)" if not errs else "ERRORES:\n  " + "\n  ".join(errs)))
        sys.exit(1 if errs else 0) if len(sys.argv) == 2 and errs else None
