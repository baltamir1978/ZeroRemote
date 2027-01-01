# ZeroRemote

La pantalla, el teclado y los archivos del **M5Stack Cardputer Zero** desde el navegador, por
Tailscale (`http://<IP de Tailscale>:8320/`), y la app **Remote** del lanzador que los enciende
y apaga y enseña la dirección en un QR. Qué hace y cómo se usa está en `README.md`; aquí va lo
que hace falta para tocarlo.

De `~/Proyectos/CLAUDE.md` valen el estilo (comentarios, documentación y commits en español
explicando el porqué; pocas dependencias; lógica pura con pruebas), que el repositorio es
**público** y la entrega (commit que empieza por la versión, push). La **web está en español**
(es para Bruno); la **app, en inglés**, como las demás del Cardputer (podría ir a la tienda).

## Qué hay en el repositorio

Dos partes que van en el mismo `.deb`:

- **El servicio** (`zeroremote/`, Python 3.13, **sólo biblioteca estándar**: en el Cardputer no
  se instala nada con pip). Se instala en `/usr/lib/zeroremote` y corre como servicio del
  sistema con `User=1000` (`packaging/zeroremote.service`), como zeropowerd: la tienda sólo
  admite unidades en `usr/lib/systemd/system` que no corran como root.
  - `ws.py` WebSocket mínimo; `screen.py` framebuffer y franjas de filas que cambian; `keys.py`
    escribir `input_event` en el teclado; `files.py` carpetas compartidas y comprobación de
    rutas; `config.py` interruptores y fichero de estado; `server.py` asyncio (HTTP, WebSocket,
    API de archivos, bucle que vigila los interruptores).
  - Página en `zeroremote/web/index.html`, sin dependencias: pantalla + botones arriba y
    archivos debajo, en la misma página (Bruno: «no hacen falta pestañas»).
- **La app Remote** (C++17 + LVGL 9.5, base de ZeroPower, que viene de la plantilla oficial):
  `src/`, `CMakeLists.txt`, `cmake/`, `assets/`. Es una sola pantalla (`HomeScreen`, en
  `src/view/screens/home_screen.*`): QR (`lv_qrcode`, activado en los dos `lv_conf_*.h`), dos
  interruptores y quién mira. La lógica pura en `src/model/remote_settings.*` con
  `tests/remote_model_test.cpp`.

## Cómo hablan la app y el servicio

- **Interruptores**: `~/.config/zeroremote/remote.conf` (`screen=on|off`, por defecto on;
  `files=on|off`, por defecto **off**). La app lo reescribe con temporal + rename; el servicio
  mira la fecha cada 2 s. Los valores por defecto están en `config.py` y en
  `remote_settings.h`: **tienen que coincidir**.
- **Estado**: el servicio escribe `$XDG_RUNTIME_DIR/zeroremote/status` (`listening`, `url`,
  `screen`, `files`, `clients`, `last_client`) cada 2 s; la app lo lee cada 0,5 s.
- **La web también cambia los interruptores** (`POST /api/settings?screen=on|off&files=on|off`,
  permitido aunque archivos esté apagado: es como se enciende). Escribe el mismo fichero y el
  mismo texto que la app (`config.settings_text` = `remote::settings_text`) y lo aplica ya. La
  app relee el fichero cada 0,5 s para no pisar un cambio de la web.
- Con los dos interruptores apagados el servicio cierra el puerto. Apagar la pantalla corta a
  quien mira; apagar archivos corta una subida a medias.

## Detalles que costó averiguar

- Protocolo de la pantalla: binario = franja (`<BHH` tipo 1, fila, nº de filas + zlib de
  RGB565); texto = JSON. Del navegador: `{"t":"key","code":n,"down":bool}`,
  `{"t":"tap","code":n}`, `{"t":"wake"}`. Del servidor: `{"t":"status",...}` cada 3 s y
  enseguida tras una tecla. Cada cliente lleva su «último cuadro enviado»: uno lento recibe
  menos imágenes, nunca rotas (`writer.drain()` es lo que frena).
- Archivos: raíces Music, Pictures, Videos, Downloads, Documents y Tracks (ZeroGPS) bajo
  `$HOME`; toda ruta pasa por `files.resolve` (realpath + `commonpath`, también enlaces). Subir
  escribe en `<nombre>.part` (oculto) y renombra; nunca pisa («nombre (1)»); deja 200 MB libres.
  API: `GET /api/info`, `GET /api/files`, `GET /api/download`, `POST /api/upload|mkdir|delete`
  con `root` y `path` en la query (subir: el cuerpo en crudo, no multipart).
- Teclas: letras, números y teclas de control, con los códigos de `linux/input-event-codes.h`.
  **Los signos no**: cada uno tiene su código en la capa Sym del `tca8418c` (51 es «&», no la
  coma; 90 es la coma), según `/usr/share/keymaps/tca8418_keypad_m5stack_keymap.map`.
  `keys.symbols` lo lee (con copia de reserva) y la web lo recibe en `/api/info` (`symbols`).
  Van siempre sin Mayúsculas. No hay ñ, tildes, ¿, ¡ ni €: la web avisa.
- **Despertar y desbloquear** (tocar la pantalla en la web → `{"t":"wake","unlock":true}`):
  Mayúsculas hasta que hay brillo (el salvapantallas a veces no enciende a la primera) y, si
  `screen.is_lockscreen` ve el aviso amarillo «Press TAB/ENTER to unlock» (franja x 60-180,
  y 2-17: ≥ 40 px amarillos, ≤ 25 %, y ≥ 75 % amarillo o negro), TAB + ENTER, hasta 3 tandas.
  Ajustado con capturas reales (`tests/data/top_*.bin`, las 20 filas de arriba): bloqueo
  110-144 px amarillos, lanzador 0. Dentro de una app no se manda nada.
- **Tocar a los lados en el lanzador** (`{"t":"touch","x":0..1}`; la web manda dónde se tocó):
  apagada o bloqueada → como arriba; si `screen.is_launcher_home` (≥ 40 px amarillos del
  «ZERO» en x 4-46, y 3-17, **y** las dos flechas grises en x 3-16 / 303-317, y 77-98) y
  x < 0,25 o > 0,75 → flecha izquierda/derecha, en medio → ENTER; si no, nada. Hacen falta las flechas: IP Panel
  también tiene un título amarillo ahí («IP INFO»). Datos de prueba: `tests/data/mid_home.bin`
  (filas 76-99 del lanzador).
- **9-dic-2026: no era por el número de apps.** Según los responsables (al cerrar launcher#268 el
  25-nov-2026), lo tumba un icono PNG de 16 bits por canal; arreglado en el PR #280, aún sin
  publicar en la 0.6.111. `Tools/instalar.sh` ya no cuenta apps: se niega si un PNG del lanzador
  en nuestro `.deb` pasa de 8 bits por canal y avisa si lo tiene otra app del aparato (lee el
  byte 24 de la cabecera, la profundidad de IHDR). Lo de abajo queda como historia.
- **El lanzador (APPLaunch 0.6.105) se cae al arrancar con 20 apps**
  (`free(): invalid next size`; [launcher#268](https://github.com/CardputerZero/launcher/issues/268)).
  `Tools/instalar.sh` se niega si ya hay 19. **24-nov-2026: no se reproduce.** Los responsables no
  lo consiguen en 0.6.109 (sin publicar en apt) y nosotros tampoco en 0.6.105 con 20 y 24 entradas
  (su `.desktop` de prueba y copias de apps reales). Aquel día las 20 incluían cuatro paquetes que
  ya no se pueden reinstalar (factorytest, el GPS de la LoRa, IR Chat, Keyboard Guide). Contestado
  en el aviso; si vuelve a pasar, sacar volcado (`LimitCore=infinity` en un drop-in de
  `APPLaunch.service` y `core_pattern` a `/tmp`: con `core` va a `/usr/share/APPLaunch`, sin
  permiso) y `journalctl --user -u APPLaunch`. Los **iconos del lanzador tienen que ser PNG de 8
  bits**: ImageMagick saca 16 desde el SVG (se convierte con `-depth 8 PNG32:`).
- Iconos: dibujo propio de un Cardputer Zero (no foto ni logo de M5Stack),
  `Tools/generar_icono.py` (ImageMagick **no pinta `stroke`**: los contornos van con rellenos).

## Compilar y probar

```sh
python3 -m unittest -v tests/test_zeroremote.py   # servicio (incluye la API con un servidor real)
Tools/compilar.sh pruebas                          # app en el simulador + ctest
Tools/compilar.sh deb                              # dist/ZeroRemote_<versión>_rev1_arm64.deb
Tools/instalar.sh                                  # todo lo anterior + instalar en cpzero
```

- `.cache` es un enlace a `~/.local/share/cardputer-zero-sdk` (LVGL y el *sysroot*, uno por máquina para todas las apps Zero; ver `~/Proyectos/CLAUDE.md`). En un clon nuevo: `mkdir -p ~/.local/share/cardputer-zero-sdk && ln -s ~/.local/share/cardputer-zero-sdk .cache`; si está vacío, la primera compilación lo descarga ahí.
- Versión en `CMakeLists.txt`, `app-builder.json` y `zeroremote/__init__.py`, a la vez.
- Simulador sin pantalla: `Xvfb :98`, `SDL_RENDER_DRIVER=software`, `XDG_CONFIG_HOME` y
  `XDG_RUNTIME_DIR` a una carpeta con un `zeroremote/status` de prueba; teclas con
  `xdotool key --window`, captura con `import -window root -crop 320x170+287+118`.
- La web sin móvil: `google-chrome --headless=new --window-size=412,1300
  --virtual-time-budget=5000 --screenshot=<png> http://cpzero:8320/`.
- En el aparato: `systemctl status zeroremote`, `journalctl -u zeroremote`.

## Estado

- **0.5.3 (1-ene-2027): los signos del teclado salen bien.** Bruno: con el teclado español del móvil
  no cuadraban. La web mandaba los códigos de un PC de EE. UU. Ahora van por el carácter y la tabla
  del aparato, también con teclado físico (`e.key`, no `e.code`).
  Release v0.5.3 y **enviada a la tienda: [#2189](https://github.com/CardputerZero/packages/pull/2189)**.
  `czdev` sólo tiene sesión en `plex`. Si da 404 al crear la rama, el fork `baltamir1978/packages`
  está atrasado: `gh repo sync baltamir1978/packages --source CardputerZero/packages --branch main`.
- **0.5.2 (21-dic-2026): sólo obedece a su propia página, y suelta la pantalla si nadie mira.**
  De la revisión general del código.
  - **Peticiones de otra web, rechazadas** (`server.same_site`, 403): el servicio no tiene
    contraseña y el navegador de cualquier aparato de la tailnet obedece a la página que tenga
    abierta, así que una web cualquiera podía hacer `POST /api/power`, borrar archivos o abrir el
    WebSocket del teclado (con la app CLI y el sudo sin contraseña, todo el aparato). Ahora
    `Origin` tiene que ser el propio, `Sec-Fetch-Site` no puede ser `cross-site` y `Host` tiene que
    ser una IP, un nombre sin puntos o `*.ts.net` (DNS rebinding). Sin `Origin` (curl, guiones) pasa
    como antes. La página (`/` y lo estático) sí se abre desde un enlace de fuera.
  - **Latido**: la web manda `{"t":"alive"}` cada 5 s y cierra el WebSocket al ocultarse
    (`visibilitychange`); el servicio corta a quien lleva 30 s callado (`--silence`). Antes, con el
    móvil bloqueado y la página abierta, se seguía leyendo el framebuffer 20 veces por segundo.
    **Un guion que abra `/ws` tiene que mandar algo cada < 30 s** o se le corta.
  - Dos subidas a la vez del mismo nombre ya no escriben en el mismo `.part`.
  - `zeroremote/__init__.py` se había quedado en 0.5.0.
  - Probado en `plex` con el servidor de verdad y Chrome sin pantalla: otra web (POST y
    WebSocket) queda rechazada, y la propia sigue conectada 16 s con el corte a 6 s. Instalada en `cpzero` el 21-dic-2026 (el servicio arranca; con los dos interruptores
    apagados, como los tenía Bruno, no se ha probado desde el móvil). Release v0.5.2 y **en la tienda:
    [#1845](https://github.com/CardputerZero/packages/pull/1845)** (fusionado).
- **0.5.1 (9-dic-2026): el servicio en reposo, más ligero.** Al repasar el gasto en reposo con
  ZeroPower (Bruno): `main_async` reescribía cada 2 s el estado para la app
  (`$XDG_RUNTIME_DIR/zeroremote/status`, en RAM) aunque no cambiara; ahora sólo si cambia. En
  cpzero, de 4 a 2 *ticks* de CPU por minuto sin nadie mirando. Instalada con `Tools/instalar.sh`.
  Release v0.5.1 y **enviada a la tienda: [#1452](https://github.com/CardputerZero/packages/pull/1452)**.
- **0.5.0 (2-dic-2026): ideas de BlackLight** (rwr0n1n, MIT, github.com/rwr0N1N/BlackLight).
  - **Sonido** (`audio.py`, WebSocket `/audio`, sólo con la pantalla remota encendida): un
    `pw-record -P "{ stream.capture.sink=true }"` por oyente (o `parec` del monitor), s16 mono
    22 050 Hz en trozos de 40 ms con cabecera `[3, canales, frecuencia u32]`; `Splitter` quita la
    cabecera WAV de `pw-record` y no parte muestras. `{"t":"mute","on":bool}` → `wpctl set-mute
    @DEFAULT_AUDIO_SINK@`; al irse el último oyente se devuelve. **Probado en cpzero**: la captura
    sigue con el altavoz silenciado (pico 28260 con un tono de 440 Hz), 41 KB/s. Ojo: con la
    pantalla apagada, ZeroPower (*Sleep sound card*) aparca el audio del lanzador en su sumidero
    nulo y eso ya no se oye.
  - **Ampliación** `web/upscale.js` (sombreadores de BlackLight sin cambios: pixel, xBR, bicúbica +
    RCAS) en un segundo `<canvas id="view">`; el de 320×170 sigue siendo la fuente (ImageData) y
    se ve él si no hay WebGL2 (`#screenwrap.gl`). Se repinta al terminar cada imagen (tipo 2) y al
    cambiar de tamaño, como mucho una vez por fotograma. Elección en `localStorage`.
  - **Aparato** (`device.py`): `GET /api/device` (de /proc y /sys + `nmcli` para el nombre de la
    wifi), `GET /api/logs?unit=launcher|zeroremote|zeropower|system` (lista cerrada → journalctl;
    el usuario está en `adm`), `POST /api/power?action=reboot|poweroff` (pantalla remota
    encendida; contesta y al segundo `systemctl`, si no `sudo -n`). La web refresca cada 5 s.
  - `Tools/compilar.sh` monta en Docker el SDK al que apunta `.cache`.
- **0.4.3 publicada en la tienda: enviada el 24-nov-2026, [#781](https://github.com/CardputerZero/packages/pull/781) con merge el 26-nov-2026.**
  Lo pidió Bruno. CI en verde; como es la primera publicación, espera a que la revise un
  responsable. Vídeo en el aparato y capturas de la web en el móvil en la release
  [`video-0.4.3`](https://github.com/baltamir1978/ZeroRemote/releases/tag/video-0.4.3), enlazados
  en un comentario del PR. El vídeo sale de `PXL_20261124_073302820.mp4` (en la carpeta, fuera de
  git) re-codificado **sin ubicación ni audio** (el original llevaba las coordenadas). La descripción de la
  tienda y el README dicen de entrada que **sin Tailscale no funciona nada** (Bruno). Galería
  de la tienda: `remote.png` y `launcher.png` (sólo admite 320×170, así que las del móvil van en
  `docs/`). Las capturas se hicieron sin tocar el aparato: el aparato, leyendo el framebuffer con
  `head -c 108800 /dev/fb0` (RGB565le) y despertarlo y mover el lanzador mandando `wake` y
  `touch` al WebSocket; la web, con Chrome sin pantalla emulando el Pixel (DevTools,
  412×915 a 2,625) y en Descargas, que tiene ficheros de muestra (en Música salen los discos de
  Bruno). launcher#268 sigue abierto: con 19 apps instaladas, Remote tumbaría el lanzador.
- **0.4.2 (22-nov-2026) — iconos nuevos en los archivos.** Lo pidió Bruno («un poco
  viejunos»). Fuera los emojis (dependen de cada móvil): iconos de línea propios en SVG
  (`ICON` en la web, 24×24, `currentColor`), con color por tipo (`--i-folder`, `--i-image`…,
  en los dos temas) y papelera/descarga en gris que se marcan al pulsar.
- **0.4.1 (22-nov-2026) — abrir archivos en el navegador y botón ⬇.** Lo pidió Bruno. El
  nombre abre en otra pestaña lo que el navegador sabe enseñar (por extensión, `KINDS` en la
  web); lo demás se descarga. `api_download` atiende tramos (`Range`, 206/416: los
  reproductores lo necesitan para adelantar). Sólo se abren tipos que no ejecutan nada (imagen,
  audio, vídeo, texto plano, PDF, JSON, con `nosniff`); el SVG, con `CSP: sandbox`; el HTML se
  descarga siempre. **Al audio y al vídeo no se les puede poner sandbox** (0.4.1 lo hacía y no
  se reproducían): Chrome los enseña en una página con `<video crossorigin="anonymous">` que con
  sandbox es de origen opaco y no puede pedir el archivo. Arreglado en 0.4.3. Tipos añadidos a
  `mimetypes` (.md/.log/.csv como texto, .m4a, .opus, .flac, .webp, .avif). Probado: tramos en
  el aparato con MP4, MP3, JPG y MD; foto y reproductor de vídeo en Chrome.
- **0.4.0 (22-nov-2026) — modo claro/oscuro; preparada para publicar.** Botón ☀/☾ junto al
  título (sin elegir, el del sistema; la elección en `localStorage`, aplicada antes de pintar).
  Entre 0.3.3 y 0.3.6: vuelve «tirar para recargar», ↑ encima de ↓, fila «Carpeta superior» y
  espacio bajo listas de menos de 5 filas. **Para la tienda falta**: grabar un vídeo en el
  aparato (la primera publicación lo pide, sin metadatos de ubicación) y decidir cuándo, por
  [launcher#268](https://github.com/CardputerZero/launcher/issues/268) (con 19 apps
  instaladas, Remote tumbaría el lanzador). `app-builder.json` está al día; no se ha enviado.
- **0.3.2 (22-nov-2026) — contador de FPS.** Lo pidió Bruno. Cuenta imágenes completas
  pintadas (marca de fin de imagen), no franjas: medido, 140 franjas eran 77 imágenes. 20 fps
  en el desbloqueo (el tope, `--fps`), 5-11 pasando apps en el lanzador; 0 con la pantalla
  quieta.
- **0.3.1 (22-nov-2026) — la página ya no se mueve.** Bruno notó que se desplazaba unos
  milímetros arriba y abajo (y un toque podía caer donde no era). Dos causas: los textos de
  estado de la cabecera cambiaban de una a dos líneas según su largo, y sobre la pantalla
  `touch-action: manipulation` dejaba que un toque con el dedo algo movido desplazara la
  página. Ahora la cabecera tiene dos filas de alto fijo (medido en Chrome a 360 y 412 px: 54 px
  y la pantalla a la misma altura con cualquier texto) y la pantalla tiene `touch-action: none`.
  (En 0.3.3 se quitó `overscroll-behavior: none`: también anulaba el «tirar para recargar».) Regla: **nada por encima de la pantalla puede
  cambiar de alto con datos que se actualizan.**
- **0.3.0 (22-nov-2026) — interruptores en la web y ENTER en el centro.** Lo pidió Bruno.
  Probado en el aparato: desde la pantalla apagada, toques hasta Remote y abrirla sólo con
  toques; apagar y encender «File sharing» desde la web se ve en la app en ~1,5 s.
- **0.2.2 (22-nov-2026) — tocar a los lados pasa de app en el lanzador.** Lo pidió Bruno.
  Probado en el aparato: derecha, derecha, izquierda mueven el carrusel; el centro con el
  lanzador no hace nada; dentro de IP Panel los toques laterales no mandan nada.
- **0.2.1 (22-nov-2026) — tocar la pantalla desbloquea.** Lo pidió Bruno: que el primer toque
  mande TAB y ENTER y deje el lanzador. Probado en el aparato: dos veces de apagado y bloqueado
  al lanzador con un toque, y con el lanzador a la vista no manda nada. Instalada en cpzero.
- **0.2.0 (22-nov-2026) — archivos y app Remote; instalada en cpzero.** Compartir archivos
  (probado desde el portátil: 2,4 MB/s subida, 2,3 bajada, 20 MB idénticos) y la app con QR e
  interruptores (probada en el aparato: se abre desde el lanzador, apagar «File sharing» da 403
  en la web a los 2-3 s y encenderlo lo devuelve). Para hacer sitio en el lanzador Bruno quitó
  FactoryTest, GPS (el de origen), IR Chat y Keyboard Guide (desinstalados) y ocultó la
  calculadora (`app_Math: 0` en `~/.config/cardputerzero/config.json`; copia en
  `config.json.antes-20261122`). Desde el móvil (QR, subir) **Bruno lo da por bueno** (25-nov-2026: «está perfecto»). No enviada a la tienda.
- **0.1.0 (22-nov-2026)** — pantalla y teclado. En el Pixel de Bruno el nombre `cpzero` no
  resuelve: hay que usar la IP (por eso el QR).
- Idea para después: versión por cable con adb (app de Android que llega al mismo servicio con
  `adb forward`); el adb del Cardputer es sólo USB y no tiene ningún aparato emparejado.
