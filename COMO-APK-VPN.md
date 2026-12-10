# APK con la VPN dentro de Gax (prueba)

Esto compila un APK nuevo de Gax que lleva WireGuard adentro, asi el usuario ya no instala otra app.
Lo hace GitHub solo (no necesitas Android Studio) y lo firma con TU misma llave, para que se instale encima del Gax que ya tienen.
**Es una primera version sin probar:** puede fallar la compilacion. Si pasa, copia aqui las ultimas lineas del paso rojo.

## 1. Crear el workflow (en la rama principal)
1. En el repositorio **Code**: **Add file > Create new file**.
2. Nombre: `.github/workflows/apk-con-vpn.yml`
3. Pega el contenido del archivo `apk-con-vpn.yml` de este zip y **Commit changes**.
   (No hace nada solo: solo se corre a mano.)

## 2. Subir el resto en una rama aparte (para no publicar nada a tus clientes)
1. Arriba a la izquierda, donde dice `main`, escribe `vpn-integrada` y pulsa **Create branch**.
2. Ya dentro de esa rama: **Add file > Upload files** y arrastra la carpeta `tools` y los archivos `apk.html` y `win.html` de este zip (reemplazan a los que existen). `win.html` solo trae los Ajustes rediseñados de la PC.
3. **Commit changes** (directo a la rama `vpn-integrada`).

## 3. Guardar tu llave como secreto
1. En Windows abre PowerShell y escribe (cambia la ruta por la de tu llave):
   `[Convert]::ToBase64String([IO.File]::ReadAllBytes("C:\ruta\gax-firma.p12")) | Set-Clipboard`
2. Code > **Settings > Secrets and variables > Actions > New repository secret**:
   - Nombre `GAX_P12_B64`, valor: pega lo copiado.
   - Nombre `GAX_P12_PASS`, valor: la clave de tu llave.

## 4. Compilar
1. **Actions > APK con VPN (prueba) > Run workflow**, elige la rama `vpn-integrada` y ejecuta.
2. Tarda varios minutos. Al terminar, abajo en **Artifacts** baja `Gax-vpn-apk`, descomprimelo e instala `Gax-vpn.apk` en tu celular.
3. En el paso "Alinear y firmar" fijate que los dos SHA-256 sean iguales: asi se instala encima del Gax actual.

## 5. Probar
Ajustes > Conectar desde lejos > Crear VPN > **Activar la VPN en Gax** > acepta el aviso de Android > **Probar VPN**.
Prueba tambien con datos moviles (Wi-Fi apagado).
