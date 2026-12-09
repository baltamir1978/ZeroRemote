<p align="center"><img src="store/icon.png" width="96" alt="Icono de ZeroRemote"></p>

<h1 align="center">ZeroRemote</h1>

<p align="center"><b>La pantalla, el teclado y los archivos del M5Stack Cardputer Zero en el navegador</b><br>En el lanzador del aparato se llama <b>Remote</b>.</p>

<p align="center"><img alt="versión: 0.5.0" src="https://img.shields.io/badge/versi%C3%B3n-0.5.0-2E7D32"> <img alt="Cardputer Zero: Debian 13" src="https://img.shields.io/badge/Cardputer%20Zero-Debian%2013-E4002B?logo=debian&logoColor=white"> <img alt="LVGL: 9.5" src="https://img.shields.io/badge/LVGL-9.5-1F6FEB"> <img alt="tienda: CardputerZero" src="https://img.shields.io/badge/tienda-CardputerZero-555555"></p>

La pantalla del **M5Stack Cardputer Zero** en el navegador, en directo, su teclado y sus
archivos: para manejarlo desde el móvil o el portátil sin tocarlo y pasarle música, fotos o
tracks.

> **Sin Tailscale no funciona nada.** Hace falta [Tailscale](https://tailscale.com) en el
> Cardputer y en el móvil (o el portátil), con la misma cuenta. El servicio sólo escucha en la
> IP de Tailscale del aparato: no se llega a él desde la wifi ni desde internet, y sin Tailscale
> la app Remote se queda en «Waiting for Tailscale...».

En el Cardputer, la app **Remote** del lanzador enseña un **código QR con la dirección**
(escanéalo con la cámara del móvil) y dos interruptores: **pantalla remota** y **compartir
archivos** (este empieza apagado).

<p align="center"><img src="screenshot/remote.png" alt="La app Remote en el Cardputer: código QR, interruptores de pantalla remota y compartir archivos, dirección y quién mira" width="320"></p>

La dirección es `http://<IP de Tailscale>:8320/` (también `http://cpzero:8320/` si el nombre
resuelve; en Android con «DNS privado» no lo hace). Se puede añadir a la pantalla de inicio
desde el menú del navegador.

<p align="center"><img src="docs/captura.png" alt="ZeroRemote en un móvil: la pantalla del Cardputer con el lanzador y los botones de teclas" width="300"> <img src="docs/archivos.png" alt="Los archivos del Cardputer en el móvil, en modo oscuro: carpetas, subir, descargar y borrar" width="300"></p>

## Qué hace

- **Pantalla en directo** (320×170). Sólo se mandan las filas que cambian: en un menú, unos
  cientos de bytes por cambio; con una foto a pantalla completa, unos 44 KB. Hasta 20
  actualizaciones por segundo. Se amplía con la tarjeta gráfica del móvil (WebGL2) al tamaño
  real de su pantalla, de tres formas: **Píxel** (cuadrados nítidos), **Suave** (xBR: redondea
  diagonales y curvas; la de por defecto) y **Nítido** (bicúbica + el afilado de AMD FSR 1).
- **Sonido**: el botón *Sonido* deja oír en el móvil lo que suena en el Cardputer (música,
  vídeos, las teclas del lanzador), unos 44 KB/s con un cuarto de segundo de retraso. *Callar
  altavoz* silencia el del Cardputer mientras escuchas; vuelve a sonar al dejar de escuchar.
- **Aparato**: batería (con lo que gasta y las horas que quedan), CPU (uso, temperatura, MHz),
  memoria libre, espacio en la tarjeta, la wifi y su señal, desde cuándo está encendido, los
  **registros** del lanzador, de ZeroRemote, de ZeroPower o del sistema, y **Reiniciar** y
  **Apagar** (piden confirmar; sólo con la pantalla remota encendida).
- **Teclado**: botones para Esc, Tab, Enter, flechas, borrar y espacio (mantenerlos pulsados
  mantiene la tecla: un Esc largo sale de las apps), el teclado del móvil para escribir, y
  cualquier teclado físico tecla a tecla.
- **Batería, consumo y FPS** en la cabecera, y **modo claro u oscuro** con el botón ☀/☾ (sin
  tocarlo, el del sistema).
- **Tocar la pantalla** la despierta y, si está la pantalla de bloqueo del lanzador, la
  desbloquea (TAB + ENTER) y te deja en el lanzador. **En el lanzador, tocar a un lado u otro
  de la imagen** es como sus flechas «‹ ›» (pasa de app) y **en el centro**, ENTER (la abre).
  El servicio mira la imagen y sólo lo hace en esas pantallas: dentro de una app no manda nada.
- **Los mismos interruptores que la app**, arriba de la página. Mientras uno de los dos esté
  encendido la web sigue funcionando, así que desde ella se puede encender el otro; si se
  apagan los dos (lo pregunta antes), sólo se vuelve a encender desde la app del Cardputer.
- **Archivos** (debajo, en la misma página): Música, Imágenes, Vídeos, Descargas, Documentos y
  Tracks GPS. Subir desde el móvil (con barra; nunca pisa un archivo, crea «nombre (1)»),
  abrir en el navegador tocando el nombre (fotos, audio, vídeo —se puede adelantar—, PDF y
  texto; lo demás se descarga), descargar con ⬇, crear carpetas y borrar. Nada fuera de esas carpetas. Unos 2,4 MB/s de
  subida y 2,3 de bajada por Tailscale.

## Cómo funciona

Un servicio en Python (sólo la biblioteca estándar) en el propio Cardputer, como servicio del
sistema que corre con el usuario del aparato (no root), y la app Remote (C++ y LVGL):

- Lee la pantalla de `/dev/fb0` (RGB565) unas 20 veces por segundo **sólo mientras hay
  alguien mirando**; sin nadie conectado, duerme.
- Manda las franjas de filas que cambian, comprimidas con zlib, por un WebSocket. El navegador
  las descomprime (`DecompressionStream`) y las pinta en un `<canvas>`.
- El sonido sale por otro WebSocket (`/audio`): `pw-record` graba el «monitor» del altavoz
  (lo que sale por él, aunque esté silenciado) en PCM de 16 bits, mono, 22 050 Hz, y el
  navegador lo encadena trozo a trozo con Web Audio.
- Las teclas se escriben en el propio dispositivo del teclado (`/dev/input/event3`): el
  lanzador, las apps y ZeroPower las reciben como si fueran de verdad. Sin root ni `uinput`.
- Escucha **sólo en la IP de Tailscale** del aparato y rechaza clientes de fuera de
  `100.64.0.0/10`. En una wifi ajena (o en el punto de acceso del móvil) nadie más lo ve.
- Los interruptores van en `~/.config/zeroremote/remote.conf` (los cambia la app; el servicio
  lo mira cada 2 s). Con los dos apagados el servicio no escucha en la red.

Medidas en el Cardputer: leer la pantalla 0,1 ms; comprimir una foto entera 11 ms.

## Instalar

La forma más fácil es la **tienda de apps** del propio Cardputer Zero. También se puede bajar el `.deb` de la última versión de **[Releases](../../releases/latest)** e instalarlo con `sudo apt install ./ZeroRemote_*_arm64.deb`. Es un `.deb` con la app y el servicio. Para compilarlo e instalarlo desde un ordenador con SSH al Cardputer:

```sh
Tools/instalar.sh          # compila, prueba e instala en cpzero; o Tools/instalar.sh <host>
```

Hace falta que el usuario del aparato (uid 1000) esté en los grupos `video` e `input` (el del
Cardputer ya lo está) y Tailscale en el Cardputer y en el móvil.

**Ojo:** el lanzador (hasta la 0.6.111 por lo menos) se cae al arrancar si alguna app trae un
icono PNG de 16 bits por canal
([CardputerZero/launcher#268](https://github.com/CardputerZero/launcher/issues/268), arreglado en
el PR #280). No hay límite de apps. El instalador se niega si un icono de Remote es de 16 bits y
avisa si lo es el de otra app del aparato.

Opciones (`python3 -m zeroremote --help`): `--port`, `--fps`, `--listen <ip>` (por defecto la
de Tailscale), `--any-client` (sólo para pruebas).

## Pruebas

```sh
python3 -m unittest -v tests/test_zeroremote.py   # servicio: WebSocket, archivos, API
Tools/compilar.sh pruebas                          # app: simulador + ctest
```

## Licencia

MIT. La ampliación (los sombreadores de `web/upscale.js`), la forma de grabar el sonido y la
idea del panel *Aparato* vienen de [BlackLight](https://github.com/rwr0N1N/BlackLight), de
rwr0n1n (MIT).
