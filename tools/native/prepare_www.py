#!/usr/bin/env python3
"""Arma la carpeta www/ (la pantalla de la app) igual que build_apk.py, pero para el proyecto Gradle:
saca assets/public del APK base (apk/Gax.apk), pone apk.html como app.html, fija la version base en index.html
y guarda los iconos/splash del APK actual en native_res/ para conservarlos."""
import os, re, shutil, sys, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BASE = os.path.join(ROOT, "apk", "Gax.apk")
APKHTML = os.path.join(ROOT, "apk.html")
WWW = os.path.join(ROOT, "www")
RES = os.path.join(ROOT, "native_res")
SKIP = {"cordova.js", "cordova_plugins.js"}  # los regenera `cap sync`


def main():
    m = re.search(r"GAX_V\s*=\s*(\d+)", open(APKHTML, encoding="utf-8").read(6000))
    if not m:
        sys.exit("No encontre GAX_V en apk.html")
    v = int(m.group(1))
    for d in (WWW, RES):
        shutil.rmtree(d, ignore_errors=True)
    z = zipfile.ZipFile(BASE)
    n_www = n_res = 0
    for info in z.infolist():
        n = info.filename
        if n.endswith("/"):
            continue
        if n.startswith("assets/public/"):
            rel = n[len("assets/public/"):]
            if rel in SKIP:
                continue
            data = z.read(n)
            if rel == "app.html":
                data = open(APKHTML, "rb").read()
            elif rel == "index.html":
                s, k = re.subn(r"var B=\d+,S=null;", "var B=%d,S=null;" % v, data.decode("utf-8"))
                if k != 1:
                    sys.exit("No encontre 'var B=..' en index.html del APK")
                data = s.encode("utf-8")
            dst = os.path.join(WWW, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            open(dst, "wb").write(data)
            n_www += 1
        elif re.match(r"res/(mipmap|drawable)[^/]*/(ic_launcher[^/]*|splash)\.png$", n):
            parts = n.split("/")
            parts[1] = re.sub(r"-v\d+$", "", parts[1])  # mipmap-hdpi-v4 -> mipmap-hdpi
            dst = os.path.join(RES, *parts[1:])
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            open(dst, "wb").write(z.read(n))
            n_res += 1
    if not os.path.exists(os.path.join(WWW, "index.html")):
        sys.exit("El APK base no trae assets/public/index.html")
    if not os.path.exists(os.path.join(WWW, "app.html")):
        shutil.copy(APKHTML, os.path.join(WWW, "app.html"))
    # misma configuracion de Capacitor que usa el APK actual
    open(os.path.join(ROOT, "capacitor.config.json"), "wb").write(z.read("assets/capacitor.config.json"))
    print("www:", n_www, "archivos | iconos:", n_res, "| GAX_V =", v)


main()
