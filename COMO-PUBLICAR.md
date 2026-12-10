# IMPORTANTE: ahora hay dos repositorios

- **Code (privado):** aqui esta todo el codigo y aqui se trabaja (`windows/`, `tools/`, `novedades/`, `win.html`, `apk.html`, `index.html`).
- **GaxHub (publico):** solo lleva `win.html`, `apk.html`, `version.json`, `index.html` (la web) y las Releases con las descargas. **No se edita a mano.** Gax sigue leyendo `GabrielGTHB/GaxHub`, asi que la app no cambia.

Que pasa al publicar:
- **Cambio de pantalla:** sube los cambios a `main` de Code. El workflow «Publicar pantalla» genera `version.json` y lo envia a GaxHub solo.
- **Programa nuevo (Gax.exe):** sube la etiqueta en Code (`git tag v11` y `git push origin v11`). El workflow «Release» compila, crea la release en GaxHub y actualiza `version.json`.
- **Una sola vez:** crea un token (GitHub > Settings > Developer settings > Fine-grained tokens) con acceso solo a GaxHub y permiso Contents: Read and write. Guardalo en Code > Settings > Secrets and variables > Actions > New repository secret, con el nombre `GAXHUB_TOKEN`. Los tokens vencen: renuevalo cuando falle la publicacion.
- En lo que sigue de este documento, «subir a `main`» significa subir a `main` de Code, y «Releases» se refiere a las de GaxHub.

---

# Como publicar una version nueva

## Solo cambios de pantalla (win.html / apk.html)
1. Edita `win.html` y `apk.html` y sube `GAX_V` (el MISMO numero en los dos).
2. Crea `novedades/vN.txt` (N = el nuevo `GAX_V`) con SOLO lo nuevo de esa version (una linea por novedad) y BORRA el log
   anterior: en `novedades/` solo puede quedar un archivo. Eso es lo que la gente ve en la ventana "Hay una versión nueva".
   `make_version.py` se niega a correr si falta el log de la version o si queda uno viejo.
3. Corre `python tools/make_version.py` y sube todo (html + novedades/vN.txt + version.json) en el mismo commit a `main`.
   Al abrir Gax (PC o celular) aparece la ventana con las novedades y cada persona elige si instalar o no.
   Copia tambien `win.html` a `windows/static/index.html` (son el mismo archivo).

Si solo cambias el celular, sube `GAX_V` solo en `apk.html`: `make_version.py` guarda `v_apk` y la PC no ve ninguna actualizacion.

## Cambios del programa de Windows (app.py)
1. Cambia lo que necesites en `windows/app.py` y sube `NATIVE_V` (ej. de 10 a 11). Sube tambien `filevers`/`prodvers`/`FileVersion`/`ProductVersion` en `windows/version_info.txt` al mismo numero (1, 0, N, 0).
2. Escribe en `native_min.txt` un numero SOLO si la pantalla nueva no funciona nada sin lo nuevo de app.py. Si la pantalla puede avisar "actualiza el programa" y seguir (como la importacion PPPoE), NO lo subas: cada vez que lo subes, todas las PCs con el programa viejo se quedan sin la pantalla nueva hasta bajar el zip a mano.
   `make_version.py` ya escribe solo la version del programa (`program.v`, sale de `NATIVE_V`) en `version.json`; Gax usa ese dato para mostrar el boton «Descargar programa nuevo».
   Asi las PCs con el programa viejo no aplican la pantalla nueva hasta actualizar el programa.
3. Sube los cambios a `main` y crea la release:
   `git tag v11` y `git push origin v11`  (o en GitHub: Actions > Release > Run workflow).
4. GitHub compila Gax en **modo carpeta**, lo comprime en `Gax-windows.zip`, lo publica en Releases junto con `SHA256SUMS.txt`
   y actualiza `version.json` solo (campo `program`).

## Como se actualiza el programa de Windows (v10 en adelante)
- La **pantalla** (win.html) se sigue actualizando sola desde GitHub, igual que antes.
- El **programa** (Gax.exe) ya NO se descarga, reemplaza ni reabre solo: Gax solo AVISA que hay uno nuevo y muestra el enlace a
  `https://github.com/<usuario>/<repo>/releases/latest`. La persona baja `Gax-windows.zip`, lo descomprime y abre `Gax\Gax.exe`.
  Sus datos viven en la carpeta `Gax-datos` que Gax.exe crea solo junto al programa (desde programa v42 ya no pregunta nada). Al descomprimir una version nueva encima, esa carpeta no se toca; si se descomprime en otro sitio, Gax copia solo los datos que encuentre de versiones anteriores. Si la persona cambia la carpeta desde Ajustes, queda anotada en `gax-datos.txt` junto a Gax.exe.
- Motivo: un .exe que se descarga otro .exe, escribe un .bat oculto, se borra a si mismo y se reabre es exactamente el
  comportamiento de un troyano, y Microsoft Defender lo manda a cuarentena. Por eso se quito (ver LEEME.txt > FALSOS POSITIVOS).

## Si Defender igual marca una version nueva
1. Entra a https://www.microsoft.com/en-us/wdsi/filesubmission, elige «Software developer» y sube `Gax.exe` (o el zip) como falso positivo.
2. Cada release nueva es un archivo desconocido para Defender; la reputacion se gana con el tiempo y con descargas.
3. Lo que mas reduce los avisos de forma duradera es **firmar el .exe** (certificado de firma de codigo, Azure Trusted Signing o SignPath para proyectos abiertos).

## Celular (APK)
- `apk/Gax.apk` es el instalador del celular y **debe estar siempre en la misma version que la PC**. Trae adentro `apk.html` (la pantalla) y la version base en `index.html` (`var B=`).
- Cada vez que subas `GAX_V`, reconstruye y firma el APK con tu llave (el MISMO `gax-firma.p12`, si no el celular no lo instala encima del anterior):
  `python tools/build_apk.py --p12 gax-firma.p12 --pass TU_CLAVE`   (necesita `pip install cryptography`)
  Eso cambia `app.html` e `index.html` dentro de `apk/Gax.apk`, lo alinea y lo firma (v1 + v2).
- Sube `apk/Gax.apk` junto con los html en el mismo commit. **Nunca subas el .p12 ni su clave** (el .gitignore ya ignora `*.p12`).
- Si el APK "no se sube": revisa con `git status` / `git check-ignore -v apk/Gax.apk` (un ignore global con `*.apk` lo salta en silencio; el `.gitignore` del repo ya lo fuerza, y si hace falta usa `git add -f apk/Gax.apk`). Ademas la release de GitHub ahora adjunta `apk/Gax.apk` y lo lista en SHA256SUMS.txt.
- **Puente nativa (v56):** el APK es Capacitor sin plugins y un WebView solo no puede guardar archivos. Por eso `tools/native/` trae `GaxNative`:
  `GaxNative.saveFile(nombre, texto)` guarda el .conf en Descargas (MediaStore, Android 10+, sin permisos) y `GaxNative.openWireGuard()` abre WireGuard.
  `tools/native/make_native_dex.py` genera `tools/native/classes4.dex` (no hace falta Android Studio) y `tools/native/check_dex.py` lo revisa.
  `build_apk.py` lo mete solo en cada build. Solo llega al celular instalando el APK (no se actualiza por GitHub como la pantalla); la pantalla
  detecta si existe `window.GaxNative` y, si no, avisa de instalar el APK nuevo y deja las alternativas (Datos a mano, QR, Copiar todo).
- Aun asi la app del celular se sigue actualizando sola desde GitHub (`apk.html`); el APK nuevo solo sirve para instalar de cero ya en la ultima version.

## Archivos ocultos (los que empiezan con punto)
`.github`, `.gitattributes` y `.gitignore` son carpetas/archivos ocultos. Al subir a GitHub desde la web, actívalos en tu explorador
(Windows: pestaña Ver > Elementos ocultos; Mac: Cmd+Shift+punto) para que se suban también.
`.gitattributes` evita que Git cambie los saltos de línea; así el SHA-256 de `version.json` siempre coincide con los archivos.

## APK automático en cada Release (v64)
El workflow «Release» ahora construye y firma el APK solo (`tools/build_apk.py`) con la pantalla `apk.html` actual y lo publica en GaxHub como `Gax.apk` y `Gax-vN.apk`.
**Una sola vez**, guarda tu llave como secretos en Code > Settings > Secrets and variables > Actions:
- `GAX_P12_B64`: en PowerShell `[Convert]::ToBase64String([IO.File]::ReadAllBytes("C:\ruta\gax-firma.p12")) | Set-Clipboard` y pega el resultado.
- `GAX_P12_PASS`: la clave del .p12.
Sin esos dos secretos el workflow falla a propósito (así nunca sale un APK sin firmar o con otra firma). El .p12 y su clave no se suben al repositorio.

## Usar Gax desde lejos (v64)
- Celular: Ajustes > «Usar Gax desde lejos» (VPN fácil, dirección de internet y respaldo) y «Probar conexión». Las lecturas prueban casa y lejos casi a la vez; las escrituras van por un solo camino.
- PC/laptop (programa v53): Ajustes > «Dirección desde lejos» (IP de la VPN o nombre IP Cloud); prueba primero la IP de casa y recuerda cuál funcionó.
