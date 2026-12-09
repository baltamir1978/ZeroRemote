#!/bin/sh
# Compila el .deb (app Remote + servicio) y lo instala en el Cardputer por SSH.
#   Tools/instalar.sh            → en cpzero
#   Tools/instalar.sh <host>     → en otro
# Ojo: el lanzador (hasta la 0.6.111 por lo menos) se cae al arrancar si algún icono es un PNG
# de 16 bits por canal (CardputerZero/launcher#268, arreglado en el PR #280). No hay límite de
# apps: el instalador comprueba la profundidad de color de los iconos, el nuestro y los demás.
set -eu
HOST=${1:-cpzero}
cd "$(dirname "$0")/.."

python3 -m unittest -q tests/test_zeroremote.py
Tools/compilar.sh pruebas
Tools/compilar.sh deb
DEB=$(ls -t dist/ZeroRemote_*_arm64.deb | head -1)

# Profundidad de color de un PNG: byte 24 de la cabecera IHDR.
PNG_PROFUNDIDAD='import sys
for f in sys.argv[1:]:
    with open(f, "rb") as h:
        cab = h.read(25)
    if cab[:8] == b"\x89PNG\r\n\x1a\n" and cab[24] > 8:
        print(f, "-", cab[24], "bits por canal")'

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
dpkg-deb -x "$DEB" "$TMP"
MALOS=$(find "$TMP" -name '*.png' -path '*APPLaunch*' -exec python3 -c "$PNG_PROFUNDIDAD" {} +)
if [ -n "$MALOS" ]; then
  echo "Iconos de 16 bits en el .deb (tumban el lanzador, launcher#268); pásalos a 8 bits:" >&2
  echo "$MALOS" | sed "s|$TMP||" >&2
  exit 1
fi

scp -q "$DEB" "$HOST:/tmp/"
ssh "$HOST" "
  set -eu
  otros=\$(find /usr/share/APPLaunch -name '*.png' -exec python3 -c '$PNG_PROFUNDIDAD' {} + 2>/dev/null || true)
  if [ -n \"\$otros\" ]; then
    echo 'Aviso: otras apps tienen iconos de 16 bits y pueden tumbar el lanzador (launcher#268):' >&2
    echo \"\$otros\" >&2
  fi
  sudo apt-get install -y -q /tmp/$(basename "$DEB") >/dev/null
  sleep 3
  systemctl is-active zeroremote.service
  journalctl -u zeroremote -n 3 --no-pager -o cat
"
echo "Abre la app Remote en el Cardputer y escanea el QR, o ve a http://$HOST:8320/."
