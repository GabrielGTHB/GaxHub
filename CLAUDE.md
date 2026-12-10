# Recordatorio para Claude: cada vez que subas la version de Gax

> **NO TE OLVIDES DE LAS NOVEDADES (pasa en CADA version):** si `GAX_V` de `win.html` sube, tiene que existir
> `novedades/v<N>.txt` con SOLO lo nuevo, y ese archivo debe ir DENTRO del zip y del commit. Desde v64 ya no falla: si falta, publica con el texto «Mejoras y correcciones» (pero escribe el log igual). Antes fallaba con: `Falta novedades/vN.txt: crea el log de esta version...`.
> Tambien debe borrarse el log de la version anterior (en `novedades/` solo queda uno).
> Antes de entregar el zip, revisa: `ls novedades/` muestra un solo archivo y es el de la version actual de `win.html`.

> **APK SIEMPRE ACTUALIZADO EN `apk/` (pasa en CADA entrega):** cada vez que el usuario te pase un APK, o subas `GAX_V`, reconstruye y firma
> el APK y deja el resultado en `apk/Gax.apk` DENTRO del zip del repo (reemplaza al viejo; nunca queda una version vieja ahi).
> En `apk/` solo debe existir `Gax.apk` (sin `Gax-vN.apk` ni copias). Al subir a GitHub, ese archivo reemplaza al anterior y la Release adjunta el nuevo.
> Antes de entregar el zip, comprueba que la version dentro de `apk/Gax.apk` (`assets/public/app.html` y `index.html` `var B=`) es la misma `GAX_V` de `apk.html`.
> El APK suelto `Gax-v<N>.apk` se entrega aparte, fuera del repo.

Haz TODO esto tu mismo, sin que te lo pidan:

1. Sube `GAX_V` en el/los html que cambien (`win.html` y/o `apk.html`) y copia `win.html` a `windows/static/index.html`.
2. **Log nuevo:** crea `novedades/v<N>.txt` (N = nuevo `GAX_V` de `win.html`) con SOLO lo que trae esa version
   (una linea por novedad, en espanol simple, sin repetir nada de versiones anteriores). Este paso nunca se salta, aunque el cambio sea chico.
3. **Borra el log viejo:** elimina el `novedades/v<N-1>.txt` anterior. En `novedades/` solo debe quedar el de la version actual.
4. Corre `python tools/make_version.py` (desde v64 no falla por logs: ignora los viejos y el workflow «Publicar pantalla» los borra solo con --prune) y deja `version.json` actualizado.
5. `novedades_apk.txt` (log del celular) solo se toca si el usuario cambia algo del celular: mismo criterio, reemplazalo
   con SOLO lo nuevo del APK. Si el usuario dice que el celular quede intacto, no lo toques.
6. **APK:** reconstruye y firma `apk/Gax.apk` con `python tools/build_apk.py --p12 <gax-firma.p12> --pass <clave>` para que quede en la misma version que `apk.html` (pide al usuario el .p12 y la clave si no los tienes; nunca los metas al repo). `build_apk.py` ya mete solo `tools/native/classes4.dex` (puente nativa que guarda el .conf de la VPN en Descargas); si cambias `tools/native/make_native_dex.py`, regenera ese dex y revisalo con `tools/native/check_dex.py`. Entrega tambien el APK suelto como `Gax-v<N>.apk`.
7. Entrega el repo completo en un zip.
8. **Dos repositorios:** este (Code, privado) es donde se trabaja. Al subir a `main` los cambios de pantalla, el workflow «Publicar pantalla» los manda solo a GaxHub (publico). Para un programa nuevo se sube una etiqueta (`git tag vN`) y el workflow «Release» compila y publica en GaxHub. No subas `version.json` aqui: se genera dentro del workflow.


> **LOG VISIBLE EN EL CELULAR:** `apk.html` lleva una copia de `novedades_apk.txt` en `window.GAX_NOTES` (primera linea del archivo, junto a `GAX_V`) y las notas de antes en `GAX_NOTES_OLD`. La ventana «Novedades» (Ajustes › Actualizaciones › Ver novedades, o menu «Más») las muestra sin internet. Cuando cambies `novedades_apk.txt`, actualiza tambien `GAX_NOTES`.
