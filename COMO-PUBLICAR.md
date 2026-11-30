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
  Sus datos viven en la carpeta que la persona elige la primera vez (por defecto `Descargas\\Gax-datos`, desde programa v14; el puntero queda en `gax-datos.txt` junto a Gax.exe), no dentro de la carpeta del programa: no hay que copiar nada al actualizar. Gax es portable y ya no usa AppData.
- Motivo: un .exe que se descarga otro .exe, escribe un .bat oculto, se borra a si mismo y se reabre es exactamente el
  comportamiento de un troyano, y Microsoft Defender lo manda a cuarentena. Por eso se quito (ver LEEME.txt > FALSOS POSITIVOS).

## Si Defender igual marca una version nueva
1. Entra a https://www.microsoft.com/en-us/wdsi/filesubmission, elige «Software developer» y sube `Gax.exe` (o el zip) como falso positivo.
2. Cada release nueva es un archivo desconocido para Defender; la reputacion se gana con el tiempo y con descargas.
3. Lo que mas reduce los avisos de forma duradera es **firmar el .exe** (certificado de firma de codigo, Azure Trusted Signing o SignPath para proyectos abiertos).

## Celular (APK)
- El archivo se llama `apk/Gax.apk` (sin numero de version). Deja solo ese en la carpeta `apk/`.
- La logica de la app del celular vive en `apk.html`, asi que se actualiza sola igual que arriba.
- Un APK nuevo solo hace falta si cambias la parte nativa (permisos, icono). Ponlo en la carpeta `apk/` antes de crear
  la etiqueta y se adjunta a la release. Para instalarlo/actualizarlo en el celular sin hacerlo a mano usa la app Obtainium
  apuntando a `https://github.com/TU_USUARIO/TU_REPO` (avisa de cada release y la instala con un toque).
  El APK debe ir firmado con la MISMA llave que el instalado, si no Android lo rechaza.

## Archivos ocultos (los que empiezan con punto)
`.github`, `.gitattributes` y `.gitignore` son carpetas/archivos ocultos. Al subir a GitHub desde la web, actívalos en tu explorador
(Windows: pestaña Ver > Elementos ocultos; Mac: Cmd+Shift+punto) para que se suban también.
`.gitattributes` evita que Git cambie los saltos de línea; así el SHA-256 de `version.json` siempre coincide con los archivos.
