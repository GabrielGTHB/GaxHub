import os
import re
import sys
import json
import time
import base64
import hashlib
import tempfile
import urllib.request
import sqlite3
import ssl
import socket
import threading
import pathlib
import subprocess
import http.server
import socketserver
import urllib.parse
import librouteros
from librouteros.query import Key

FROZEN = getattr(sys, "frozen", False)
HERE = os.path.dirname(os.path.abspath(__file__))
RES = getattr(sys, "_MEIPASS", HERE)


def _migrate_data(src, dst):
    """Copia (no mueve) lo que Gax guardaba junto al programa (clientes, config, datos de la ventana) a su carpeta propia.
    Solo copia lo que todavia no esta en la carpeta nueva, asi que se puede repetir sin riesgo."""
    import shutil
    try:
        if os.path.normcase(os.path.abspath(src)) == os.path.normcase(os.path.abspath(dst)):
            return
        for n in os.listdir(src):
            if re.fullmatch(r"clientes(-\d+)?\.db|sin-cuenta\.db|config\.json|gax-prefs\.json", n) and not os.path.exists(os.path.join(dst, n)):
                shutil.copy2(os.path.join(src, n), os.path.join(dst, n))
        v = os.path.join(src, "datos-ventana")
        if os.path.isdir(v) and not os.path.exists(os.path.join(dst, "datos-ventana")):
            shutil.copytree(v, os.path.join(dst, "datos-ventana"))
    except Exception:
        pass  # si algo no se pudo copiar, el programa arranca igual (como instalacion nueva)


DATA_FOLDER = "Gax-datos"      # carpeta propia que Gax crea solo, junto a Gax.exe
PTR_NAME = "gax-datos.txt"     # solo existe si cambias la carpeta de datos desde Ajustes; vive junto a Gax.exe
_DATA_RE = r"clientes(-\d+)?\.db|sin-cuenta\.db|config\.json|gax-prefs\.json"


def _downloads_dir():
    """Carpeta Descargas real del usuario (puede estar movida de sitio)."""
    try:
        import ctypes

        class GUID(ctypes.Structure):
            _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]

        g = GUID(0x374DE290, 0x123F, 0x4565, (ctypes.c_ubyte * 8)(0x91, 0x64, 0x39, 0xC4, 0x92, 0x5E, 0x46, 0x7B))
        out = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(out)) == 0 and out.value:
            return out.value
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Downloads")


def _target(parent):
    """Carpeta donde van los datos: <elegida>\\Gax-datos (si ya elegiste una llamada asi, se usa tal cual)."""
    parent = os.path.abspath(os.path.expanduser(str(parent).strip()))
    if os.path.basename(parent.rstrip("\\/")).lower() == DATA_FOLDER.lower():
        return parent
    return os.path.join(parent, DATA_FOLDER)


def _writable(d):
    try:
        os.makedirs(d, exist_ok=True)
        probe = os.path.join(d, ".gax-escritura")
        with open(probe, "wb"):
            pass
        os.remove(probe)
        return True
    except OSError:
        return False


def _has_data(d):
    try:
        return any(re.fullmatch(_DATA_RE, n) for n in os.listdir(d))
    except OSError:
        return False


def _read_ptr(exe_dir):
    """Lee la ubicacion guardada. Linea 1: ruta completa. Linea 2 (opcional): ruta relativa a Gax.exe,
    util si moviste Gax y su carpeta de datos juntos (por ejemplo a otra memoria USB)."""
    try:
        with open(os.path.join(exe_dir, PTR_NAME), encoding="utf-8") as f:
            lines = [x.strip() for x in f.read().splitlines() if x.strip()]
    except OSError:
        return None
    for x in lines:
        p = os.path.normpath(os.path.join(exe_dir, x))
        if os.path.isdir(p):
            return p
    return None


def _write_ptr(exe_dir, d):
    lines = [os.path.abspath(d)]
    try:
        if os.path.splitdrive(exe_dir)[0].lower() == os.path.splitdrive(os.path.abspath(d))[0].lower():
            lines.append(os.path.relpath(d, exe_dir))
    except ValueError:
        pass
    try:
        with open(os.path.join(exe_dir, PTR_NAME), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        return True
    except OSError:
        return False


def _data_dir():
    """Sin instalador ni preguntas: Gax.exe crea solo su carpeta «Gax-datos» junto al programa y guarda ahi todo.
    Si junto al programa no se puede escribir (Archivos de programa, por ejemplo), usa %LOCALAPPDATA%\\Gax\\Gax-datos.
    Lo que ya existia (junto al programa, en AppData\\Local\\Gax o en Descargas\\Gax-datos de versiones anteriores) se COPIA, nunca se borra.
    Si ya habias elegido otra carpeta (gax-datos.txt junto a Gax.exe, o desde Ajustes), se respeta."""
    if not FROZEN:
        return HERE
    exe_dir = os.path.dirname(sys.executable)
    d = _read_ptr(exe_dir)
    if d and _writable(d):
        return d
    la = os.environ.get("LOCALAPPDATA")
    d = os.path.join(exe_dir, DATA_FOLDER)
    if not _writable(d):
        d = os.path.join(la, "Gax", DATA_FOLDER) if la else os.path.join(os.path.expanduser("~"), "Gax", DATA_FOLDER)
        _writable(d)
    olds = [exe_dir, os.path.join(_downloads_dir(), DATA_FOLDER)]
    if la:
        olds += [os.path.join(la, "Gax"), os.path.join(la, "Gax", DATA_FOLDER)]
    for x in olds:
        if os.path.isdir(x) and _has_data(x):
            _migrate_data(x, d)
    return d


DATA = _data_dir()
DB = os.path.join(DATA, "clientes.db")
PREFS_FILE = os.path.join(DATA, "gax-prefs.json")   # copia de la personalizacion (sobrevive aunque se borre el almacenamiento de la ventana)
CFG = os.path.join(DATA, "config.json")
DEFAULT = {"host": "192.168.88.1", "port": 8728, "user": "admin", "pass": "", "sync": True, "repo": "GabrielGTHB/GaxHub"}
LIMIT_RE = re.compile(r"^\d+(\.\d+)?[kM]/\d+(\.\d+)?[kM]$")


def load_cfg():
    c = dict(DEFAULT)
    try:
        with open(CFG, encoding="utf-8") as f:
            c.update(json.load(f))
    except Exception:
        pass
    c.pop("panel_pass", None)
    return c


def save_cfg(c):
    c = dict(c)
    c.pop("panel_pass", None)
    with open(CFG, "w", encoding="utf-8") as f:
        json.dump(c, f)


def _hkey(c):
    return str(c.get("host") or "").strip().lower()


def _ukey(c):
    return str(c.get("user") or "").strip().lower()


def _accts(c):
    return [dict(a) for a in (c.get("accounts") or []) if isinstance(a, dict) and a.get("host") and a.get("user")]


def _signed(c):
    """True si hay una cuenta con la sesion abierta."""
    return os.path.exists(CFG) and not c.get("out")


def adopt(c):
    """Anota la cuenta activa (IP + usuario) en la lista y le asigna su base de clientes.
    Hay una base por MikroTik: asi al cambiar de cuenta los clientes de uno nunca se mezclan con los de otro."""
    if c.get("out") or not _hkey(c) or not _ukey(c):
        return
    accts = _accts(c)
    same = next((a for a in accts if _hkey(a) == _hkey(c)), None)
    if same:
        db = same.get("db") or "clientes.db"
    elif not accts:
        db = c.get("db") if c.get("db") not in (None, "", "sin-cuenta.db") else "clientes.db"
    else:
        taken = {a.get("db") or "clientes.db" for a in accts}
        n = 2
        while "clientes-%d.db" % n in taken:
            n += 1
        db = "clientes-%d.db" % n
    row = next((a for a in accts if _hkey(a) == _hkey(c) and _ukey(a) == _ukey(c)), None)
    if row is None:
        row = {}
        accts.append(row)
    row.update(host=str(c["host"]).strip(), port=c.get("port") or 8728, user=str(c["user"]).strip(),
               db=db, host2=str(c.get("host2") or "").strip(), port2=c.get("port2") or "")
    row["pass"] = c.get("pass") or ""
    c["accounts"] = accts
    c["db"] = db


def db_path():
    n = os.path.basename(str(load_cfg().get("db") or "clientes.db"))
    if not re.fullmatch(r"clientes(-\d+)?\.db|sin-cuenta\.db", n):
        n = "clientes.db"
    return os.path.join(DATA, n)


def _ssl_wrap():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    try:
        ctx.set_ciphers("ALL:@SECLEVEL=0")  # API-SSL sin certificado usa cifrados anonimos
    except Exception:
        pass
    return ctx.wrap_socket


def _open(c, port, use_ssl, timeout=8):
    kw = dict(host=c["host"], port=int(port), username=c["user"], password=c["pass"], timeout=timeout)
    if use_ssl:
        kw["ssl_wrapper"] = _ssl_wrap()
    try:
        return librouteros.connect(encoding="utf-8", **kw)
    except TypeError:
        return librouteros.connect(**kw)


def why(e):
    """Explica en palabras simples por que no se pudo conectar al MikroTik."""
    t = str(e) or e.__class__.__name__
    low = t.lower()
    if "unexpectedly closed" in low or "connectionclosed" in e.__class__.__name__.lower() or isinstance(e, (ConnectionResetError, ConnectionAbortedError)):
        return ("el MikroTik cerro la conexion. Revisa: 1) el puerto debe ser el del API (8728), no el 80 ni el 443; "
                "2) en IP > Services el servicio «api» debe estar activo y su «Available From» debe incluir la IP de esta PC; "
                "3) el usuario debe tener permiso api. (" + t + ")")
    if "cannot log in" in low or "invalid user" in low or "invalid password" in low or "bad user" in low:
        return "usuario o clave incorrectos. (" + t + ")"
    if isinstance(e, ConnectionRefusedError) or "10061" in t or "refused" in low or "rechaz" in low:
        return "el MikroTik rechazo la conexion: el servicio «api» (IP > Services) esta desactivado o el puerto es otro. (" + t + ")"
    if isinstance(e, (socket.timeout, TimeoutError)) or "timed out" in low or "10060" in t:
        return ("el MikroTik no responde. Revisa la IP, que esta PC este en la misma red o VPN y que ningun firewall bloquee el puerto. "
                "Si estas fuera de casa, escribe la direccion «Desde lejos» en Ajustes (la VPN o el nombre IP Cloud de tu MikroTik). (" + t + ")")
    if isinstance(e, socket.gaierror) or "getaddrinfo" in low or "11001" in t:
        return "la direccion del MikroTik no existe. Revisa la IP. (" + t + ")"
    if isinstance(e, ssl.SSLError) or "ssl" in low or "tls" in low or "handshake" in low:
        return ("llegue al puerto cifrado (8729) pero la conexion segura fallo. Casi siempre es que el MikroTik todavia no termino de crear "
                "el certificado: espera 30 segundos y vuelve a intentar. (" + t + ")")
    return t


_NET = {"last": ""}  # cual direccion funciono la ultima vez: "casa" o "lejos" (v53)


def _clean_host(x):
    """«http://nombre:8728/» -> («nombre», 8728). Quita el esquema, la ruta y separa el puerto."""
    x = re.split(r"[/?#]", re.sub(r"^[A-Za-z]+://", "", str(x or "").strip()))[0].strip()
    m = re.match(r"^([^:\[\]]+):(\d{2,5})$", x)
    return (m.group(1), int(m.group(2))) if m else (x, 0)


def _hosts(c, ordered=False):
    """Direcciones por donde Gax puede entrar: la de casa y, si la hay, la de «desde lejos» (VPN, IP Cloud o IP publica)."""
    out = [{"id": "casa", "host": str(c.get("host") or "").strip(), "port": c.get("port"), "key": "port"}]
    h2 = str(c.get("host2") or "").strip()
    if h2 and h2.lower() != out[0]["host"].lower():
        out.append({"id": "lejos", "host": h2, "port": c.get("port2") or c.get("port"), "key": "port2"})
    if len(out) == 2 and not ordered and _NET["last"] == "lejos":
        out.reverse()
    return out


def connect(c):
    """Entra al MikroTik. Con una sola direccion funciona como siempre; con «desde lejos» prueba la de casa (rapido) y,
    si no responde, la de lejos, y recuerda cual funciono. Si el usuario o la clave estan mal no prueba la otra."""
    hs = _hosts(c)
    if len(hs) == 1:
        return _connect_one(c)
    err = None
    for i, h in enumerate(hs):
        n = dict(c)
        n["host"], n["port"] = h["host"], h["port"] or c["port"]
        try:
            api = _connect_one(n, timeout=(4 if h["id"] == "casa" else 10), key=h["key"])
        except Exception as e:
            if err is None:
                err = e
            if "cannot log in" in str(e).lower():
                raise
            continue
        _NET["last"] = h["id"]
        return api
    _NET["last"] = ""
    raise err


def probe_hosts(c):
    """Prueba cada direccion por separado y a la vez (para «Probar conexion»)."""
    hs = _hosts(c, ordered=True)
    out = [None] * len(hs)

    def run(i, h):
        n = dict(c)
        n["host"], n["port"] = h["host"], h["port"] or c["port"]
        t0 = time.time()
        try:
            a = _connect_one(n, timeout=8, key=h["key"])
            try:
                a.close()
            except Exception:
                pass
            out[i] = {"id": h["id"], "host": h["host"], "ok": True, "ms": int((time.time() - t0) * 1000)}
        except Exception as e:
            low = str(e).lower()
            out[i] = {"id": h["id"], "host": h["host"], "ok": False, "ms": int((time.time() - t0) * 1000), "msg": why(e),
                      "reach": "cannot log in" in low or "invalid user" in low or "invalid password" in low}
    ts = [threading.Thread(target=run, args=(i, h), daemon=True) for i, h in enumerate(hs)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(25)
    return [r or {"id": hs[i]["id"], "host": hs[i]["host"], "ok": False, "msg": "no respondio a tiempo"} for i, r in enumerate(out)]


def _connect_one(c, timeout=8, key="port"):
    """Conecta por API. Si el puerto es el web (80/443...) o el API-SSL, prueba solos 8728 y 8729 y guarda el que funcione."""
    port = int(c["port"])
    tries = [(port, port == 8729)]
    if port in (80, 443, 8080, 8081, 8291, 22):
        tries += [(8728, False), (8729, True)]
    elif port == 8728:
        tries += [(8729, True)]
    elif port == 8729:
        tries += [(8728, False)]
    first = None
    for i, (pt, sl) in enumerate(tries):
        try:
            api = _open(c, pt, sl, timeout)
        except Exception as e:
            if first is None:
                first = e
            if isinstance(e, (socket.gaierror,)) or "cannot log in" in str(e).lower():
                break  # IP o clave mal: otro puerto no lo arregla
            continue
        if i and pt != port:
            try:
                nc = load_cfg()
                nc[key] = pt
                save_cfg(nc)
                c["port"] = pt
            except Exception:
                pass
        return api
    raise first


def db():
    con = sqlite3.connect(db_path())
    con.execute("create table if not exists kv (id integer primary key, data text not null)")
    return con


def load_store():
    con = db()
    r1 = con.execute("select data from kv where id = 1").fetchone()
    r2 = con.execute("select data from kv where id = 2").fetchone()
    con.close()
    return (json.loads(r1[0]) if r1 else []), (json.loads(r2[0]) if r2 else [])


def save_store(clients, dead):
    con = db()
    con.execute("insert or replace into kv (id, data) values (1, ?)", (json.dumps(clients),))
    con.execute("insert or replace into kv (id, data) values (2, ?)", (json.dumps(dead),))
    con.commit()
    con.close()


def ip_of(t):
    if isinstance(t, (list, tuple)):
        t = t[0] if t else ""
    t = str(t or "").split(",")[0].strip()
    return t[:-3] if t.endswith("/32") else t


def _idnum(r):
    try:
        return int(str(r.get(".id", "")).lstrip("*"), 16)
    except Exception:
        return 1 << 60


def _group(rows, name, ip):
    """Queues estaticas del mismo cliente: mismo nombre (sin importar mayusculas ni espacios) o misma IP. La mas antigua va primero."""
    n = str(name or "").strip().lower()
    g = [r for r in rows if str(r.get("name", "")).strip().lower() == n or (ip and ip_of(r.get("target")) == ip)]
    g.sort(key=_idnum)
    return g


def to_bps(s):
    m = re.match(r"^(\d+(?:\.\d+)?)([kKmMgG]?)$", str(s).strip())
    if not m:
        return None
    return float(m.group(1)) * {"": 1, "k": 1e3, "m": 1e6, "g": 1e9}[m.group(2).lower()]


_conn = {"api": None}
_lock = threading.Lock()


def drop_conn():
    api = _conn["api"]
    _conn["api"] = None
    if api is not None:
        try:
            api.close()
        except Exception:
            pass


def pair(s):
    try:
        a, b = str(s).split("/")
        return int(float(a)), int(float(b))
    except Exception:
        return 0, 0


# ===================== SINCRONIZACION (PC <-> celular, via scripts del MikroTik) =====================
SYNC_CHUNK = 8000
DEAD_TTL = 180 * 86400 * 1000


def fnv(s):
    h = 0x811C9DC5
    for ch in s.encode("utf-8"):
        h = ((h ^ ch) * 0x01000193) & 0xFFFFFFFF
    return "%08x" % h


def _ts(c):
    try:
        return int(c.get("ts") or 0)
    except (TypeError, ValueError):
        return 0


def _rank(c):
    return (_ts(c), str(c.get("paid") or ""))


def _qkey(c):
    return str(c.get("queue") or "").strip().lower()


def _body(c):
    return {k: v for k, v in c.items() if k != "ts"}


def merge(local, ldead, remote, rdead, now):
    """Mezcla por cliente: gana la version mas nueva (ts); los borrados se propagan con 'tumbas'.
    Clientes que existen solo de un lado con la misma queue se consideran la misma persona."""
    L = {c["id"]: c for c in local}
    R = {c["id"]: c for c in remote}
    dead = {}
    for d in list(ldead) + list(rdead):
        dead[d["id"]] = max(dead.get(d["id"], -1), int(d["ts"]))
    res = {}
    for i in set(L) | set(R):
        a, b = L.get(i), R.get(i)
        if a is None:
            res[i] = b
        elif b is None:
            res[i] = a
        else:
            res[i] = b if _rank(b) >= _rank(a) else a
    lo = sorted(i for i in L if i not in R)
    byq = {}
    for j in sorted(i for i in R if i not in L):
        q = _qkey(R[j])
        if q:
            byq.setdefault(q, []).append(j)
    for i in lo:
        q = _qkey(L[i])
        lst = byq.get(q) if q else None
        if lst:
            j = lst.pop(0)
            a, b = L[i], R[j]
            w = dict(b if _rank(b) >= _rank(a) else a)
            keep, drop = min(i, j), max(i, j)
            w["id"] = keep
            res.pop(i, None)
            res.pop(j, None)
            res[keep] = w
            dead[drop] = max(dead.get(drop, -1), _ts(a), _ts(b))
    out = [c for i, c in res.items() if not (i in dead and dead[i] >= _ts(c))]
    out.sort(key=lambda c: c["id"])
    live = {c["id"] for c in out}
    kd = [{"id": i, "ts": t} for i, t in sorted(dead.items()) if i not in live and now - t < DEAD_TTL]
    return out, kd


def local_put(stored, sdead, incoming, now):
    """Aplica lo que guarda la interfaz: sella con ts solo lo que cambio y deja tumba de lo borrado."""
    mx = 0
    for c in stored:
        mx = max(mx, _ts(c))
    for d in sdead:
        mx = max(mx, int(d["ts"]))
    t = max(now, mx + 1)
    sm = {c["id"]: c for c in stored}
    dead = {d["id"]: d for d in sdead}
    out, seen = [], set()
    for c in incoming:
        c = dict(c)
        seen.add(c["id"])
        old = sm.get(c["id"])
        c["ts"] = _ts(old) if old is not None and _body(old) == _body(c) else t
        out.append(c)
    for i in sm:
        if i not in seen:
            dead[i] = {"id": i, "ts": t}
    for c in out:
        d = dead.get(c["id"])
        if d and d["ts"] < c["ts"]:
            del dead[c["id"]]
    return out, sorted(dead.values(), key=lambda d: d["id"])


def canon(clients, dead):
    cs = sorted(clients, key=lambda c: c["id"])
    ds = sorted(dead, key=lambda d: d["id"])
    return json.dumps([cs, ds], sort_keys=True, separators=(",", ":"), ensure_ascii=False)



def ms():
    return int(time.time() * 1000)


class SyncEngine:
    """Motor de sincronizacion. load()->(clientes, tumbas); save(clientes, tumbas); remote_ctx(fn) ejecuta fn(remoto)."""

    def __init__(self, load, save, remote_ctx):
        self.load, self.save, self.remote_ctx = load, save, remote_ctx
        self.rev, self.gen, self.dirty, self.v = None, 0, False, 0
        self.mu, self.net = threading.RLock(), threading.Lock()

    def snap(self):
        with self.mu:
            return {"clients": self.load()[0], "v": self.v}

    def put(self, incoming, now=None):
        with self.mu:
            sc, sd = self.load()
            out, dead = local_put(sc, sd, incoming, now or ms())
            self.save(out, dead)
            self.gen += 1
            self.dirty = True
            self.v += 1

    def sync(self):
        if not self.net.acquire(timeout=40):
            return dict(ok=False, msg="sincronizacion en curso", **self.snap())
        try:
            for _ in range(3):
                if not self.remote_ctx(self._once):
                    break
            return dict(ok=True, **self.snap())
        except Exception as e:
            return dict(ok=False, msg=why(e), **self.snap())
        finally:
            self.net.release()

    def _once(self, rm):
        with self.mu:
            gen0, dirty0 = self.gen, self.dirty
        meta = rm.get_meta()
        if meta and meta["rev"] == self.rev and not dirty0:
            return False
        R = rm.read(meta) if meta and meta["rev"] != self.rev else None
        with self.mu:
            sc, sd = self.load()
            if R is not None:
                mc, md = merge(sc, sd, R.get("clients", []), R.get("dead", []), ms())
            else:
                mc, md = sc, sd
            if canon(mc, md) != canon(sc, sd):
                self.save(mc, md)
                self.v += 1
        push = dirty0 or (R is not None and canon(mc, md) != canon(R.get("clients", []), R.get("dead", []))) or (meta is None and bool(mc or md))
        if push:
            self.rev = rm.write({"v": 1, "clients": mc, "dead": md}, meta)
        else:
            self.rev = meta["rev"] if meta else None
        with self.mu:
            if self.gen == gen0:
                self.dirty = False
            return self.gen != gen0


class RouterRemote:
    """Guarda los datos en /system/script del MikroTik: gax-meta + gax-d-<rev>-<n> (base64 en trozos)."""

    def __init__(self, api):
        self.sc = api.path("system", "script")

    def _find(self, name):
        return list(self.sc.select(".id", "name", "source").where(Key("name") == name))

    def _add(self, name, source):
        try:
            self.sc.add(name=name, source=source, policy="read")
        except Exception:
            self.sc.add(name=name, source=source)

    def get_named(self, name):
        rows = self._find(name)
        if not rows:
            return None
        try:
            return json.loads(base64.b64decode(rows[0]["source"]).decode("utf-8"))
        except Exception:
            return None

    def put_named(self, name, data):
        b64 = base64.b64encode(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).decode("ascii")
        rows = self._find(name)
        if rows:
            self.sc.update(**{".id": rows[0][".id"], "source": b64})
        else:
            self._add(name, b64)

    def get_meta(self):
        rows = self._find("gax-meta")
        if not rows:
            return None
        try:
            m = json.loads(rows[0]["source"])
            m["_id"] = rows[0][".id"]
            return m
        except (ValueError, KeyError):
            return None

    def read(self, meta):
        parts = []
        for i in range(int(meta["n"])):
            rows = self._find("gax-d-%s-%d" % (meta["rev"], i))
            if not rows:
                raise RuntimeError("datos incompletos en el MikroTik, reintentando")
            parts.append(rows[0]["source"])
        b64 = "".join(parts)
        if fnv(b64) != meta["sum"]:
            raise RuntimeError("datos danados en el MikroTik")
        return json.loads(base64.b64decode(b64).decode("utf-8"))

    def write(self, data, old):
        rev = max(ms(), int(old["rev"]) + 1 if old else 0)
        b64 = base64.b64encode(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).decode("ascii")
        chunks = [b64[i:i + SYNC_CHUNK] for i in range(0, len(b64), SYNC_CHUNK)] or [""]
        for i, ch in enumerate(chunks):
            self._add("gax-d-%d-%d" % (rev, i), ch)
        meta = json.dumps({"v": 1, "rev": rev, "n": len(chunks), "sum": fnv(b64)}, separators=(",", ":"))
        if old:
            self.sc.update(**{".id": old["_id"], "source": meta})
            for i in range(int(old["n"])):
                for r in self._find("gax-d-%s-%d" % (old["rev"], i)):
                    self.sc.remove(r[".id"])
        else:
            self._add("gax-meta", meta)
        return rev


def api_ctx(fn):
    """Ejecuta fn(remoto) reutilizando la conexion al MikroTik (reintenta una vez si se cayo)."""
    err = None
    with _lock:
        for _ in range(2):
            try:
                if _conn["api"] is None:
                    _conn["api"] = connect(load_cfg())
                return fn(RouterRemote(_conn["api"]))
            except Exception as e:
                err = e
                drop_conn()
    raise err


SYNC = SyncEngine(load_store, save_store, api_ctx)


def _reset_sync():
    """Olvida el estado de sincronizacion (al cambiar de cuenta o cerrar sesion)."""
    with SYNC.mu:
        SYNC.rev = None
        SYNC.dirty = False
        SYNC.gen += 1
        SYNC.v += 1


def kick_sync():
    if load_cfg().get("sync", True):
        threading.Thread(target=SYNC.sync, daemon=True).start()


IP_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}(/\d{1,2})?$")
MARK = "[GAX]"
SEP = " || "


def merge_comment(old, new):
    """Pone el comentario de GAX al inicio y conserva lo que ya hubiera escrito el usuario en esa queue."""
    old = str(old or "")
    if old.startswith(MARK):
        i = old.find(SEP)
        tail = old[i + len(SEP):] if i >= 0 else ""
    else:
        tail = old
    return new + (SEP + tail if tail else "")


def _upd_queue(q, upd):
    try:
        q.update(**upd)
    except Exception as e:
        if "max-limit" in upd and "limit" in str(e).lower():
            try:
                q.update(**{".id": upd[".id"], "limit-at": "0/0"})
            except Exception:
                pass
            try:
                q.update(**upd)
            except Exception as e2:
                raise Exception(str(e2) + " [Gax 50: ya se intento poner limit-at en 0]")
        else:
            raise


def _same_limit(a, b):
    try:
        return [to_bps(x) for x in str(a).split("/")] == [to_bps(x) for x in str(b).split("/")]
    except Exception:
        return False



# ---------------- v54: cortes que SI cortan (PPP, burst, queues desactivadas) ----------------
def _yes2(v):
    return v in (True, "true", "yes")


def _is_cut(limit):
    return str(limit).replace(" ", "").lower() == "1k/1k"


_BURST_KEYS = ("burst-limit", "burst-threshold", "burst-time")


def _burst_file():
    return os.path.join(DATA, "gax-burst.json")


def _burst_load():
    try:
        with open(_burst_file(), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _burst_store(name, vals=None):
    """Guarda (o borra, si vals es None) el burst que tenia la queue antes de cortarla, para devolverlo al reactivar."""
    d = _burst_load()
    key = str(name).strip().lower()
    if vals is None:
        old = d.pop(key, None)
    else:
        old = None
        d[key] = vals
    try:
        tmp = _burst_file() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False)
        os.replace(tmp, _burst_file())
    except Exception:
        pass
    return old


def _has_burst(r):
    v = str(r.get("burst-limit") or "").replace(" ", "")
    return bool(v) and v not in ("0/0", "0")


_DYN_RE = re.compile(r"^<(?:pppoe|ppp|l2tp|ovpn|sstp|pptp)-(.+)>$", re.I)


def _dyn_base(n):
    """«<pppoe-colegio>» -> «colegio» (nombre del cliente de una queue dinamica PPP); «» si no es de ese tipo."""
    m = _DYN_RE.match(str(n or "").strip())
    return m.group(1).strip().lower() if m else ""


def _ppp_apply(api, queues, name, ip, cut):
    """Clientes PPP (PPPoE, L2TP, SSTP...): su queue es dinamica y no se puede limitar a mano.
    Cortar = desactivar su secret (PPP > Secrets) y cerrar su sesion (PPP > Active Connections).
    Reactivar = volver a activar el secret. Si no tiene secret (por ejemplo RADIUS) se cierra su sesion y se pone una queue
    de corte (1k/1k) arriba de todas. Devuelve None si el cliente no es PPP."""
    low = str(name or "").strip().lower()
    sp = ap = None
    secs, acts = [], []
    try:
        sp = api.path("ppp", "secret")
        secs = [r for r in sp.select(".id", "name", "disabled") if str(r.get("name", "")).strip().lower() == low]
    except Exception:
        secs = []
    try:
        ap = api.path("ppp", "active")
        acts = [r for r in ap.select(".id", "name", "address")
                if str(r.get("name", "")).strip().lower() == low or (ip and ip_of(r.get("address")) == ip)]
    except Exception:
        acts = []
    qname = "gax-corte-" + str(name)
    cutq = [r for r in queues.select(".id", "name") if str(r.get("name", "")) == qname]
    if not secs and not acts and not cutq:
        return None
    try:
        if cut:
            for sc in secs:
                if not _yes2(sc.get("disabled")):
                    sp.update(**{".id": sc[".id"], "disabled": True})
            for ac in acts:
                try:
                    ap.remove(ac[".id"])
                except Exception:
                    pass  # la sesion pudo caerse sola
            if not secs:
                tip = ip or (ip_of(acts[0].get("address")) if acts else "")
                if not IP_RE.match(tip or ""):
                    return {"ok": False, "error": "es un cliente PPP sin secret y no se sabe su IP para cortarlo"}
                if not cutq:
                    first = None
                    try:
                        first = next(iter(queues.select(".id")), {}).get(".id")
                    except Exception:
                        pass
                    nid = queues.add(**{"name": qname, "target": tip, "max-limit": "1k/1k", "comment": MARK + " corte PPP sin secret"})
                    if first:
                        try:
                            queues("move", numbers=nid, destination=first)
                        except Exception:
                            pass
        else:
            for sc in secs:
                if _yes2(sc.get("disabled")):
                    sp.update(**{".id": sc[".id"], "disabled": False})
            for q in cutq:
                queues.remove(q[".id"])
    except Exception as e:
        return {"ok": False, "error": "PPP: " + str(e) + " (el usuario del MikroTik necesita permiso ppp y write)"}
    return {"ok": True, "error": "", "ppp": True}


# ===================== ACTUALIZACIONES AUTOMATICAS (GitHub) =====================
def _upd_base():
    """Donde se guardan las actualizaciones de la pantalla: dentro de la carpeta de datos (portable), no en AppData."""
    return os.path.join(DATA, "pantalla")


UPD_DIR = _upd_base()
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")
RAW = "https://raw.githubusercontent.com/%s/main/%s"
MAX_UPD = 3 * 1024 * 1024
# Version del programa (la parte de Python/.exe). Subela cada vez que publiques un Gax.exe nuevo.
# Es distinta de GAX_V (version de la pantalla/HTML).
NATIVE_V = 71
RUN_V = [0]  # version de la pantalla que se esta mostrando


def html_version(path):
    try:
        with open(path, encoding="utf-8") as f:
            m = re.search(r"GAX_V\s*=\s*(\d+)", f.read(6000))
        return int(m.group(1)) if m else 0
    except OSError:
        return 0


def _upd(name):
    return os.path.join(UPD_DIR, name)


def _clean_notes(a):
    """Novedades de version.json: maximo 12 lineas de 240 caracteres."""
    return [str(x).strip()[:240] for x in (a if isinstance(a, list) else []) if str(x).strip()][:12]


def _jload(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _clear_update():
    for n in ("app.html", "meta.json"):
        try:
            os.remove(_upd(n))
        except OSError:
            pass


def _save_meta(meta):
    with open(_upd("meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f)


def _mark_bad(v):
    os.makedirs(UPD_DIR, exist_ok=True)
    with open(_upd("bad.json"), "w", encoding="utf-8") as f:
        json.dump({"v": v}, f)
    _clear_update()


BUNDLED = [""]


def pick_index(bundled):
    """Elige que pantalla abrir: la actualizada (si es valida y mas nueva) o la que viene en el programa.
    Una actualizacion sin confirmar se prueba como maximo 2 veces; si no abre bien, se descarta."""
    BUNDLED[0] = bundled
    bv = html_version(bundled)
    meta = _jload(_upd("meta.json"))
    app_p = _upd("app.html")
    if not meta or not os.path.exists(app_p):
        return bundled, bv
    try:
        v = int(meta.get("v") or 0)
        if v <= bv:
            _clear_update()
            return bundled, bv
        with open(app_p, "rb") as f:
            data = f.read()
        if hashlib.sha256(data).hexdigest() != meta.get("sha") or html_version(app_p) != v:
            _clear_update()
            return bundled, bv
        if not meta.get("ok"):
            n = int(meta.get("n") or 0)
            if n >= 2:
                _mark_bad(v)
                return bundled, bv
            meta["n"] = n + 1
            _save_meta(meta)
        return app_p, v
    except Exception:
        _clear_update()
        return bundled, bv


def _http_get(url):
    req = urllib.request.Request(url + "?t=%d" % time.time(), headers={"User-Agent": "Gax"})
    with urllib.request.urlopen(req, timeout=15) as r:
        data = r.read(MAX_UPD + 1)
    if len(data) > MAX_UPD:
        raise ValueError("archivo demasiado grande")
    return data


# ---- aviso de programa nuevo (Gax.exe): solo avisa, NUNCA descarga ni ejecuta nada ----
class NotReady(Exception):
    """La version nueva todavia no esta completa en GitHub (los archivos no coinciden con version.json)."""


NOT_READY_MSG = "La versión nueva todavía se está publicando en GitHub. Prueba de nuevo en unos minutos."
UPD_ST = {"phase": "idle", "label": "", "done": 0, "total": 0, "result": None}  # avance para la barra de descarga


def _match_variant(data, sha):
    """Devuelve los bytes que coinciden con el SHA-256 de version.json (con saltos de linea LF o CRLF), o None."""
    lf = data.replace(b"\r\n", b"\n")
    for d in (data, lf, lf.replace(b"\n", b"\r\n")):
        if hashlib.sha256(d).hexdigest() == sha:
            return d
    return None


def do_check_update(repo_in=None, mode=None):
    """mode='check': solo mira si hay una version nueva y devuelve lo que trae (no descarga nada).
    mode='install' (o sin modo, como las pantallas viejas): descarga y deja lista la version nueva."""
    cur = RUN_V[0]
    c = load_cfg()
    if repo_in is not None:
        repo_in = str(repo_in).strip()
        if repo_in and not REPO_RE.match(repo_in):
            return {"ok": False, "state": "error", "v": cur, "msg": "El repositorio debe verse como usuario/gax-panel"}
        c["repo"] = repo_in
        save_cfg(c)
    repo = str(c.get("repo") or "").strip()
    if not repo:
        return {"ok": True, "state": "off", "v": cur, "msg": "Escribe tu usuario/repositorio de GitHub para activar las actualizaciones."}
    if not REPO_RE.match(repo):
        return {"ok": False, "state": "error", "v": cur, "msg": "El repositorio debe verse como usuario/gax-panel"}
    try:
        meta = json.loads(_http_get(RAW % (repo, "version.json")).decode("utf-8"))
        v = int(meta["v"])
        sha = str(meta["win"]).lower()
        if v <= 0 or not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise ValueError("version.json no es valido")
        nat = meta.get("program") if isinstance(meta.get("program"), dict) else {}
        nmin = int(meta.get("native_min") or 0)
        prog_v = int(nat.get("v") or 0)
        prog_new = prog_v > NATIVE_V and FROZEN
        prog_msg = ("Hay un programa nuevo (Gax.exe versión %d). Descárgalo desde https://github.com/%s/releases/latest" % (prog_v, repo))
        need_msg = "Hay una versión nueva que necesita actualizar el programa (Gax.exe). Descárgala desde https://github.com/%s/releases/latest" % repo
        prog_url = ("https://github.com/%s/releases/latest" % repo) if (prog_new or nmin > NATIVE_V) else ""

        def P(d):
            # si hay un programa nuevo, la pantalla ofrece un boton que abre la pagina de descarga
            return dict(d, prog_url=prog_url, prog_v=prog_v) if prog_url else d

        staged = int((_jload(_upd("meta.json")) or {}).get("v") or 0) if os.path.exists(_upd("app.html")) else 0
        bad = int((_jload(_upd("bad.json")) or {}).get("v") or 0)

        if mode == "check":
            # la pantalla nueva solo sirve si este programa ya trae lo que ella necesita
            html_new = nmin <= NATIVE_V and v > cur and v > bad
            if not html_new:
                if prog_new:
                    return P({"ok": True, "state": "none", "v": cur, "msg": prog_msg})
                if nmin > NATIVE_V:
                    return P({"ok": True, "state": "none", "v": cur, "msg": need_msg})
                if v <= cur:
                    return {"ok": True, "state": "none", "v": cur, "msg": "Estás al día (versión %d)." % cur}
                return {"ok": True, "state": "none", "v": cur, "msg": "La versión %d falló antes. Esperando una más nueva." % v}
            return P({"ok": True, "state": "available", "v": max(v, cur), "cur": cur,
                      "notes": _clean_notes(meta.get("notes")), "restart": False, "staged": staged >= v})

        def fin(d):
            # si ademas hay un programa nuevo, solo se avisa (el usuario lo descarga a mano de GitHub)
            if prog_new:
                if d.get("state") == "ready":
                    d = dict(d, msg=((d.get("msg") or "") + " " + prog_msg).strip())
                elif d.get("state") == "none":
                    d = dict(d, msg=prog_msg)
            return P(d)

        if nmin > NATIVE_V:
            # esta pantalla necesita un programa mas nuevo: no se aplica hasta que el .exe se actualice
            return fin({"ok": True, "state": "none", "v": cur, "msg": need_msg})
        if v <= cur:
            return fin({"ok": True, "state": "none", "v": cur, "msg": "Estás al día (versión %d)." % cur})
        if v <= bad:
            return fin({"ok": True, "state": "none", "v": cur, "msg": "La versión %d falló antes. Esperando una más nueva." % v})
        if staged >= v:
            if mode == "install":
                return fin({"ok": True, "state": "ready", "v": v, "msg": "Versión %d lista. Se aplica al reabrir la app." % v})
            return fin({"ok": True, "state": "none", "v": cur, "msg": "Estás al día (versión %d)." % cur})
        data = None
        for i in range(2):  # una segunda vez por si GitHub todavia estaba publicando
            data = _match_variant(_http_get(RAW % (repo, "win.html")), sha)
            if data is not None:
                break
            if i == 0:
                time.sleep(1.5)
        if data is None:
            raise NotReady(NOT_READY_MSG)
        text = data.decode("utf-8")
        m = re.search(r"GAX_V\s*=\s*(\d+)", text[:6000])
        if not m or int(m.group(1)) != v or "</html>" not in text:
            raise ValueError("archivo no valido")
        os.makedirs(UPD_DIR, exist_ok=True)
        _clear_update()
        tmp = _upd("app.tmp")
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, _upd("app.html"))
        _save_meta({"v": v, "sha": sha})
        return fin({"ok": True, "state": "ready", "v": v, "msg": "Versión %d lista. Se aplica al reabrir la app." % v})
    except NotReady as e:
        return {"ok": False, "state": "error", "v": cur, "msg": str(e)}
    except Exception as e:
        return {"ok": False, "state": "error", "v": cur, "msg": "No se pudo actualizar: " + str(e)}


def _pc_user():
    """Usuario propio de esta PC en el MikroTik (gax-nombredelpc), para no pisar la clave del «gax» de otra PC."""
    h = re.sub(r"[^a-z0-9]", "", (socket.gethostname() or "").lower())[:12] or "pc"
    return "gax-" + h


VPN_IF = "gax-vpn"


def _vpn_ip(s):
    p = str(s).split(".")
    if len(p) != 4:
        return None
    n = 0
    for x in p:
        if not x.isdigit() or len(x) > 3 or int(x) > 255:
            return None
        n = n * 256 + int(x)
    return n


def _vpn_dot(n):
    return ".".join(str((n >> s) & 255) for s in (24, 16, 8, 0))


def _vpn_cidr(s):
    a, _, b = str(s or "").strip().partition("/")
    ip = _vpn_ip(a)
    if ip is None:
        return None
    bits = 32 if b == "" else (int(b) if b.isdigit() else -1)
    if bits < 0 or bits > 32:
        return None
    size = 1 << (32 - bits)
    return {"ip": ip, "bits": bits, "size": size, "net": ip // size * size}


def _vpn_private(h):
    n = _vpn_ip(h)
    if n is None:
        return False
    a, b = n >> 24, (n >> 16) & 255
    return a in (10, 127) or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168) or (a == 169 and b == 254) or (a == 100 and 64 <= b <= 127)


def _vpn_name(s, kind="celular"):
    return re.sub(r"[^A-Za-z0-9 _.\-]", "", str(s or "")).strip()[:24] or ("mi-pc" if kind == "pc" else "celular")


def _vpn_kind(d):
    return "pc" if str((d or {}).get("kind") or "").lower() == "pc" else "celular"


def _vpn_host(s):
    s = re.sub(r"^[a-z]+://", "", str(s or "").strip(), flags=re.I).split("/")[0].strip()
    if s.count(":") == 1:
        s = s.split(":")[0]
    return s if re.match(r"^[A-Za-z0-9][A-Za-z0-9.\-]*$", s) else ""


def _vpn_file(name):
    n = re.sub(r"[^A-Za-z0-9_.\-]+", "-", "gax-" + str(name))[:15]
    return re.sub(r"[-.]+$", "", n) + ".conf"


def _vpn_b64(x):
    return bool(re.match(r"^[A-Za-z0-9+/]{43}=$", str(x or "").strip()))


def _vpn_endpoint(api, want, steps):
    h = _vpn_host(want)
    if h:
        return h
    cl = {}
    try:
        rows = list(api.path("ip", "cloud"))
        cl = dict(rows[0]) if rows else {}
    except Exception:
        cl = {}
    if cl.get("dns-name"):
        return cl["dns-name"]
    try:
        tuple(api("/ip/cloud/set", **{"ddns-enabled": "yes"}))
        try:
            tuple(api("/ip/cloud/force-update"))
        except Exception:
            pass
        for i in range(6):
            time.sleep(1.5)
            rows = list(api.path("ip", "cloud"))
            x = dict(rows[0]) if rows else {}
            if x.get("dns-name"):
                steps.append("Activé IP > Cloud para tener una dirección fija")
                return x["dns-name"]
            if i == 5 and x.get("public-address") and not _vpn_private(x["public-address"]):
                return x["public-address"]
    except Exception:
        pass
    pa = cl.get("public-address")
    return pa if pa and not _vpn_private(pa) else ""


def _vpn_allow_service(sp, svc, nstr):
    """Deja que el servicio (www, api...) acepte conexiones desde la red de la VPN. Devuelve el puerto del servicio."""
    sv = next((dict(r) for r in sp if r.get("name") == svc), None)
    if not sv:
        return None
    try:
        port = int(sv.get("port") or 0)
    except ValueError:
        port = 0
    body = {}
    if sv.get("disabled") in (True, "true", "yes"):
        body["disabled"] = False
    av = str(sv.get("address") or "").strip()
    if av and nstr not in [x.strip() for x in av.split(",")]:
        body["address"] = av + "," + nstr
    if body:
        body[".id"] = sv[".id"]
        sp.update(**body)
    return port


def _vpn_setup(api, d):
    kind = _vpn_kind(d)
    name = _vpn_name(d.get("name"), kind)
    tag = "gax-vpn " + name
    steps, warns = [], []
    cpub = str(d.get("clientPub") or "").strip()
    if not _vpn_b64(cpub):
        return {"ok": False, "msg": "No se pudo preparar la llave de seguridad. Vuelve a intentarlo."}
    res = list(api.path("system", "resource"))
    ver = str((res[0] if res else {}).get("version") or "7")
    try:
        major = int(ver.split(".")[0])
    except ValueError:
        major = 7
    if major < 7:
        return {"ok": False, "msg": "La VPN WireGuard necesita RouterOS 7 o mayor. Tu MikroTik tiene la versión " + ver + "."}
    endpoint = _vpn_endpoint(api, d.get("endpoint"), steps)
    if not endpoint:
        return {"ok": False, "need": "endpoint", "msg": "No pude saber la dirección de internet de tu MikroTik. Escríbela en el campo «Dirección de tu MikroTik desde internet» (la misma que usas en Winbox desde afuera) y vuelve a tocar «Crear VPN»."}
    if _vpn_private(endpoint):
        return {"ok": False, "need": "endpoint", "msg": "«" + endpoint + "» es una dirección de red interna y no sirve desde lejos. Escribe en el campo «Dirección de tu MikroTik desde internet» la dirección pública (la que usas en Winbox desde afuera)."}
    wg = api.path("interface", "wireguard")
    ifs = [dict(r) for r in wg]
    mine = next((x for x in ifs if x.get("name") == VPN_IF), None)
    if mine:
        try:
            port = int(mine.get("listen-port") or 13231)
        except ValueError:
            port = 13231
        if mine.get("disabled") in (True, "true", "yes"):
            wg.update(**{".id": mine[".id"], "disabled": False})
    else:
        used = set(str(x.get("listen-port")) for x in ifs)
        try:
            port = int(d.get("port") or 13231)
        except (TypeError, ValueError):
            port = 13231
        while str(port) in used:
            port += 1
        wg.add(**{"name": VPN_IF, "listen-port": str(port), "comment": "gax-vpn"})
        mine = next((dict(r) for r in api.path("interface", "wireguard") if r.get("name") == VPN_IF), None)
        steps.append("Creé la interfaz WireGuard «" + VPN_IF + "» (puerto " + str(port) + ")")
    server_pub = (mine or {}).get("public-key")
    if not server_pub:
        return {"ok": False, "msg": "El MikroTik no devolvió la llave pública de la VPN. Intenta de nuevo."}
    addrs = [dict(r) for r in api.path("ip", "address")]
    ours = next((x for x in addrs if x.get("interface") == VPN_IF), None)
    net = None
    if ours:
        net = _vpn_cidr(ours.get("address"))
    if not net:
        others = [c for c in (_vpn_cidr(x.get("address")) for x in addrs) if c]
        for k in range(99, 79, -1):
            cand = _vpn_cidr("10.%d.0.0/24" % k)
            if not any(o["net"] < cand["net"] + cand["size"] and cand["net"] < o["net"] + o["size"] for o in others):
                net = cand
                break
        if not net:
            return {"ok": False, "msg": "No encontré un rango de red libre para la VPN (probé 10.99.0.0 a 10.80.0.0)."}
        api.path("ip", "address").add(address=_vpn_dot(net["net"] + 1) + "/" + str(net["bits"]), interface=VPN_IF, comment="gax-vpn")
        net = {"ip": net["net"] + 1, "bits": net["bits"], "size": net["size"], "net": net["net"]}
        steps.append("Le puse la dirección " + _vpn_dot(net["ip"]) + "/" + str(net["bits"]) + " a la VPN")
    server_ip = _vpn_dot(net["ip"])
    pp = api.path("interface", "wireguard", "peers")
    peers = [dict(r) for r in pp]
    olds = [x for x in peers if x.get("comment") == tag]
    for o in olds:
        pp.remove(o[".id"])
    if olds:
        steps.append("Reemplacé la VPN anterior llamada «" + name + "»")
    taken = {net["ip"]}
    for x in peers:
        if x in olds:
            continue
        for s in str(x.get("allowed-address") or "").split(","):
            c = _vpn_cidr(s)
            if c:
                taken.add(c["ip"])
    cip = 0
    h = net["net"] + 2
    while h < net["net"] + net["size"] - 1 and h < net["net"] + 250:
        if h not in taken:
            cip = h
            break
        h += 1
    if not cip:
        return {"ok": False, "msg": "La VPN ya tiene demasiados celulares. Quita alguno que no uses."}
    pp.add(**{"interface": VPN_IF, "public-key": cpub, "allowed-address": _vpn_dot(cip) + "/32", "comment": tag})
    steps.append("Agregué «" + name + "» con la dirección " + _vpn_dot(cip))
    fwp = api.path("ip", "firewall", "filter")
    fw = [dict(r) for r in fwp if r.get("chain") == "input"]
    first = next((x for x in fw if not str(x.get("comment") or "").startswith("gax-vpn") and x.get("dynamic") not in (True, "true")), None)

    def add_top(body):
        b2 = dict(body)
        if first:
            b2["place-before"] = first[".id"]
        try:
            fwp.add(**b2)
        except Exception:
            b2.pop("place-before", None)
            made = fwp.add(**b2)
            if first and made:
                try:
                    tuple(api("/ip/firewall/filter/move", **{"numbers": made, "destination": first[".id"]}))
                except Exception:
                    warns.append("Revisa en Winbox (IP > Firewall) que las reglas «gax-vpn» estén arriba de las reglas drop.")

    fu = next((x for x in fw if x.get("comment") == "gax-vpn udp"), None)
    if fu:
        if str(fu.get("dst-port")) != str(port) or fu.get("disabled") in (True, "true", "yes"):
            fwp.update(**{".id": fu[".id"], "dst-port": str(port), "disabled": False})
    else:
        add_top({"chain": "input", "action": "accept", "protocol": "udp", "dst-port": str(port), "comment": "gax-vpn udp"})
        steps.append("Abrí el puerto UDP " + str(port) + " en el firewall")
    if not any(x.get("comment") == "gax-vpn acceso" for x in fw):
        add_top({"chain": "input", "action": "accept", "in-interface": VPN_IF, "comment": "gax-vpn acceso"})
        steps.append("Permití entrar a Gax por la VPN")
    wport, aport = 80, 8728
    nstr = _vpn_dot(net["net"]) + "/" + str(net["bits"])
    try:
        sp = api.path("ip", "service")
        got = _vpn_allow_service(sp, "www", nstr)
        if got:
            wport = got
        steps.append("Permití el puerto web de Gax desde la VPN")
    except Exception:
        warns.append("No pude revisar IP > Services > www. Revisa que esté activo y que «Available From» incluya " + nstr + ".")
    if kind == "pc":
        # la PC se conecta por el API (puerto 8728), no por la web: sin esto la VPN levanta pero Gax no entra
        try:
            sp = api.path("ip", "service")
            got = _vpn_allow_service(sp, "api", nstr)
            if got:
                aport = got
            steps.append("Permití el API de Gax (puerto " + str(aport) + ") desde la VPN")
        except Exception:
            warns.append("No pude revisar IP > Services > api. Revisa que esté activo y que «Available From» incluya " + nstr + ".")
    return {"ok": True, "kind": kind, "name": name, "ip": _vpn_dot(cip), "serverIp": server_ip, "serverPub": server_pub, "endpoint": endpoint, "port": port, "wport": wport, "aport": aport, "steps": steps, "warns": warns}


# ---------- Soporte remoto: el cliente pega un codigo y Gax hace todo por API (sin Winbox) ----------
SUP_USER = "gax-soporte"
SUP_MSG_CODE = "El codigo no es valido. Pidele a tu tecnico que lo genere otra vez y pegalo completo."


def _sup_b64e(o):
    raw = json.dumps(o, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _sup_b64d(s):
    s = str(s or "")
    return json.loads(base64.urlsafe_b64decode(s + "=" * (-len(s) % 4)).decode("utf-8"))


def _sup_parse(code):
    """Lee el codigo GAX-S1-... del tecnico. Devuelve (ip, clave) o lanza ValueError con un texto simple."""
    t = re.sub(r"\s+", "", str(code or ""))
    m = re.match(r"^GAX-S1-([A-Za-z0-9_\-]{10,300})$", t)
    if not m:
        raise ValueError(SUP_MSG_CODE)
    try:
        o = _sup_b64d(m.group(1))
        ip, pw = str(o.get("i") or ""), str(o.get("p") or "")
    except Exception:
        raise ValueError(SUP_MSG_CODE)
    if "/" in ip or _vpn_ip(ip) is None or not re.match(r"^[A-Za-z0-9]{12,32}$", pw):
        raise ValueError(SUP_MSG_CODE)
    return ip, pw


def _sup_yes(v):
    return v in (True, "true", "yes")


def _sup_timeout(api, secs):
    """Firmar un certificado puede tardar mas que los 8 s normales: alarga la espera solo en esta conexion."""
    try:
        api.protocol.transport.sock.settimeout(secs)
    except Exception:
        pass


def _sup_host(api):
    """Direccion por la que el tecnico puede llegar a este MikroTik. Solo lee: no cambia IP > Cloud. Devuelve (host, adivinada)."""
    try:
        rows = list(api.path("ip", "cloud"))
        cl = dict(rows[0]) if rows else {}
    except Exception:
        cl = {}
    if cl.get("dns-name"):
        return str(cl["dns-name"]), False
    pa = str(cl.get("public-address") or "")
    if pa and _vpn_ip(pa) is not None and not _vpn_private(pa):
        return pa, False
    try:  # sin IP > Cloud: la IP publica de esta PC casi siempre es la del MikroTik (misma red)
        with urllib.request.urlopen("https://api.ipify.org", timeout=6) as r:
            ip = r.read().decode("ascii", "ignore").strip()
        if _vpn_ip(ip) is not None and not _vpn_private(ip):
            return ip, True
    except Exception:
        pass
    return "", False


def _sup_wait_signed(api, name, secs=40):
    end = time.time() + secs
    while True:
        for r in [dict(x) for x in api.path("certificate")]:
            if r.get("name") == name and (_sup_yes(r.get("private-key")) or r.get("fingerprint")):
                return True
        if time.time() >= end:
            return False
        time.sleep(1)


def _sup_sign(api, name, ca=None):
    row = next((dict(x) for x in api.path("certificate") if x.get("name") == name), None)
    if not row:
        raise RuntimeError("no encontre el certificado " + name)
    last = None
    for key in (".id", "numbers", "number"):  # segun la version de RouterOS el item se nombra de una u otra forma
        args = {key: row[".id"]}
        if ca:
            args["ca"] = ca
        try:
            tuple(api("/certificate/sign", **args))
            last = None
            break
        except Exception as e:  # noqa: BLE001
            last = e
            low = str(e).lower()
            if not ("expected end of command" in low or "unknown parameter" in low or "no such item" in low or "input does not match" in low):
                break
    if last is not None:
        raise last
    if not _sup_wait_signed(api, name):
        raise RuntimeError("el MikroTik no termino de firmar " + name)


def _sup_make_certs(api, steps):
    """Crea gax-ca y gax-ssl (firmado con ella). Siempre desde cero: una plantilla a medias nunca sirve."""
    cp = api.path("certificate")
    for r in [dict(x) for x in cp]:
        if r.get("name") in ("gax-ssl", "gax-ca"):
            try:
                cp.remove(r[".id"])
            except Exception:
                pass
    cp.add(**{"name": "gax-ca", "common-name": "gax-ca", "days-valid": "3650", "key-usage": "key-cert-sign,crl-sign"})
    _sup_sign(api, "gax-ca")
    cp.add(**{"name": "gax-ssl", "common-name": "gax-ssl", "days-valid": "3650",
              "key-usage": "digital-signature,key-encipherment,tls-server"})
    _sup_sign(api, "gax-ssl", "gax-ca")
    steps.append("Cree el certificado de seguridad")


def _sup_verify(api, A, cert_ok):
    """Despues de configurar el soporte, vuelve a leer el MikroTik y avisa de lo que NO quedo: antes un paso fallido pasaba en silencio."""
    bad = []
    try:
        sv = next((dict(x) for x in api.path("ip", "service")
                   if x.get("name") == "api-ssl" and x.get("dynamic") not in (True, "true", "yes")), None)
        if not sv:
            return ["No pude comprobar el servicio api-ssl."]
        if _sup_yes(sv.get("disabled")):
            bad.append("El API cifrado (api-ssl) sigue desactivado: actívalo en IP > Services.")
        if A not in [x.strip() for x in str(sv.get("address") or "").split(",")]:
            bad.append("api-ssl no quedó permitido para la IP %s (IP > Services > api-ssl > Available From)." % A)
        if cert_ok and str(sv.get("certificate") or "") != "gax-ssl":
            bad.append("api-ssl no tiene el certificado gax-ssl. Sin él la conexión falla: en IP > Services > api-ssl elige el certificado gax-ssl.")
        rule = [x for x in api.path("ip", "firewall", "filter")
                if x.get("comment") == "gax-soporte" and x.get("chain") == "input"]
        if not rule:
            bad.append("Falta la regla «gax-soporte» en IP > Firewall (chain input, tcp, puerto 8729, desde %s), arriba de los drop." % A)
        elif _sup_yes(rule[0].get("disabled")):
            bad.append("La regla «gax-soporte» del firewall está desactivada: actívala.")
    except Exception as e:  # noqa: BLE001
        bad.append("No pude comprobar la configuración final (%s)." % why(e))
    return bad


class Api:
    def router_push(self, items):
        """Refleja los clientes en Winbox: crea la simple queue (si falta y hay IP) y escribe el comentario."""
        if not isinstance(items, list):
            return {"results": []}
        results = []
        try:
            api = connect(load_cfg())
        except Exception as e:
            return {"error": "no se pudo conectar al MikroTik: " + why(e)}
        try:
            q = api.path("queue", "simple")
            rows = {}
            byip, dynn, dynip, low = {}, set(), set(), {}
            dynbase = set()
            for r in q.select(".id", "name", "target", "max-limit", "comment", "dynamic"):
                if str(r.get("name") or "").startswith("gax-corte-"):
                    continue
                if r.get("name") and r["name"] not in rows:
                    rows[r["name"]] = r
                if r.get("name") and r.get("dynamic") in (True, "true", "yes"):
                    dynn.add(r["name"])
                    if _dyn_base(r["name"]):
                        dynbase.add(_dyn_base(r["name"]))
                    if ip_of(r.get("target")):
                        dynip.add(ip_of(r.get("target")))
                if r.get("name") and r.get("dynamic") not in (True, "true", "yes"):
                    low.setdefault(str(r["name"]).strip().lower(), r)
                    k = ip_of(r.get("target"))
                    if k and k not in byip:
                        byip[k] = r
            for it in items:
                name = str(it.get("queue", "")).strip()
                old = str(it.get("old", "")).strip()
                res = {"id": it.get("id"), "queue": name, "ok": False, "skip": False, "action": "", "error": ""}
                results.append(res)
                try:
                    ip = str(it.get("ip", "")).strip()
                    limit = str(it.get("limit", "")).strip()
                    comment = str(it.get("comment", ""))[:200]
                    limit_ok = bool(LIMIT_RE.match(limit)) and all(float(p[:-1]) > 0 for p in limit.split("/"))
                    if ip and not IP_RE.match(ip):
                        res["error"] = "IP invalida"
                        res["skip"] = True
                        continue
                    target = (ip if "/" in ip else ip + "/32") if ip else ""
                    row = rows.get(name) or low.get(name.lower())
                    if row is None and old and old != name and old in rows:
                        r2 = rows[old]
                        q.update(**{".id": r2[".id"], "name": name})
                        r2["name"] = name
                        rows[name] = r2
                        del rows[old]
                        row = r2
                    if row is None and target:
                        r3 = byip.get(ip_of(target))
                        if r3 is not None and r3.get("name") != name and r3.get(".id"):
                            q.update(**{".id": r3[".id"], "name": name})
                            rows.pop(r3["name"], None)
                            r3["name"] = name
                            rows[name] = r3
                            row = r3
                    if row is None and (limit.replace(" ", "") == "1k/1k" or name in dynn or name.lower() in dynbase or (target and ip_of(target) in dynip)):
                        res["error"] = "no se creo otra queue: ya tiene una o esta cortado"
                        res["skip"] = True
                        continue
                    if row is None:
                        if not target:
                            res["error"] = "sin IP: no se creo la queue en Winbox"
                            res["skip"] = True
                            continue
                        if not limit_ok:
                            res["error"] = "sin plan: no se creo la queue en Winbox"
                            res["skip"] = True
                            continue
                        q.add(**{"name": name, "target": target, "max-limit": limit, "comment": comment})
                        res["ok"], res["action"] = True, "creada"
                        continue
                    upd = {}
                    new_c = merge_comment(row.get("comment"), comment)
                    if new_c != str(row.get("comment") or ""):
                        upd["comment"] = new_c
                    if it.get("setIp") and target and ip_of(row.get("target")) != ip_of(target):
                        upd["target"] = target
                    if it.get("setLimit") and limit_ok and not _same_limit(row.get("max-limit", ""), limit):
                        upd["max-limit"] = limit
                    if upd:
                        upd[".id"] = row[".id"]
                        _upd_queue(q, upd)
                        res["action"] = "actualizada"
                    else:
                        res["action"] = "sin cambios"
                    res["ok"] = True
                except Exception as e:
                    res["error"] = str(e)
        except Exception as e:
            return {"error": "no se pudo leer el MikroTik: " + str(e)}
        finally:
            try:
                api.close()
            except Exception:
                pass
        return {"results": results}

    def router_delete(self, names):
        """Borra de Winbox la simple queue de un cliente borrado. Solo si hay exactamente una con ese nombre."""
        if not isinstance(names, list):
            return {"results": []}
        try:
            api = connect(load_cfg())
        except Exception as e:
            return {"error": "no se pudo conectar al MikroTik: " + why(e)}
        results = []
        try:
            q = api.path("queue", "simple")
            rows = {}
            for r in q.select(".id", "name", "dynamic"):
                if r.get("dynamic") in (True, "true", "yes") or not r.get("name"):
                    continue
                rows.setdefault(r["name"], []).append(r)
            for n in names:
                name = str(n).strip()
                res = {"queue": name, "ok": False, "action": "", "error": ""}
                results.append(res)
                try:
                    found = rows.get(name, [])
                    if not name:
                        res["error"] = "nombre vacio"
                    elif not found:
                        res["ok"], res["action"] = True, "no existia"
                    elif len(found) > 1:
                        res["error"] = "hay %d queues con ese nombre; borrala a mano en Winbox" % len(found)
                    else:
                        q.remove(found[0][".id"])
                        res["ok"], res["action"] = True, "borrada"
                except Exception as e:
                    res["error"] = str(e)
        except Exception as e:
            return {"error": "no se pudo leer el MikroTik: " + str(e)}
        finally:
            try:
                api.close()
            except Exception:
                pass
        return {"results": results}

    def router_clean(self, items):
        """v70: deja el MikroTik sin rastro de Gax para los clientes dados.
        - Quita las queues de corte «gax-corte-NOMBRE».
        - Cliente PPP (PPPoE...): borra su queue simple «[GAX]» duplicada (la dinamica <pppoe-NOMBRE> la maneja el perfil y no se toca).
        - Cliente normal: quita el comentario [GAX] y conserva lo que haya escrito el usuario; la velocidad (max-limit) se queda.
        - Si estaba cortado: devuelve su plan a la queue y reactiva su secret PPP.
        Solo toca queues cuyo comentario empieza con [GAX]; las demas no se tocan."""
        if not isinstance(items, list):
            return {"results": []}
        try:
            api = connect(load_cfg())
        except Exception as e:
            return {"error": "no se pudo conectar al MikroTik: " + why(e)}
        results = []
        try:
            q = api.path("queue", "simple")
            stat, dynb = [], set()
            for r in q.select(".id", "name", "target", "max-limit", "comment", "dynamic", "disabled"):
                if _yes2(r.get("dynamic")):
                    b = _dyn_base(r.get("name"))
                    if b:
                        dynb.add(b)
                elif r.get("name"):
                    stat.append(r)
            sp, secs, acts = None, {}, set()
            try:
                sp = api.path("ppp", "secret")
                for r in sp.select(".id", "name", "disabled"):
                    secs.setdefault(str(r.get("name", "")).strip().lower(), []).append(r)
            except Exception:
                sp = None
            try:
                for r in api.path("ppp", "active").select("name"):
                    acts.add(str(r.get("name", "")).strip().lower())
            except Exception:
                pass
            for it in items:
                name = str(it.get("queue", "")).strip()
                low = name.lower()
                ip = ip_of(it.get("ip", ""))
                limit = str(it.get("limit", "")).strip()
                cut = bool(it.get("cut"))
                limit_ok = bool(LIMIT_RE.match(limit)) and all(float(p[:-1]) > 0 for p in limit.split("/"))
                res = {"queue": name, "ok": False, "action": "", "error": ""}
                results.append(res)
                if not name:
                    res["error"] = "nombre vacio"
                    continue
                try:
                    did = []
                    is_ppp = low in dynb or low in secs or low in acts
                    for r in list(stat):
                        rn = str(r.get("name") or "")
                        if rn == "gax-corte-" + name:
                            q.remove(r[".id"])
                            stat.remove(r)
                            did.append("queue de corte quitada")
                    mine = [r for r in stat if not str(r.get("name") or "").startswith("gax-corte-")
                            and (str(r.get("name") or "").strip().lower() == low or (ip and ip_of(r.get("target")) == ip))
                            and str(r.get("comment") or "").startswith(MARK)]
                    for r in mine:
                        if is_ppp:
                            q.remove(r[".id"])
                            stat.remove(r)
                            _burst_store(name, None)
                            did.append("queue [GAX] duplicada borrada")
                            continue
                        upd = {".id": r[".id"]}
                        c = str(r.get("comment") or "")
                        i = c.find(SEP)
                        upd["comment"] = c[i + len(SEP):] if i >= 0 else ""
                        if cut and limit_ok and _is_cut(r.get("max-limit", "")):
                            upd["max-limit"] = limit
                            if _yes2(r.get("disabled")):
                                upd["disabled"] = False
                        _upd_queue(q, upd)
                        old = _burst_store(name, None)
                        if old and all(old.get(k2) for k2 in _BURST_KEYS):
                            try:
                                q.update(**dict({k2: old[k2] for k2 in _BURST_KEYS}, **{".id": r[".id"]}))
                            except Exception:
                                pass
                        did.append("comentario [GAX] quitado")
                    if cut and sp is not None:
                        for sc in secs.get(low, []):
                            if _yes2(sc.get("disabled")):
                                sp.update(**{".id": sc[".id"], "disabled": False})
                                did.append("secret PPP reactivado")
                    res["ok"] = True
                    res["action"] = ", ".join(did) if did else "nada que limpiar"
                except Exception as e:
                    res["error"] = str(e)
        except Exception as e:
            return {"error": "no se pudo leer el MikroTik: " + str(e)}
        finally:
            try:
                api.close()
            except Exception:
                pass
        return {"results": results}

    def get_config(self):
        c = load_cfg()
        return {
            "host": c["host"], "port": c["port"], "user": c["user"],
            "has_pass": bool(c["pass"]), "configured": _signed(c),
            "sync": bool(c.get("sync", True)), "repo": str(c.get("repo") or ""),
            "data_dir": DATA, "portable": FROZEN, "native_v": NATIVE_V,
            "host2": str(c.get("host2") or ""), "port2": c.get("port2") or "", "net": _NET["last"],
        }

    def diag(self):
        """«Probar conexion»: prueba la direccion de casa y la de lejos a la vez y dice cual responde."""
        c = load_cfg()
        rows = probe_hosts(c)
        return {"ok": True, "rows": rows, "hasRemote": len(rows) > 1, "last": _NET["last"]}

    def check_router(self, d):
        """Paso 1 del asistente: solo comprueba que se puede entrar al MikroTik con esa IP, usuario y clave."""
        d = d or {}
        c = dict(load_cfg())
        c["host"] = str(d.get("host") or c["host"]).strip()
        c.pop("host2", None)
        c["user"] = str(d.get("user") or "admin").strip()
        c["pass"] = str(d.get("pass") or "")
        try:
            a = connect(c)
            try:
                next(iter(a.path("system", "identity")), None)
            finally:
                a.close()
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "msg": why(e)}

    def support_check(self, d):
        """El tecnico prueba la conexion al MikroTik del cliente paso a paso (puerto, conexion segura, usuario) y dice
        EXACTAMENTE donde se corta. Solo usa el puerto cifrado 8729, sin probar el 8728 (que nunca esta abierto desde fuera)."""
        d = d or {}
        host = _clean_host(d.get("host"))[0]
        pw = str(d.get("pass") or "")
        user = str(d.get("user") or SUP_USER).strip() or SUP_USER
        if not host or not re.match(r"^[A-Za-z0-9][A-Za-z0-9.\-]*$", host):
            return {"ok": False, "msg": "La direccion del MikroTik de tu cliente no es valida."}
        port = 8729
        t0 = time.time()
        try:  # paso 1: el puerto responde?
            s = socket.create_connection((host, port), timeout=10)
            s.close()
        except socket.gaierror:
            return {"ok": False, "step": "dns", "msg": "No encuentro la direccion «%s». Revisa que el codigo este completo o que el nombre este bien escrito." % host}
        except (socket.timeout, TimeoutError):
            return {"ok": False, "step": "port", "msg": ("El puerto 8729 de tu cliente no responde. Revisa: 1) que tu IP publica sea la que pusiste al crear el codigo "
                    "(si cambio, genera un codigo nuevo); 2) que el MikroTik de tu cliente tenga IP publica (si esta detras de otro router o de CGNAT, "
                    "hay que abrir el puerto 8729 en ese router); 3) que tu cliente ya haya tocado «Activar soporte» y haya terminado; "
                    "4) que en el MikroTik del cliente exista la regla «gax-soporte» en IP > Firewall, arriba de los drop (sin ella el firewall descarta el puerto y parece que no responde).")}
        except ConnectionRefusedError:
            return {"ok": False, "step": "port", "msg": ("Llegue al MikroTik de tu cliente pero el puerto 8729 esta cerrado. Casi siempre es que tu cliente "
                    "todavia no toco «Activar soporte» (o ya lo quito). Pidele que lo active y espera a que le salga «Soporte activado».")}
        except OSError as e:
            return {"ok": False, "step": "port", "msg": "No pude abrir el puerto 8729 de tu cliente: " + why(e)}
        last = None
        for attempt in range(3):  # el certificado nuevo a veces tarda unos segundos en quedar listo
            try:
                a = _open({"host": host, "user": user, "pass": pw}, port, True, timeout=15)
                try:
                    next(iter(a.path("system", "identity")), None)
                finally:
                    a.close()
                return {"ok": True, "ms": int((time.time() - t0) * 1000)}
            except Exception as e:  # noqa: BLE001
                last = e
                if "cannot log in" in str(e).lower() or "invalid user" in str(e).lower():
                    return {"ok": False, "step": "login", "msg": "El puerto responde pero el usuario o la clave no sirven. Genera un codigo nuevo y pidele a tu cliente que lo active otra vez."}
                time.sleep(3)
        return {"ok": False, "step": "tls", "msg": "El puerto responde pero la conexion no se pudo completar: " + why(last) + 
                ". Revisa en el MikroTik del cliente: IP > Services > api-ssl debe tener el certificado gax-ssl, y en System > Certificates gax-ssl debe tener las letras K y T."}

    def setup_router(self, d):
        """Asistente: con el usuario de Winbox crea el usuario de Gax, activa el API y guarda las claves nuevas.
        - Si ya existe el usuario «gax» (de otra PC o del celular) NO se le cambia la clave: se crea uno propio de esta PC.
        - Si el usuario que escribieron ya es uno de Gax (gax o gax-...), solo se comprueba y se guarda.
        - Cada paso que falla dice cual fue, en vez de un error generico."""
        d = d or {}
        c = dict(load_cfg())
        c["host"] = str(d.get("host") or c["host"]).strip()
        c.pop("host2", None)
        c["user"] = str(d.get("user") or "admin").strip()
        c["pass"] = str(d.get("pass") or "")
        gp = str(d.get("gpass") or "")
        gu = str(d.get("guser") or "").strip()  # usuario que la persona quiere para Gax (si no, se usa «gax»)
        if gu:
            if not re.match(r"^[A-Za-z0-9._-]{3,30}$", gu):
                return {"ok": False, "msg": "El usuario debe tener de 3 a 30 letras, numeros, punto, guion o guion bajo.", "user": gu}
            if not re.match(r"^[^\s\"'\\]{4,64}$", gp):
                return {"ok": False, "msg": "La clave debe tener minimo 4 caracteres, sin espacios ni comillas.", "user": gu}
            if gu.lower() == c["user"].lower():
                return {"ok": False, "msg": "Elige un usuario distinto al de la MikroTik: Gax crea uno propio.", "user": gu}
        elif not re.match(r"^[A-Za-z0-9]{8,32}$", gp):
            return {"ok": False, "msg": "Clave generada invalida", "user": "gax"}

        def fail(msg, user="gax"):
            return {"ok": False, "msg": msg, "user": user}

        def finish(user, pw):
            """Guarda la cuenta (aqui, a veces, fallaba al escribir config.json) y reinicia la sincronizacion."""
            try:
                nc = load_cfg()
                if _signed(nc):
                    adopt(nc)  # anota la cuenta que tenia antes, para poder volver a ella
                nc.pop("out", None)
                if _hkey(nc) != _hkey(c):
                    nc.pop("host2", None)
                    nc.pop("port2", None)
                nc.update({"host": c["host"], "port": c["port"], "user": user, "pass": pw})
                adopt(nc)
                save_cfg(nc)
            except Exception as e:
                return fail("El usuario quedo listo en el MikroTik, pero no pude guardar la configuracion en esta PC (" + str(e) + "). "
                            "Copia la carpeta de Gax a un lugar donde puedas escribir.", user)
            with _lock:
                drop_conn()
            _reset_sync()
            return {"ok": True, "msg": "Listo", "user": user}

        def check(user, pw):
            """Prueba entrar con ese usuario; reintenta porque el MikroTik tarda un instante en aceptar un usuario nuevo."""
            t = dict(c, user=user, **{"pass": pw})
            err = None
            for k in range(3):
                try:
                    a = connect(t)
                    try:
                        next(iter(a.path("system", "identity")), None)  # que de verdad pueda leer
                    finally:
                        a.close()
                    c["port"] = t["port"]
                    return None
                except Exception as e:
                    err = e
                    time.sleep(1.2)
            return err

        # 1) cuenta de Gax ya guardada en esta PC para este MikroTik: se reutiliza tal cual
        for a in ([] if gu else _accts(load_cfg())):
            if _hkey(a) == _hkey(c) and _ukey(a).startswith("gax") and a.get("pass") and a.get("user") != c["user"]:
                if check(a["user"], a["pass"]) is None:
                    c["user"], c["pass"] = a["user"], a["pass"]
                    return finish(a["user"], a["pass"])

        # 2) escribieron un usuario de Gax (p. ej. «gax» y su clave, porque ya lo crearon en otra PC): solo se guarda
        if not gu and c["user"].lower().startswith("gax"):
            e = check(c["user"], c["pass"])
            if e is not None:
                return fail(why(e), c["user"])
            return finish(c["user"], c["pass"])

        # 3) con un usuario del grupo full se crea el de Gax
        try:
            api = connect(c)
        except Exception as e:
            return fail(why(e))
        name = gu or "gax"
        try:
            try:
                for it in list(api.path("ip", "service")):
                    if it.get("name") == "www" and it.get("disabled") in (True, "true", "yes"):
                        api.path("ip", "service").update(**{".id": it[".id"], "disabled": False})
            except Exception:
                pass  # solo sirve para el celular; no es critico
            try:
                users = list(api.path("user"))
                groups = list(api.path("user", "group"))
            except Exception as e:
                return fail("Entre al MikroTik, pero ese usuario no puede ver los usuarios (debe ser del grupo full). "
                            "Si ya existe un usuario «gax», escribe gax y su clave en Usuario y Clave. Detalle: " + why(e))
            gname = "gax"
            if not any(g.get("name") == "gax" for g in groups):
                last = None
                for pol in ("read,write,api,rest-api,policy,test", "read,write,api,policy,test"):
                    try:
                        api.path("user", "group").add(name="gax", policy=pol)
                        last = None
                        break
                    except Exception as e:
                        last = e
                if last is not None:
                    gname = "full"  # no deja crear el grupo (o es otra version de RouterOS): se usa full
            names = {u.get("name") for u in users}
            if gu and any(str(x or "").lower() == gu.lower() for x in names):
                # ese usuario ya existe: nunca se le cambia la clave; si la clave que escribieron es la suya, se usa tal cual
                if check(gu, gp) is None:
                    return finish(gu, gp)
                return fail("El usuario «" + gu + "» ya existe en el MikroTik con otra clave. Elige otro nombre de usuario o escribe su clave.", gu)
            if not gu and "gax" in names:
                # ya hay un «gax» (otra PC o el celular): NO se le toca la clave, esta PC usa el suyo
                name = _pc_user()
            ex = [u for u in users if u.get("name") == name]
            try:
                if ex:
                    api.path("user").update(**{".id": ex[0][".id"], "password": gp, "group": gname})
                else:
                    api.path("user").add(name=name, password=gp, group=gname)
            except Exception as e:
                return fail("No pude crear el usuario «" + name + "»: " + why(e) + ". Casi siempre es porque el usuario con el que entraste no es del grupo full. "
                            "Si ya existe un usuario «gax», escribe gax y su clave en Usuario y Clave.", name)
        finally:
            try:
                api.close()
            except Exception:
                pass
        e = check(name, gp)
        if e is not None:
            return fail("Cree el usuario «" + name + "», pero no pude entrar con el: " + why(e), name)
        return finish(name, gp)

    def put_config(self, d):
        d = d or {}
        c = load_cfg()
        if _signed(c):
            adopt(c)  # anota la cuenta actual antes de tocarla
        c.pop("out", None)
        old_host = _hkey(c)
        c["host"] = str(d.get("host") or c["host"]).strip()
        if _hkey(c) != old_host and not isinstance(d.get("host2"), str):
            c.pop("host2", None)
            c.pop("port2", None)
        try:
            c["port"] = int(d.get("port") or c["port"])
        except ValueError:
            return {"ok": False, "msg": "Puerto invalido"}
        if isinstance(d.get("host2"), str):
            h2, p2 = _clean_host(d["host2"])
            try:
                p2 = int(d.get("port2") or p2 or 0)
            except ValueError:
                return {"ok": False, "msg": "Puerto invalido (desde lejos)"}
            c["host2"], c["port2"] = h2, (p2 or "")
        c["user"] = str(d.get("user") or c["user"]).strip()
        if d.get("pass") or d.get("setpass"):
            c["pass"] = str(d.get("pass") or "")
        if isinstance(d.get("sync"), bool):
            c["sync"] = d["sync"]
        if isinstance(d.get("repo"), str):
            r = d["repo"].strip()
            c["repo"] = r if (not r or REPO_RE.match(r)) else c.get("repo", "")
        adopt(c)
        save_cfg(c)
        with _lock:
            drop_conn()
        _reset_sync()
        if len(_hosts(c)) > 1:
            rows = probe_hosts(c)
            lb = {"casa": "En casa", "lejos": "Desde lejos"}
            ok = any(r["ok"] for r in rows)
            m = "Guardado. " + " · ".join("%s: %s" % (lb.get(r["id"], r["id"]), "✔ conectado" if r["ok"] else "✘ " + str(r.get("msg") or "no responde")) for r in rows) + "."
            if not ok:
                m += " Toca «Probar conexión» para ver qué falla."
            return {"ok": ok, "msg": m, "port": c["port"], "host2": c.get("host2", "")}
        try:
            p0 = c["port"]
            connect(c).close()
            ex = "" if c["port"] == p0 else " Usé el puerto %s (el %s no era el del API)." % (c["port"], p0)
            return {"ok": True, "msg": "Guardado. Conexion exitosa con el MikroTik." + ex, "port": c["port"], "host2": c.get("host2", "")}
        except Exception as e:
            return {"ok": False, "msg": "Guardado, pero no se pudo conectar: " + why(e), "host2": c.get("host2", "")}

    def list_accounts(self):
        c = load_cfg()
        on = _signed(c)
        if on:
            adopt(c)
        return {"ok": True, "signed": on, "accounts": [
            {"host": a["host"], "user": a["user"], "active": bool(on and _hkey(a) == _hkey(c) and _ukey(a) == _ukey(c))}
            for a in _accts(c)]}

    def switch_account(self, d):
        d = d or {}
        c = load_cfg()
        if _signed(c):
            adopt(c)
        h, u = str(d.get("host") or "").strip().lower(), str(d.get("user") or "").strip().lower()
        a = next((x for x in _accts(c) if _hkey(x) == h and _ukey(x) == u), None)
        if not a:
            return {"ok": False, "msg": "No encontre esa cuenta."}
        n = dict(c)
        n.pop("out", None)
        n.update(host=a["host"], port=a.get("port") or 8728, user=a["user"], host2=a.get("host2") or "", port2=a.get("port2") or "")
        n["pass"] = a.get("pass") or ""
        try:
            connect(n).close()
        except Exception as e:
            return {"ok": False, "msg": "No se pudo entrar con esa cuenta: " + why(e)}
        adopt(n)
        save_cfg(n)
        with _lock:
            drop_conn()
        _reset_sync()
        return {"ok": True}

    def forget_account(self, d):
        d = d or {}
        c = load_cfg()
        h, u = str(d.get("host") or "").strip().lower(), str(d.get("user") or "").strip().lower()
        if _signed(c) and _hkey(c) == h and _ukey(c) == u:
            return {"ok": False, "msg": "Es la cuenta que estas usando. Cierra sesion primero."}
        c["accounts"] = [a for a in _accts(c) if not (_hkey(a) == h and _ukey(a) == u)]
        save_cfg(c)
        return {"ok": True}

    def logout(self):
        c = load_cfg()
        if _signed(c):
            adopt(c)  # la cuenta queda guardada para volver a entrar sin escribir todo otra vez
        n = {k: v for k, v in c.items() if k in ("accounts", "sync", "repo", "sup_on", "sup_prev")}
        n["out"] = True
        n["db"] = "sin-cuenta.db"
        save_cfg(n)
        with _lock:
            drop_conn()
        _reset_sync()
        return {"ok": True}

    def open_data(self):
        """Abre la carpeta donde Gax guarda sus datos (clientes.db, config.json)."""
        try:
            os.startfile(DATA)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "msg": str(e)}

    def change_data_dir(self):
        """Elige otra carpeta para los datos: copia lo que hay, anota la nueva ubicacion y se usa al reabrir Gax."""
        if not FROZEN:
            return {"ok": False, "msg": "Solo funciona en el programa (Gax.exe), no ejecutando app.py."}
        try:
            sel = _pick_folder(os.path.dirname(DATA))
            if not sel:
                return {"ok": False, "cancel": True}
            d = _target(sel)
            if os.path.normcase(os.path.abspath(d)) == os.path.normcase(os.path.abspath(DATA)):
                return {"ok": True, "path": DATA, "msg": "Esa ya es la carpeta de datos de Gax."}
            if not _writable(d):
                return {"ok": False, "msg": "No se puede guardar en esa carpeta. Elige otra."}
            _migrate_data(DATA, d)
            if not _write_ptr(os.path.dirname(sys.executable), d):
                return {"ok": False, "msg": "No se pudo anotar la carpeta nueva: no se puede escribir junto a Gax.exe."}
            return {"ok": True, "path": d, "restart": True,
                    "msg": "Listo. Cierra Gax y ábrelo otra vez para usar la carpeta nueva. La anterior no se borró."}
        except Exception as e:
            return {"ok": False, "msg": str(e)}

    def open_release(self):
        """Baja Gax-windows.zip (la ultima version del programa) a la carpeta de datos y la muestra en el Explorador de archivos.
        Ya no abre el navegador: todo pasa dentro de Gax."""
        repo = str(load_cfg().get("repo") or "").strip()
        if not REPO_RE.match(repo):
            return {"ok": False, "msg": "Falta el repositorio en Ajustes."}
        try:
            dst_dir = os.path.join(DATA, "descargas")
            os.makedirs(dst_dir, exist_ok=True)
            dst = os.path.join(dst_dir, "Gax-windows.zip")
            tmp = dst + ".part"
            req = urllib.request.Request("https://github.com/%s/releases/latest/download/Gax-windows.zip" % repo,
                                         headers={"User-Agent": "Gax"})
            total = 0
            with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as fh:
                while True:
                    ch = r.read(1 << 16)
                    if not ch:
                        break
                    total += len(ch)
                    if total > 400 * 1024 * 1024:
                        raise OSError("el archivo es demasiado grande")
                    fh.write(ch)
            if total < 1024 * 100:
                raise OSError("la descarga llego incompleta")
            os.replace(tmp, dst)
            try:
                if os.name == "nt":
                    subprocess.Popen(["explorer", "/select,", dst], creationflags=0x08000000)
            except Exception:
                pass
            return {"ok": True, "path": dst, "msg": "Descargué Gax-windows.zip en %s. Cierra Gax, descomprímelo y abre Gax\\Gax.exe." % dst_dir}
        except Exception as e:
            return {"ok": False, "msg": "No se pudo descargar: " + str(e)}

    def check_update(self, repo=None, mode=None):
        return do_check_update(repo, mode)

    def update_start(self):
        """Empieza a descargar la version nueva en segundo plano; la pantalla pregunta el avance con update_status."""
        if UPD_ST["phase"] == "busy":
            return {"ok": True}
        UPD_ST.update(phase="busy", label="Buscando", done=0, total=0, result=None)

        def run():
            try:
                res = do_check_update(None, "install")
            except Exception as e:
                res = {"ok": False, "state": "error", "msg": "No se pudo actualizar: " + str(e)}
            UPD_ST["result"] = res
            UPD_ST["phase"] = "done"

        threading.Thread(target=run, daemon=True).start()
        return {"ok": True}

    def update_status(self):
        return {"ok": True, "phase": UPD_ST["phase"], "label": UPD_ST["label"], "done": UPD_ST["done"],
                "total": UPD_ST["total"], "result": UPD_ST["result"] if UPD_ST["phase"] == "done" else None}

    def apply_update(self):
        """Aplica ya lo descargado: recarga la pantalla nueva (el programa Gax.exe nunca se reemplaza solo)."""
        try:
            idx, RUN_V[0] = pick_index(BUNDLED[0])
            CUR_INDEX[0] = idx
            threading.Timer(0.3, _ask_reload).start()
            return {"ok": True, "restart": False}
        except Exception as e:
            return {"ok": False, "msg": str(e)}

    def ui_ready(self):
        meta = _jload(_upd("meta.json"))
        if meta and int(meta.get("v") or 0) == RUN_V[0] and not meta.get("ok"):
            meta["ok"] = True
            _save_meta(meta)
        return {"ok": True, "reload": False}

    def ui_fail(self):
        """La pantalla actualizada tuvo errores al abrir: se descarta y se vuelve a la instalada."""
        meta = _jload(_upd("meta.json"))
        if meta and int(meta.get("v") or 0) == RUN_V[0]:
            _mark_bad(RUN_V[0])
            try:
                RUN_V[0] = html_version(BUNDLED[0])
                CUR_INDEX[0] = BUNDLED[0]
                _ask_reload()
            except Exception:
                pass
        return {"ok": True, "reload": False}

    def get_clients(self):
        return load_store()[0]

    def put_clients(self, data):
        if not isinstance(data, list):
            return {"error": "formato invalido"}
        SYNC.put([c for c in data if isinstance(c, dict) and "id" in c])
        kick_sync()
        return {"ok": True}

    def get_prefs(self):
        """Personalizacion guardada: primero el archivo local, si no existe la copia del MikroTik (script gax-prefs)."""
        try:
            with open(PREFS_FILE, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict) and isinstance(d.get("prefs"), dict):
                return {"ok": True, "data": d}
        except (OSError, ValueError):
            pass
        try:
            d = api_ctx(lambda r: r.get_named("gax-prefs"))
            return {"ok": True, "data": d if isinstance(d, dict) else None}
        except Exception:
            return {"ok": False}

    def put_prefs(self, d):
        if not isinstance(d, dict) or not isinstance(d.get("prefs"), dict) or len(json.dumps(d)) > 60000:
            return {"ok": False}
        try:
            tmp = PREFS_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False)
            os.replace(tmp, PREFS_FILE)
        except OSError:
            return {"ok": False}
        cfg = load_cfg()
        if cfg.get("sync", True) and cfg.get("host"):
            try:
                api_ctx(lambda r: r.put_named("gax-prefs", d))
            except Exception:
                pass  # la copia local ya quedo; la del MikroTik se reintenta en el proximo cambio
        return {"ok": True}

    def sync_clients(self):
        if not load_cfg().get("sync", True):
            r = SYNC.snap()
            r.update(ok=True, off=True)
            return r
        return SYNC.sync()

    def apply_limits(self, items):
        if not isinstance(items, list):
            return {"results": []}
        results = []
        try:
            api = connect(load_cfg())
        except Exception as e:
            msg = "no se pudo conectar al MikroTik: " + why(e)
            for it in items:
                results.append({"queue": str(it.get("queue", "")), "limit": "", "ok": False, "error": msg})
            return {"results": results}
        try:
            queues = api.path("queue", "simple")
            by, low, byip, dynn, dynip, srows = {}, {}, {}, set(), set(), []
            checks = []
            for r in queues.select(".id", "name", "dynamic", "target", "disabled", "burst-limit", "burst-threshold", "burst-time"):
                if not r.get("name") or str(r["name"]).startswith("gax-corte-"):
                    continue
                k = ip_of(r.get("target"))
                if r.get("dynamic") in (True, "true", "yes"):
                    dynn.add(r["name"])
                    if k:
                        dynip.add(k)
                    continue
                srows.append(r)
                by.setdefault(r["name"], []).append(r)
                low.setdefault(str(r["name"]).strip().lower(), []).append(r)
                if k and k not in byip:
                    byip[k] = r
            for it in items:
                name = str(it.get("queue", ""))
                limit = str(it.get("limit", ""))
                ip = ip_of(it.get("ip", ""))
                res = {"queue": name, "limit": limit, "ok": False, "error": "", "dup": 0}
                if not name or not LIMIT_RE.match(limit) or not all(float(p[:-1]) > 0 for p in limit.split("/")):
                    res["error"] = "datos invalidos"
                else:
                    try:
                        rows = _group(srows, name, ip)
                        same = bool(rows)
                        cut = _is_cut(limit)
                        if not rows:
                            pr = _ppp_apply(api, queues, name, ip, cut)
                            if pr is not None:
                                res.update(pr)
                            elif name in dynn or any(("<%s-%s>" % (t, name)) in dynn for t in ("pppoe", "ppp", "l2tp", "ovpn", "sstp", "pptp")) or (ip and ip in dynip):
                                res["error"] = "su queue es dinamica (PPP) y no se encontro su secret ni su conexion activa en PPP; revisa que el nombre coincida"
                            else:
                                res["error"] = "no existe una queue con ese nombre ni con esa IP"
                        else:
                            r0 = rows[0]
                            upd = {".id": r0[".id"], "max-limit": limit}
                            if cut and _yes2(r0.get("disabled")):
                                upd["disabled"] = False  # una queue desactivada no limita nada: sin esto el cliente sigue con internet
                            _upd_queue(queues, upd)
                            if cut and _has_burst(r0):
                                # el burst deja pasar velocidad aunque el max-limit sea 1k: se quita al cortar y se devuelve al reactivar
                                _burst_store(name, {k2: str(r0.get(k2) or "") for k2 in _BURST_KEYS})
                                try:
                                    queues.update(**{".id": r0[".id"], "burst-limit": "0/0", "burst-threshold": "0/0", "burst-time": "0s/0s"})
                                except Exception as eb:
                                    res["warn"] = "no se pudo quitar el burst: " + str(eb)
                            elif not cut:
                                old = _burst_store(name, None)
                                if old and all(old.get(k2) for k2 in _BURST_KEYS):
                                    try:
                                        queues.update(**dict({k2: old[k2] for k2 in _BURST_KEYS}, **{".id": r0[".id"]}))
                                    except Exception:
                                        pass
                            res["ok"] = True
                            checks.append((res, r0[".id"], limit, cut))
                            if same:
                                for extra in rows[1:]:
                                    try:
                                        queues.remove(extra[".id"])
                                        res["dup"] += 1
                                        srows.remove(extra)
                                    except Exception:
                                        pass
                                del rows[1:]
                    except Exception as e:
                        res["error"] = str(e)
                results.append(res)
            if checks:
                # comprueba que el MikroTik realmente aplico el limite (y que la queue de un cortado no quedo desactivada)
                try:
                    now = {r[".id"]: r for r in queues.select(".id", "max-limit", "disabled")}
                    for rs, qid, lim, cu in checks:
                        cur = now.get(qid)
                        if cur is None:
                            rs["ok"], rs["error"] = False, "la queue ya no existe en el MikroTik"
                        elif not _same_limit(cur.get("max-limit", ""), lim):
                            rs["ok"], rs["error"] = False, "el MikroTik no aplico el limite (tiene %s)" % cur.get("max-limit", "?")
                        elif cu and _yes2(cur.get("disabled")):
                            rs["ok"], rs["error"] = False, "la queue sigue desactivada y no corta"
                except Exception:
                    pass
        finally:
            api.close()
        return {"results": results}

    def router_usage(self):
        err = ""
        rows = None
        with _lock:
            for _ in range(2):
                try:
                    if _conn["api"] is None:
                        _conn["api"] = connect(load_cfg())
                    rows = list(_conn["api"].path("queue", "simple").select("name", "bytes", "rate", "dynamic"))
                    break
                except Exception as e:
                    err = why(e)
                    drop_conn()
        if rows is None:
            return {"error": "no se pudo conectar al MikroTik: " + err}
        usage = {}
        for row in rows:
            if row.get("dynamic") in (True, "true", "yes") or not row.get("name"):
                continue
            bu, bd = pair(row.get("bytes", "0/0"))
            ru, rd = pair(row.get("rate", "0/0"))
            usage[str(row["name"]).lower()] = {"bu": bu, "bd": bd, "ru": ru, "rd": rd}
        return {"usage": usage}

    def router_arp(self):
        try:
            api = connect(load_cfg())
        except Exception as e:
            return {"error": "no se pudo conectar al MikroTik: " + why(e)}
        out = []
        try:
            for row in api.path("ip", "arp").select("address", "mac-address", "interface", "status", "comment", "complete"):
                st = row.get("status") or ("reachable" if row.get("complete") in (True, "true", "yes") else "")
                out.append({"address": row.get("address", ""), "mac": row.get("mac-address", ""), "interface": row.get("interface", ""), "status": st, "comment": row.get("comment", "")})
        except Exception as e:
            return {"error": "no se pudo leer el MikroTik: " + str(e)}
        finally:
            api.close()
        return {"arp": out}

    def vpn_setup(self, d):
        d = d if isinstance(d, dict) else {}
        try:
            api = connect(load_cfg())
        except Exception as e:
            return {"ok": False, "net": True, "msg": "No se pudo conectar al MikroTik: " + why(e)}
        try:
            return _vpn_setup(api, d)
        except Exception as e:
            return {"ok": False, "msg": "No se pudo crear la VPN: " + str(e)}
        finally:
            try:
                api.close()
            except Exception:
                pass

    def vpn_remove(self, d):
        name = _vpn_name((d or {}).get("name") if isinstance(d, dict) else d, _vpn_kind(d if isinstance(d, dict) else {}))
        try:
            api = connect(load_cfg())
        except Exception as e:
            return {"ok": True, "msg": " (no pude quitarla del MikroTik: " + why(e) + "; bórrala en Winbox > WireGuard > Peers)"}
        try:
            pp = api.path("interface", "wireguard", "peers")
            for r in [dict(x) for x in pp]:
                if r.get("comment") == "gax-vpn " + name:
                    pp.remove(r[".id"])
            return {"ok": True, "msg": ""}
        except Exception as e:
            return {"ok": True, "msg": " (no pude quitarla del MikroTik: " + str(e) + "; bórrala en Winbox > WireGuard > Peers)"}
        finally:
            try:
                api.close()
            except Exception:
                pass

    def vpn_test(self, d):
        d = d if isinstance(d, dict) else {"name": d}
        kind = _vpn_kind(d)
        name = _vpn_name(d.get("name"), kind)
        who = "tu PC" if kind == "pc" else "tu celular"
        try:
            api = connect(load_cfg())
        except Exception as e:
            return {"ok": False, "msg": "No se pudo conectar al MikroTik: " + why(e)}
        try:
            found = False
            for r in api.path("interface", "wireguard", "peers"):
                if r.get("comment") == "gax-vpn " + name:
                    found = True
                    hs = r.get("last-handshake")
                    if hs:
                        return {"ok": True, "msg": "El MikroTik ya ve " + who + " conectada por la VPN (último contacto hace " + str(hs) + ")."}
                    break
            if not found:
                return {"ok": False, "msg": "No encuentro la VPN «" + name + "» en el MikroTik. Créala otra vez."}
            return {"ok": False, "msg": "El MikroTik todavía no ve " + who + ". Abre WireGuard, activa el túnel y espera unos segundos; luego prueba otra vez."}
        except Exception as e:
            return {"ok": False, "msg": "No se pudo revisar: " + str(e)}
        finally:
            try:
                api.close()
            except Exception:
                pass

    def vpn_save(self, d):
        """Guarda SIEMPRE el .conf de WireGuard en la carpeta Descargas de la PC (y la muestra en el Explorador)."""
        d = d if isinstance(d, dict) else {}
        conf = str(d.get("conf") or "")
        if "[Interface]" not in conf or "[Peer]" not in conf:
            return {"ok": False, "msg": "No hay configuración para guardar."}
        try:
            folder = _downloads_dir()
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, _vpn_file(_vpn_name(d.get("name"), _vpn_kind(d))))
            with open(path, "w", encoding="utf-8", newline="\r\n") as f:  # CRLF: abre bien en el Bloc de notas
                f.write(conf.replace("\r\n", "\n"))
            if not os.path.isfile(path) or os.path.getsize(path) < 40:
                return {"ok": False, "msg": "El archivo no quedó bien guardado en Descargas."}
        except Exception as e:
            return {"ok": False, "msg": "No pude guardar el archivo en Descargas: " + str(e)}
        try:
            if os.name == "nt":
                subprocess.Popen(["explorer", "/select," + path], creationflags=0x08000000)
        except Exception:
            pass
        return {"ok": True, "path": path, "dir": folder, "file": os.path.basename(path)}

    def support_status(self):
        """Dice si este Gax dejo el soporte activo en el MikroTik actual (solo mira lo guardado, no se conecta)."""
        c = load_cfg()
        o = c.get("sup_on")
        on = isinstance(o, dict) and _signed(c) and str(o.get("host") or "").strip().lower() == _hkey(c)
        return {"ok": True, "on": bool(on), "ip": str(o.get("ip") or "") if on else ""}

    def support_enable(self, d):
        """El cliente pega el codigo del tecnico: se crea el usuario gax-soporte, el certificado, el API cifrado y la regla del firewall."""
        d = d or {}
        try:
            ip, pw = _sup_parse(d.get("code"))
        except ValueError as e:
            return {"ok": False, "msg": str(e)}
        c = load_cfg()
        if not _signed(c) or not str(c.get("host") or "").strip():
            return {"ok": False, "msg": "Primero conecta Gax a tu MikroTik (menu MikroTik) y vuelve a pegar el codigo."}
        steps, warns = [], []
        try:
            api = connect(c)
        except Exception as e:
            return {"ok": False, "msg": "No pude entrar a tu MikroTik: " + why(e)}

        def fail(msg):
            return {"ok": False, "msg": msg, "steps": steps}

        A = ip + "/32"
        try:
            _sup_timeout(api, 90)
            # 1) usuario de soporte
            try:
                up = api.path("user")
                ex = [dict(x) for x in up if x.get("name") == SUP_USER]
                if ex:
                    up.update(**{".id": ex[0][".id"], "password": pw, "group": "full"})
                else:
                    up.add(name=SUP_USER, password=pw, group="full", comment="gax-soporte")
            except Exception as e:
                return fail("No pude crear el usuario de soporte: " + why(e) + ". Casi siempre es porque el usuario con el que entra Gax no es del grupo full. "
                            "Pidele a tu tecnico la otra forma (comandos en Winbox).")
            steps.append("Cree el usuario de soporte")
            try:
                nc = load_cfg()
                nc["sup_on"] = {"ip": ip, "host": str(c.get("host") or "").strip()}
                save_cfg(nc)
            except Exception:
                pass
            # 2) servicio api-ssl: se guarda como estaba para poder dejarlo igual al quitar el soporte
            sp = api.path("ip", "service")
            sv = next((dict(x) for x in sp if x.get("name") == "api-ssl"), None)
            if not sv:
                return fail("Tu MikroTik no tiene el servicio api-ssl (IP > Services).")
            try:
                nc = load_cfg()
                if not isinstance(nc.get("sup_prev"), dict):
                    nc["sup_prev"] = {"disabled": _sup_yes(sv.get("disabled")), "address": str(sv.get("address") or ""),
                                      "certificate": str(sv.get("certificate") or "")}
                    save_cfg(nc)
            except Exception:
                pass
            av = [x.strip() for x in str(sv.get("address") or "").split(",") if x.strip()]
            if A not in av:
                av.append(A)
            try:
                sp.update(**{".id": sv[".id"], "certificate": "none"})  # suelta el certificado viejo antes de borrarlo
            except Exception:
                pass
            # 3) certificados (si falla, el API cifrado se activa igual)
            cert_ok = False
            try:
                _sup_make_certs(api, steps)
                cert_ok = True
            except Exception as e:
                warns.append("No pude crear el certificado (" + why(e) + "). El API cifrado quedo activo igual, pero puede que tu tecnico no logre conectar.")
            body = {".id": sv[".id"], "address": ",".join(av), "disabled": False}
            if cert_ok:
                body["certificate"] = "gax-ssl"
            try:
                sp.update(**body)
                steps.append("Active el API cifrado (puerto 8729) solo para la IP " + ip)
            except Exception as e:
                return fail("No pude activar el API cifrado: " + why(e))
            # 4) firewall: la regla va arriba de los drop
            try:
                fwp = api.path("ip", "firewall", "filter")
                fw = [dict(x) for x in fwp if x.get("chain") == "input"]
                for r in fw:
                    if r.get("comment") == "gax-soporte" and r.get("dynamic") not in (True, "true"):
                        fwp.remove(r[".id"])
                first = next((x for x in fw if x.get("comment") != "gax-soporte" and x.get("dynamic") not in (True, "true")), None)
                rule = {"chain": "input", "action": "accept", "protocol": "tcp", "dst-port": "8729", "src-address": A, "comment": "gax-soporte"}
                b2 = dict(rule)
                if first:
                    b2["place-before"] = first[".id"]
                try:
                    fwp.add(**b2)
                except Exception:
                    made = fwp.add(**rule)
                    if first and made:
                        try:
                            tuple(api("/ip/firewall/filter/move", **{"numbers": made, "destination": first[".id"]}))
                        except Exception:
                            warns.append("Revisa en Winbox (IP > Firewall) que la regla «gax-soporte» este arriba de las reglas drop.")
                steps.append("Abri el puerto en el firewall solo para esa IP")
            except Exception as e:
                warns.append("No pude abrir el puerto en el firewall (" + why(e) + "). Si tu tecnico no conecta, revisa IP > Firewall.")
            warns.extend(_sup_verify(api, A, cert_ok))
            # 5) direccion para que el tecnico llegue
            host, guess = _sup_host(api)
        finally:
            try:
                api.close()
            except Exception:
                pass
        code = ("GAXR-" + _sup_b64e({"h": host})) if host else ""
        return {"ok": True, "host": host, "guess": guess, "code": code, "steps": steps, "warns": warns}

    def support_disable(self):
        """Quita todo lo del soporte y deja api-ssl como estaba antes."""
        c = load_cfg()
        if not _signed(c) or not str(c.get("host") or "").strip():
            return {"ok": False, "msg": "Primero conecta Gax a tu MikroTik."}
        try:
            api = connect(c)
        except Exception as e:
            return {"ok": False, "msg": "No pude entrar a tu MikroTik: " + why(e) + ". Quitalo a mano: IP > Services > api-ssl (desactivar), "
                    "System > Users > gax-soporte (borrar) e IP > Firewall (regla gax-soporte)."}
        bad = []
        try:
            prev = c.get("sup_prev") if isinstance(c.get("sup_prev"), dict) else {}
            try:
                sp = api.path("ip", "service")
                sv = next((dict(x) for x in sp if x.get("name") == "api-ssl"), None)
                if sv:
                    certs = {str(x.get("name")) for x in api.path("certificate")}
                    pc = str(prev.get("certificate") or "")
                    if pc in ("", "gax-ssl", "gax-ca") or pc not in certs:
                        pc = "none"
                    sp.update(**{".id": sv[".id"], "disabled": bool(prev.get("disabled", True)),
                                 "address": str(prev.get("address") or ""), "certificate": pc})
            except Exception as e:
                bad.append("el API cifrado (" + why(e) + ")")
            try:
                cp = api.path("certificate")
                for r in [dict(x) for x in cp]:
                    if r.get("name") in ("gax-ssl", "gax-ca"):
                        cp.remove(r[".id"])
            except Exception as e:
                bad.append("los certificados (" + why(e) + ")")
            try:
                up = api.path("user")
                for r in [dict(x) for x in up]:
                    if r.get("name") == SUP_USER:
                        up.remove(r[".id"])
            except Exception as e:
                bad.append("el usuario gax-soporte (" + why(e) + ")")
            try:
                fwp = api.path("ip", "firewall", "filter")
                for r in [dict(x) for x in fwp]:
                    if r.get("comment") == "gax-soporte" and r.get("dynamic") not in (True, "true"):
                        fwp.remove(r[".id"])
            except Exception as e:
                bad.append("la regla del firewall (" + why(e) + ")")
        finally:
            try:
                api.close()
            except Exception:
                pass
        if bad:
            return {"ok": False, "msg": "No pude quitar: " + ", ".join(bad) + ". Quitalo a mano en Winbox."}
        try:
            nc = load_cfg()
            nc.pop("sup_on", None)
            nc.pop("sup_prev", None)
            save_cfg(nc)
        except Exception:
            pass
        return {"ok": True, "msg": "Listo. Ya nadie puede entrar con ese acceso."}

    def router_queues(self):
        try:
            api = connect(load_cfg())
        except Exception as e:
            return {"error": "no se pudo conectar al MikroTik: " + why(e)}
        out, skipped = [], 0
        try:
            for row in api.path("queue", "simple").select("name", "max-limit", "dynamic", "target"):
                if row.get("dynamic") in (True, "true", "yes"):
                    continue
                parts = str(row.get("max-limit", "0/0")).split("/")
                up = to_bps(parts[0])
                down = to_bps(parts[1]) if len(parts) > 1 else up
                if not row.get("name") or not up or not down:
                    skipped += 1
                    continue
                out.append({
                    "name": row["name"],
                    "up": round(up / 1e6, 2),
                    "down": round(down / 1e6, 2),
                    "cut": up <= 64000 and down <= 64000,
                    "ip": ip_of(row.get("target")),
                })
        except Exception as e:
            return {"error": "no se pudo leer el MikroTik: " + str(e)}
        finally:
            api.close()
        return {"queues": out, "skipped": skipped}

    def router_pppoe(self):
        """Compatibilidad con pantallas anteriores: lee los PPP > Secrets."""
        return self.router_ppp({"source": "secrets"})

    def router_ppp_profiles(self):
        """Nombres de los Profiles de PPP para elegirlos al crear un secret."""
        try:
            api = connect(load_cfg())
        except Exception as e:
            return {"error": "no se pudo conectar al MikroTik: " + why(e)}
        try:
            return {"profiles": [str(p.get("name")) for p in api.path("ppp", "profile") if p.get("name")]}
        except Exception as e:
            return {"error": "no se pudo leer los perfiles: " + str(e)}
        finally:
            api.close()

    def router_ppp_add(self, d):
        """Crea un PPP > Secret en el MikroTik (como el panel New PPP Secret de Winbox)."""
        d = d or {}
        name = str(d.get("name") or "").strip()
        pw = str(d.get("password") or "")
        if not name:
            return {"ok": False, "error": "falta el nombre (usuario PPP)"}
        service = str(d.get("service") or "any").lower()
        if service not in ("any", "pppoe", "async", "l2tp", "ovpn", "pptp", "sstp", "isdn"):
            service = "any"
        kw = {"name": name, "password": pw, "service": service,
              "disabled": "no" if d.get("enabled", True) else "yes"}
        for src, dst in (("profile", "profile"), ("caller_id", "caller-id"), ("local", "local-address"),
                         ("remote", "remote-address"), ("comment", "comment")):
            v = str(d.get(src) or "").strip()
            if v:
                kw[dst] = v
        try:
            api = connect(load_cfg())
        except Exception as e:
            return {"ok": False, "error": "no se pudo conectar al MikroTik: " + why(e)}
        try:
            sec = api.path("ppp", "secret")
            if any(str(r.get("name", "")).lower() == name.lower() for r in sec):
                return {"ok": True, "exists": True}  # ya existe: no se toca ni se duplica
            sec.add(**kw)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}
        finally:
            api.close()

    def router_ppp(self, d=None):
        """Lee los clientes PPP del MikroTik, TODOS sin filtrar por servicio ni por estado.
        source = "secrets": PPP > Secrets (plan = rate-limit de su Profile; IP = remote-address o la de su sesion activa).
        source = "active":  PPP > Active (las conexiones que estan arriba ahora, tengan o no secret, por ejemplo con RADIUS)."""
        src = str((d or {}).get("source") or "secrets").lower()
        if src not in ("secrets", "active"):
            return {"pppoe": []}
        try:
            api = connect(load_cfg())
        except Exception as e:
            return {"error": "no se pudo conectar al MikroTik: " + why(e)}
        out = []

        def plan(rl):
            # rate-limit / max-limit = "rx/tx [burst...]": el primer bloque es subida/bajada
            parts = (str(rl or "").split() or [""])[0].split("/")
            up = to_bps(parts[0]) if parts[0] else None
            down = (to_bps(parts[1]) if len(parts) > 1 else up) if up else None
            return (round(up / 1e6, 2) if up else 0), (round(down / 1e6, 2) if down else 0)

        def label(cm):
            cm = str(cm or "").strip()
            return cm[:60] if cm and not cm.startswith("[") else ""

        try:
            rates = {}
            for pr in api.path("ppp", "profile"):
                rates[str(pr.get("name", "")).lower()] = str(pr.get("rate-limit", "") or "")
            active = {}
            try:
                for ac in api.path("ppp", "active"):
                    if ac.get("name"):
                        active[str(ac["name"]).lower()] = ac
            except Exception as e:
                if src == "active":
                    return {"error": "no se pudo leer PPP > Active: " + str(e)}
                # sin permiso para ver las conexiones activas: se usa solo la IP del secret
            secrets = {}
            try:
                for row in api.path("ppp", "secret"):
                    if row.get("name"):
                        secrets[str(row["name"]).lower()] = row
            except Exception as e:
                if src == "secrets":
                    return {"error": "no se pudo leer PPP > Secrets: " + str(e)}
            if src == "secrets":
                rows = list(secrets.values())
            else:
                rows = list(active.values())
            dyn = {}
            if src == "active":
                try:  # plan de quien no tiene secret: la queue dinamica que crea el MikroTik para su sesion
                    for q in api.path("queue", "simple").select("name", "max-limit", "dynamic"):
                        if q.get("dynamic") in (True, "true", "yes"):
                            dyn[str(q.get("name", "")).lower()] = str(q.get("max-limit", "") or "")
                except Exception:
                    pass
            seen = set()
            for row in rows:
                name = str(row.get("name", "") or "")
                k = name.lower()
                if not name or k in seen:
                    continue
                seen.add(k)
                sec = secrets.get(k) or {}
                ac = active.get(k) or {}
                prof = str(sec.get("profile", "") or row.get("profile", "") or "")
                up, down = plan(rates.get(prof.lower(), ""))
                if not (up and down):
                    for dn in ("<pppoe-%s>" % name, "<ppp-%s>" % name, "<l2tp-%s>" % name, "<ovpn-%s>" % name, "<sstp-%s>" % name, "<pptp-%s>" % name):
                        if dyn.get(dn.lower()):
                            up, down = plan(dyn[dn.lower()])
                            break
                ip = ip_of(sec.get("remote-address")) if src == "secrets" else ""
                if not IP_RE.match(ip or ""):
                    ip = ip_of(ac.get("address")) if ac.get("address") else ""
                    if not IP_RE.match(ip or ""):
                        ip = ""
                cm = str(sec.get("comment", "") or "").strip()
                out.append({
                    "name": name,
                    "label": "" if cm.startswith(MARK) else label(cm),
                    "up": up, "down": down, "ip": ip, "profile": prof,
                    "service": str(row.get("service", "") or sec.get("service", "") or ""),
                    "disabled": sec.get("disabled") in (True, "true", "yes"),
                    "active": k in active,
                })
        except Exception as e:
            return {"error": "no se pudo leer los PPP del MikroTik: " + str(e)}
        finally:
            api.close()
        return {"pppoe": out}


# ---------------------------------------------------------------------------
# Ventana de Gax: ya NO usa pywebview ni pythonnet (daban el error «Failed to resolve Python.Runtime.Loader.Initialize»).
# Gax abre un servidor local (solo 127.0.0.1) y muestra la pantalla en una ventana de Microsoft Edge (o Chrome) en modo
# aplicacion: sin barra de direcciones ni pestanas. Todo sigue funcionando igual: la pantalla llama a los mismos metodos de Api.
# ---------------------------------------------------------------------------
CUR_INDEX = [""]            # pantalla (html) que se esta sirviendo
RELOAD = [False]            # la ventana debe recargarse (actualizacion aplicada o descartada)
SERVER = {"token": "", "port": 0}
LIFE = {"seen": False, "last": 0.0, "bye": 0.0}   # latidos de la ventana: si se cierra, Gax se cierra
LS_FILE = None
LS_LOCK = threading.Lock()
API = None


def _ask_reload():
    RELOAD[0] = True


def _pick_folder(start):
    """Dialogo para elegir carpeta (tkinter, que ya viene en el programa)."""
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    try:
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass
        d = filedialog.askdirectory(initialdir=start, title="Elige la carpeta de datos de Gax", parent=root)
    finally:
        try:
            root.destroy()
        except Exception:
            pass
    return d or ""


def _api_methods():
    return sorted(n for n in dir(Api) if not n.startswith("_") and callable(getattr(Api, n)))


def _ls_read():
    try:
        with open(LS_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _ls_write(d):
    if not isinstance(d, dict):
        return
    d = {str(k): str(v) for k, v in d.items() if isinstance(v, str)}
    if len(json.dumps(d)) > 4_000_000:
        return
    with LS_LOCK:
        try:
            tmp = LS_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False)
            os.replace(tmp, LS_FILE)
        except OSError:
            pass


# Se inserta al principio de la pantalla: reconstruye window.pywebview.api con llamadas al servidor local
# y guarda lo que la pantalla recuerda (localStorage) en un archivo, para que no dependa del puerto ni del navegador.
SHIM = r"""<script>(function(){
var T=%(token)s,M=%(methods)s;
var rf=window.fetch.bind(window);
try{var x=new XMLHttpRequest();x.open('GET','/__ls',false);x.setRequestHeader('X-Gax-Token',T);x.send();
if(x.status===200){var o=JSON.parse(x.responseText)||{};for(var k in o){try{localStorage.setItem(k,o[k])}catch(e){}}}}catch(e){}
var tm=null;
function flush(){try{var o={};for(var i=0;i<localStorage.length;i++){var k=localStorage.key(i);o[k]=localStorage.getItem(k)}
rf('/__ls',{method:'POST',headers:{'X-Gax-Token':T},body:JSON.stringify(o),keepalive:true}).catch(function(){})}catch(e){}}
function save(){clearTimeout(tm);tm=setTimeout(flush,300)}
try{var P=Storage.prototype,s0=P.setItem,r0=P.removeItem,c0=P.clear;
P.setItem=function(){s0.apply(this,arguments);if(this===window.localStorage)save()};
P.removeItem=function(){r0.apply(this,arguments);if(this===window.localStorage)save()};
P.clear=function(){c0.apply(this,arguments);if(this===window.localStorage)save()}}catch(e){}
var api={};
M.forEach(function(n){api[n]=function(){var a=[].slice.call(arguments);
return rf('/__rpc/'+n,{method:'POST',headers:{'X-Gax-Token':T,'Content-Type':'application/json'},body:JSON.stringify(a)})
.then(function(r){return r.json().then(function(j){if(!r.ok)throw new Error((j&&j.error)||'error');return j})})}});
window.__gaxApi=api;
window.pywebview={api:api};
function ping(){rf('/__ping',{method:'POST',headers:{'X-Gax-Token':T}}).then(function(r){return r.json()})
.then(function(j){if(j&&j.reload){flush();location.reload()}}).catch(function(){})}
setInterval(ping,2000);ping();
window.addEventListener('pagehide',function(){flush();try{navigator.sendBeacon('/__bye?k='+encodeURIComponent(T))}catch(e){}});
setTimeout(function(){try{window.dispatchEvent(new Event('pywebviewready'))}catch(e){}},0);
})();</script>"""


class _Handler(http.server.BaseHTTPRequestHandler):
    server_version = "Gax"
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):  # sin consola: no escribir nada
        pass

    def _host_ok(self):
        h = (self.headers.get("Host") or "").lower()
        return h in ("127.0.0.1:%d" % SERVER["port"], "localhost:%d" % SERVER["port"])

    def _tok_ok(self):
        return self._host_ok() and self.headers.get("X-Gax-Token") == SERVER["token"]

    def _send(self, code, body=b"", ctype="application/json; charset=utf-8"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False, default=str))

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        try:
            if not self._host_ok():
                return self._send(403, b"")
            if u.path == "/":
                q = urllib.parse.parse_qs(u.query)
                if (q.get("k") or [""])[0] != SERVER["token"]:
                    return self._send(403, b"")
                LIFE.update(bye=0.0)
                with open(CUR_INDEX[0], "rb") as f:
                    html = f.read().decode("utf-8", "replace")
                shim = SHIM % {"token": json.dumps(SERVER["token"]), "methods": json.dumps(_api_methods())}
                m = re.search(r"<head[^>]*>", html, re.I)
                html = (html[:m.end()] + shim + html[m.end():]) if m else (shim + html)
                return self._send(200, html, "text/html; charset=utf-8")
            if u.path == "/static/icon.svg":
                p = os.path.join(RES, "static", "icon.svg")
                with open(p, "rb") as f:
                    return self._send(200, f.read(), "image/svg+xml")
            if u.path == "/__ls":
                if not self._tok_ok():
                    return self._send(403, b"")
                return self._json(200, _ls_read())
            return self._send(404, b"")
        except Exception as e:
            try:
                self._json(500, {"error": str(e)})
            except Exception:
                pass

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if 0 < n <= 8_000_000 else b""
            if u.path == "/__bye":  # sendBeacon no puede mandar cabeceras: la clave va en la direccion
                q = urllib.parse.parse_qs(u.query)
                if self._host_ok() and (q.get("k") or [""])[0] == SERVER["token"]:
                    LIFE["bye"] = time.time()
                return self._send(204, b"")
            if not self._tok_ok():
                return self._send(403, b"")
            if u.path == "/__ping":
                LIFE.update(seen=True, last=time.time(), bye=0.0)
                r = {"reload": RELOAD[0]}
                RELOAD[0] = False
                return self._json(200, r)
            if u.path == "/__ls":
                _ls_write(json.loads(raw.decode("utf-8") or "{}"))
                return self._send(204, b"")
            if u.path.startswith("/__rpc/"):
                name = u.path[len("/__rpc/"):]
                if name not in _api_methods():
                    return self._json(404, {"error": "metodo desconocido"})
                args = json.loads(raw.decode("utf-8") or "[]")
                if not isinstance(args, list):
                    args = []
                return self._json(200, getattr(API, name)(*args))
            return self._send(404, b"")
        except Exception as e:
            try:
                self._json(500, {"error": str(e)})
            except Exception:
                pass


class _Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = False


def _find_browser():
    """Edge (viene con Windows 10/11) y, si no, Chrome."""
    cands = []
    try:
        import winreg
        for exe in ("msedge.exe", "chrome.exe"):
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\%s" % exe) as k:
                        cands.append(winreg.QueryValueEx(k, "")[0])
                except OSError:
                    pass
    except ImportError:
        pass
    pf = [os.environ.get(x) for x in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    for base in pf:
        if base:
            cands.append(os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"))
    for base in pf:
        if base:
            cands.append(os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"))
    edge = [c for c in cands if c and "msedge" in c.lower() and os.path.isfile(c)]
    chrome = [c for c in cands if c and "chrome" in c.lower() and os.path.isfile(c)]
    return (edge or chrome or [None])[0]


NATIVE_WIN = {"shown": False, "failed": ""}


def _watchdog():
    """Gax se cierra solo cuando se cierra su ventana (o si deja de dar señales por mucho rato)."""
    while True:
        time.sleep(1)
        now = time.time()
        if LIFE["bye"] and now - LIFE["bye"] > 5:
            break
        if not LIFE["seen"] and now - LIFE["last"] > 90:
            break  # la ventana nunca abrio
        if LIFE["seen"] and now - LIFE["last"] > 300:
            break
    os._exit(0)


def _run_native_window(url):
    """Abre Gax en SU PROPIA ventana de programa (WebView2 de Windows, sin Edge ni Chrome y sin barra de direcciones).
    Bloquea hasta que se cierra la ventana. Devuelve False si no se pudo abrir (para usar el respaldo)."""
    try:
        os.environ.setdefault("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "--autoplay-policy=no-user-gesture-required")
        import webview
    except Exception as e:  # noqa: BLE001
        NATIVE_WIN["failed"] = "no se pudo cargar la ventana propia: %s" % e
        return False
    try:
        try:
            webview.settings["ALLOW_DOWNLOADS"] = True
        except Exception:
            pass
        win = webview.create_window("Gax", url, width=1280, height=820, min_size=(420, 560), text_select=True)

        def _shown(*a):
            NATIVE_WIN["shown"] = True

        def _closed(*a):
            os._exit(0)

        def _closing(*a):
            os._exit(0)
        try:
            win.events.closing += _closing
        except Exception:
            pass
        try:
            win.events.shown += _shown
            win.events.loaded += _shown
            win.events.closed += _closed
        except Exception:
            pass
        store = os.path.join(DATA, "datos-ventana", "webview")
        try:
            os.makedirs(store, exist_ok=True)
        except OSError:
            pass
        webview.start(private_mode=False, storage_path=store)
    except Exception as e:  # noqa: BLE001
        NATIVE_WIN["failed"] = "la ventana propia fallo: %s" % e
        return bool(NATIVE_WIN["shown"])  # si ya se habia abierto y luego se cerro con error, no se abre otra
    # webview.start() solo vuelve cuando se cerro la ventana
    return NATIVE_WIN["shown"]


def _open_window(url):
    exe = _find_browser()
    if exe:
        prof = os.path.join(DATA, "datos-ventana", "navegador")
        try:
            os.makedirs(prof, exist_ok=True)
            flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
            subprocess.Popen([
                exe, "--app=" + url, "--user-data-dir=" + prof, "--window-size=1280,820",
                "--no-first-run", "--no-default-browser-check", "--autoplay-policy=no-user-gesture-required",
                "--disable-save-password-bubble", "--disable-sync",
                "--disable-features=PasswordManagerOnboarding,AutofillServerCommunication,Translate",
            ], creationflags=flags)
            return True
        except Exception:
            pass
    return False  # nunca se abre en el navegador normal: Gax es una ventana propia


def _log_error(txt):
    """Guarda el error en Gax-datos/gax-error.log (el programa no tiene consola, asi queda algo que copiar)."""
    try:
        with open(os.path.join(DATA, "gax-error.log"), "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), txt))
    except Exception:
        pass


def _msgbox(title, text):
    """Aviso visible de Windows (sin depender de ningun componente extra). En otros sistemas no hace nada."""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, text, title, 0x10)
    except Exception:
        pass


def _selftest():
    """Prueba sin ventana: levanta el servidor local y pide la pantalla. Lo usa la compilacion automatica (GitHub)
    para no publicar nunca un programa que no abre. Codigo de salida 0 = todo bien."""
    index = os.path.join(RES, "static", "index.html")
    if not os.path.exists(index):
        index = os.path.join(RES, "index.html")
    CUR_INDEX[0] = index
    SERVER["token"] = "selftest"
    srv = _Server(("127.0.0.1", 0), _Handler)
    SERVER["port"] = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    bad = [m for m in ("webview", "clr", "pythonnet") if m in sys.modules]
    if bad:
        raise RuntimeError("el programa cargo componentes viejos: " + ", ".join(bad))
    req = urllib.request.Request("http://127.0.0.1:%d/?k=selftest" % SERVER["port"])
    with urllib.request.urlopen(req, timeout=10) as r:
        body = r.read().decode("utf-8", "replace")
        if r.status != 200 or "window.pywebview" not in body or "GAX_V" not in body:
            raise RuntimeError("la pantalla no se sirvio bien")
    if not _api_methods():
        raise RuntimeError("la pantalla no tiene metodos")
    # informativo: si la ventana propia no esta incluida, Gax igual abre (usa Edge/Chrome en modo aplicacion)
    try:
        import importlib.util
        has = importlib.util.find_spec("webview") is not None
        _log_error("selftest: ventana propia (pywebview) %s" % ("incluida" if has else "NO incluida"))
    except Exception:
        pass


def main():
    global API, LS_FILE
    index = os.path.join(RES, "static", "index.html")
    if not os.path.exists(index):
        index = os.path.join(RES, "index.html")
    index, RUN_V[0] = pick_index(index)
    CUR_INDEX[0] = index
    LS_FILE = os.path.join(DATA, "gax-ventana.json")
    API = Api()
    SERVER["token"] = base64.urlsafe_b64encode(os.urandom(24)).decode("ascii")
    srv = _Server(("127.0.0.1", 0), _Handler)
    SERVER["port"] = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    LIFE["last"] = time.time()
    url = "http://127.0.0.1:%d/?k=%s" % (SERVER["port"], SERVER["token"])
    # 1) ventana propia de programa (no usa Edge ni Chrome). Si Windows no la puede abrir, 2) respaldo: Edge/Chrome en modo aplicacion.
    if os.name == "nt" and "--sin-ventana-propia" not in sys.argv:
        threading.Thread(target=_watchdog, daemon=True).start()
        if _run_native_window(url):
            os._exit(0)
        if NATIVE_WIN["failed"]:
            _log_error(NATIVE_WIN["failed"] + " -> se usa Edge/Chrome en modo aplicacion")
        LIFE["last"] = time.time()
    if not _open_window(url):
        _log_error("No se pudo abrir la ventana (no se encontro Microsoft Edge ni Google Chrome).")
        _msgbox("Gax", "Gax no pudo abrir su ventana.\n\nNecesita Microsoft Edge (viene con Windows 10 y 11) o Google Chrome.\n"
                       "Instala uno de los dos y vuelve a abrir Gax.")
        os._exit(1)
    # Gax se cierra solo cuando se cierra su ventana (o si deja de dar señales por mucho rato)
    while True:
        time.sleep(1)
        now = time.time()
        if LIFE["bye"] and now - LIFE["bye"] > 5:
            break
        if not LIFE["seen"] and now - LIFE["last"] > 90:
            break  # la ventana nunca abrio
        if LIFE["seen"] and now - LIFE["last"] > 300:
            break
    os._exit(0)


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        try:
            _selftest()
            code = 0
        except BaseException as e:  # noqa: BLE001
            import traceback
            _log_error("selftest: " + traceback.format_exc())
            code = 1
        os._exit(code)
    try:
        main()
    except SystemExit:
        raise
    except BaseException:  # noqa: BLE001
        import traceback
        err = traceback.format_exc()
        _log_error(err)
        _msgbox("Gax - error al abrir", "Gax no pudo abrir.\n\nEl detalle quedo guardado en:\n%s\n\nUltima linea: %s" % (
            os.path.join(DATA, "gax-error.log"), err.strip().splitlines()[-1][:300]))
        os._exit(1)
