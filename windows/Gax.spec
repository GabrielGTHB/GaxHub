# -*- mode: python ; coding: utf-8 -*-
# Modo carpeta (onedir): dist/Gax/Gax.exe + dist/Gax/_internal.
# El modo "un solo archivo" (--onefile) empaqueta todo en un blob comprimido que se descomprime en %TEMP% al abrir;
# eso es justo lo que Microsoft Defender suele marcar como virus. En modo carpeta no pasa.


a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=[],
    datas=[('static', 'static')],
    hiddenimports=['tkinter', 'tkinter.ttk', 'tkinter.filedialog'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['webview', 'clr', 'clr_loader', 'pythonnet'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Gax',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['icon.ico'],
    version='version_info.txt',
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='Gax',
)
