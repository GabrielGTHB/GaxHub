#!/usr/bin/env python3
"""Despues de `npx cap add android`: mete la VPN WireGuard y la puente GaxNative en el proyecto Android."""
import os, re, shutil, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
AND = os.path.join(ROOT, "android")
APP = os.path.join(AND, "app")
WG = "1.0.20260102"          # com.wireguard.android:tunnel
DESUGAR = "2.0.3"


def rw(path, fn):
    s = open(path, encoding="utf-8").read()
    s2 = fn(s)
    if s2 == s:
        print("  (sin cambios en %s)" % os.path.relpath(path, ROOT))
    open(path, "w", encoding="utf-8", newline="\n").write(s2)


def gradle(s):
    if "tunnel:" not in s:
        s = re.sub(r"(\n\s*dependencies\s*\{)",
                   r"\1\n    implementation 'com.wireguard.android:tunnel:%s'\n    coreLibraryDesugaring 'com.android.tools:desugar_jdk_libs:%s'" % (WG, DESUGAR),
                   s, count=1)
    if "coreLibraryDesugaringEnabled" not in s:
        s = re.sub(r"(\n\s*android\s*\{)",
                   r"\1\n    compileOptions {\n        sourceCompatibility JavaVersion.VERSION_17\n        targetCompatibility JavaVersion.VERSION_17\n        coreLibraryDesugaringEnabled true\n    }",
                   s, count=1)
    code = os.environ.get("GAX_VERSION_CODE", "100001")
    name = os.environ.get("GAX_VERSION_NAME", "vpn")
    s = re.sub(r"versionCode\s+\d+", "versionCode " + code, s, count=1)
    s = re.sub(r'versionName\s+"[^"]*"', 'versionName "%s"' % name, s, count=1)
    return s


def manifest(s):
    if 'xmlns:tools' not in s:
        s = s.replace("<manifest ", '<manifest xmlns:tools="http://schemas.android.com/tools" ', 1)
    if "GoBackend$VpnService" not in s:
        svc = ('\n        <service android:name="com.wireguard.android.backend.GoBackend$VpnService"'
               '\n            android:exported="false" tools:replace="android:exported"'
               '\n            android:permission="android.permission.BIND_VPN_SERVICE">'
               '\n            <intent-filter><action android:name="android.net.VpnService" /></intent-filter>'
               '\n        </service>\n    ')
        s = s.replace("</application>", svc + "</application>", 1)
    s = s.replace('android:allowBackup="true"', 'android:allowBackup="false"')  # la clave de la VPN no debe ir a copias
    return s


def main():
    if not os.path.isdir(APP):
        sys.exit("No existe android/app. Corre antes: npx cap add android")
    rw(os.path.join(APP, "build.gradle"), gradle)
    rw(os.path.join(APP, "src", "main", "AndroidManifest.xml"), manifest)
    jdir = os.path.join(APP, "src", "main", "java", "com", "gax", "panel")
    os.makedirs(jdir, exist_ok=True)
    for f in ("MainActivity.java", "GaxNative.java", "GaxVpnPlugin.java"):
        shutil.copy(os.path.join(ROOT, "tools", "native", "java", f), os.path.join(jdir, f))
    res = os.path.join(ROOT, "native_res")
    dst = os.path.join(APP, "src", "main", "res")
    if os.path.isdir(res):
        for d, _, files in os.walk(res):
            for f in files:
                rel = os.path.relpath(os.path.join(d, f), res)
                t = os.path.join(dst, rel)
                os.makedirs(os.path.dirname(t), exist_ok=True)
                shutil.copy(os.path.join(d, f), t)
    print("Proyecto Android parchado.")


main()
