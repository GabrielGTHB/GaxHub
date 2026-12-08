"""Reconstruye apk/Gax.apk con la pantalla actual (apk.html) y lo firma con tu .p12 (firma v1 + v2).

Uso:
  python tools/build_apk.py --p12 gax-firma.p12 --pass LA_CLAVE
  (tambien: variable de entorno GAX_P12_PASS)

Hace esto:
  1. Toma el APK base (apk/Gax.apk), cambia assets/public/app.html por apk.html y pone en
     assets/public/index.html la version de base (B=) igual a GAX_V de apk.html.
     Asi el APK ya nace en la ultima version y no depende de bajar nada por internet.
  1b. Si existe tools/native/classes4.dex, lo pone en lugar de classes4.dex (la MainActivity con la puente
     GaxNative; se genera con tools/native/make_native_dex.py). Asi el boton "Descargar archivo" de la VPN guarda el
     .conf solo en Descargas y abre WireGuard.
  2. Quita la firma vieja (META-INF/CERT.*, MANIFEST.MF), alinea y vuelve a firmar con el MISMO .p12
     (para que el celular lo instale encima de la version anterior sin desinstalar).
Necesita: python 3 y `pip install cryptography`.
El .p12 y su clave NUNCA se suben al repositorio.
"""
import argparse, base64, hashlib, os, re, struct, sys, zipfile

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa, ec
from cryptography.hazmat.primitives.serialization import pkcs12, pkcs7

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NATIVE_DEX = os.path.join(ROOT, "tools", "native", "classes4.dex")  # MainActivity + puente nativa GaxNative (ver tools/native/)
SIGFILES = re.compile(r"^META-INF/(MANIFEST\.MF|CERT\.[A-Z]+|[^/]+\.(SF|RSA|DSA|EC))$", re.I)


def gax_v(path):
    m = re.search(r"GAX_V\s*=\s*(\d+)", open(path, encoding="utf-8").read(6000))
    if not m:
        sys.exit("No encontre GAX_V en " + path)
    return int(m.group(1))


# ---------------------------------------------------------------- 1. armar el zip (sin firma)
def build_unsigned(base_apk, apk_html, out):
    v = gax_v(apk_html)
    zin = zipfile.ZipFile(base_apk)
    with zipfile.ZipFile(out, "w") as zo:
        for info in zin.infolist():
            n = info.filename
            if SIGFILES.match(n) or n.endswith("/"):
                continue
            data = zin.read(n)
            if n == "classes4.dex" and os.path.exists(NATIVE_DEX):
                data = open(NATIVE_DEX, "rb").read()  # puente nativa: guardar el .conf en Descargas y abrir WireGuard
            elif n == "assets/public/app.html":
                data = open(apk_html, "rb").read()
            elif n == "assets/public/index.html":
                s = data.decode("utf-8")
                s2, k = re.subn(r"var B=\d+,S=null;", "var B=%d,S=null;" % v, s)
                if k != 1:
                    sys.exit("No encontre 'var B=..' en index.html del APK")
                data = s2.encode("utf-8")
            zi = zipfile.ZipInfo(n, date_time=(2026, 1, 1, 0, 0, 0))
            zi.compress_type = info.compress_type
            zi.external_attr = info.external_attr
            zi.create_system = 3
            if zi.compress_type == zipfile.ZIP_STORED:  # alineado a 4 bytes (resources.arsc lo exige) o 4096 si es .so
                al = 4096 if n.endswith(".so") else 4
                off = zo.fp.tell() + 30 + len(n.encode("utf-8"))
                pad = (-off) % al
                if pad:
                    while pad < 4:  # un campo extra mide al menos 4 bytes
                        pad += al
                    zi.extra = struct.pack("<HH", 0xD935, pad - 4) + b"\x00" * (pad - 4)
            zo.writestr(zi, data)
    return v


# ---------------------------------------------------------------- 2. firma v1 (JAR)
def sign_v1(zpath, key, cert):
    zf = zipfile.ZipFile(zpath)
    names = [i.filename for i in zf.infolist() if not i.filename.endswith("/")]
    main = "Manifest-Version: 1.0\r\nCreated-By: Gax (build_apk.py)\r\n\r\n"
    sects = {}
    for n in names:
        d = base64.b64encode(hashlib.sha256(zf.read(n)).digest()).decode()
        sects[n] = "Name: %s\r\nSHA-256-Digest: %s\r\n\r\n" % (n, d)
    mf = (main + "".join(sects[n] for n in names)).encode("utf-8")
    sf = ["Signature-Version: 1.0\r\nCreated-By: Gax (build_apk.py)\r\nSHA-256-Digest-Manifest: %s\r\nX-Android-APK-Signed: 2\r\n\r\n"
          % base64.b64encode(hashlib.sha256(mf).digest()).decode()]
    for n in names:
        sf.append("Name: %s\r\nSHA-256-Digest: %s\r\n\r\n" % (n, base64.b64encode(hashlib.sha256(sects[n].encode("utf-8")).digest()).decode()))
    sf = "".join(sf).encode("utf-8")
    if isinstance(key, rsa.RSAPrivateKey):
        ext, hs = "RSA", hashes.SHA256()
    else:
        ext, hs = "EC", hashes.SHA256()
    sig = (pkcs7.PKCS7SignatureBuilder().set_data(sf).add_signer(cert, key, hs)
           .sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.DetachedSignature, pkcs7.PKCS7Options.Binary]))
    return mf, sf, sig, ext


def add_files(src, dst, files):
    zi = zipfile.ZipFile(src)
    with zipfile.ZipFile(dst, "w") as zo:
        for n, data in files:  # firma primero (como hace apksigner)
            z = zipfile.ZipInfo(n, date_time=(2026, 1, 1, 0, 0, 0)); z.compress_type = zipfile.ZIP_DEFLATED; z.create_system = 3
            zo.writestr(z, data)
        for info in zi.infolist():
            data = zi.read(info.filename)
            z = zipfile.ZipInfo(info.filename, date_time=(2026, 1, 1, 0, 0, 0))
            z.compress_type = info.compress_type; z.external_attr = info.external_attr; z.create_system = 3
            if z.compress_type == zipfile.ZIP_STORED:
                al = 4096 if info.filename.endswith(".so") else 4
                off = zo.fp.tell() + 30 + len(info.filename.encode("utf-8"))
                pad = (-off) % al
                if pad:
                    while pad < 4:
                        pad += al
                    z.extra = struct.pack("<HH", 0xD935, pad - 4) + b"\x00" * (pad - 4)
            zo.writestr(z, data)


# ---------------------------------------------------------------- 3. firma v2 (bloque de firma del APK)
def find_eocd(b):
    i = b.rfind(b"PK\x05\x06")
    if i < 0:
        sys.exit("EOCD no encontrado")
    return i


def v2_digest(apk):
    eo = find_eocd(apk)
    cd_off, = struct.unpack_from("<I", apk, eo + 16)
    sections = [apk[:cd_off], apk[cd_off:eo], apk[eo:eo + 16] + struct.pack("<I", cd_off) + apk[eo + 20:]]
    chunks = []
    for s in sections:
        for i in range(0, len(s), 1 << 20):
            chunks.append(s[i:i + (1 << 20)])
    top = hashlib.sha256()
    top.update(b"\x5a" + struct.pack("<I", len(chunks)))
    for c in chunks:
        top.update(hashlib.sha256(b"\xa5" + struct.pack("<I", len(c)) + c).digest())
    return top.digest()


def lp(b):  # length-prefixed (u32)
    return struct.pack("<I", len(b)) + b


def sign_v2(apk, key, cert):
    eo = find_eocd(apk)
    cd_off, = struct.unpack_from("<I", apk, eo + 16)
    digest = v2_digest(apk)
    if isinstance(key, rsa.RSAPrivateKey):
        algo = 0x0103
        sign = lambda d: key.sign(d, padding.PKCS1v15(), hashes.SHA256())
    else:
        algo = 0x0201
        sign = lambda d: key.sign(d, ec.ECDSA(hashes.SHA256()))
    der = cert.public_bytes(serialization.Encoding.DER)
    signed = lp(lp(struct.pack("<I", algo) + lp(digest))) + lp(lp(der)) + lp(b"")
    sig = sign(signed)
    pub = cert.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    signer = lp(signed) + lp(lp(struct.pack("<I", algo) + lp(sig))) + lp(pub)
    value = lp(lp(signer))
    pairs = struct.pack("<QI", len(value) + 4, 0x7109871A) + value
    # relleno para que el centro del zip quede alineado a 4096 (como zipalign)
    total = 8 + len(pairs) + 8 + 16
    pad = (-(cd_off + total)) % 4096
    if pad:
        if pad < 12:
            pad += 4096
        pairs += struct.pack("<QI", pad - 8 + 4 - 4, 0x42726577) + b"\x00" * (pad - 12)
    size = len(pairs) + 8 + 16
    block = struct.pack("<Q", size) + pairs + struct.pack("<Q", size) + b"APK Sig Block 42"
    new_cd = cd_off + len(block)
    eocd = apk[eo:eo + 16] + struct.pack("<I", new_cd) + apk[eo + 20:]
    return apk[:cd_off] + block + apk[cd_off:eo] + eocd


def verify_v2(apk, expect_cert=None):
    """Comprobacion propia: el digest guardado en el bloque coincide con el que se calcula del archivo."""
    eo = find_eocd(apk)
    cd_off, = struct.unpack_from("<I", apk, eo + 16)
    assert apk[cd_off - 16:cd_off] == b"APK Sig Block 42", "sin bloque de firma"
    size, = struct.unpack_from("<Q", apk, cd_off - 24)
    start = cd_off - size - 8
    pos, end = start + 8, cd_off - 24
    while pos < end:
        ln, pid = struct.unpack_from("<QI", apk, pos)
        val = apk[pos + 12:pos + 8 + ln]
        if pid == 0x7109871A:
            signer = val[8:]  # saltar len(signers) y len(signer)
            sd_len, = struct.unpack_from("<I", signer, 0)
            sd = signer[4:4 + sd_len]
            dg = sd[16:48]  # len(digests) len(item) algo len(digest) | digest (SHA-256)
            # recalcular como lo haria el verificador: el CD offset del EOCD apunta al bloque
            orig = apk[:start] + apk[cd_off:eo] + apk[eo:eo + 16] + struct.pack("<I", start) + apk[eo + 20:]
            calc = v2_digest(orig)
            return dg == calc
        pos += 8 + ln
    return False


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--p12", required=True)
    ap.add_argument("--pass", dest="pw", default=os.environ.get("GAX_P12_PASS"))
    ap.add_argument("--base", default=os.path.join(ROOT, "apk", "Gax.apk"))
    ap.add_argument("--html", default=os.path.join(ROOT, "apk.html"))
    ap.add_argument("--out", default=os.path.join(ROOT, "apk", "Gax.apk"))
    a = ap.parse_args()
    if a.pw is None:
        sys.exit("Falta la clave del .p12 (--pass o GAX_P12_PASS)")
    key, cert, _ = pkcs12.load_key_and_certificates(open(a.p12, "rb").read(), a.pw.encode())
    tmp1, tmp2 = a.out + ".t1", a.out + ".t2"
    v = build_unsigned(a.base, a.html, tmp1)
    mf, sf, sig, ext = sign_v1(tmp1, key, cert)
    add_files(tmp1, tmp2, [("META-INF/MANIFEST.MF", mf), ("META-INF/CERT.SF", sf), ("META-INF/CERT." + ext, sig)])
    signed = sign_v2(open(tmp2, "rb").read(), key, cert)
    assert verify_v2(signed), "la firma v2 no coincide"
    open(a.out, "wb").write(signed)
    os.remove(tmp1); os.remove(tmp2)
    print("APK listo: %s (version %d, %d bytes, SHA-256 %s)" % (a.out, v, len(signed), hashlib.sha256(signed).hexdigest()))


if __name__ == "__main__":
    main()
