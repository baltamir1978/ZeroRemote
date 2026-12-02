# SPDX-License-Identifier: MIT
"""El sonido del Cardputer en el navegador.

Se graba lo que sale por el altavoz (el «monitor» del sumidero por defecto de PipeWire) con
`pw-record` y se manda por un WebSocket propio (`/audio`) como PCM de 16 bits, mono, a
22 050 Hz: unos 44 KB/s, que caben en los datos del móvil. Va aparte de la pantalla para que
una imagen grande no retrase el sonido.

La forma de capturarlo (`stream.capture.sink=true`, y `parec` del monitor si no hay
`pw-record`) y la de silenciar el altavoz mientras se escucha vienen de BlackLight, de rwr0n1n
(MIT, github.com/rwr0N1N/BlackLight). Probado en el aparato: con el altavoz silenciado
(`wpctl set-mute`) la captura sigue teniendo el sonido.
"""

import asyncio
import shutil

RATE = 22050
CHANNELS = 1
CHUNK_MS = 40
# Cabecera de cada mensaje binario: tipo 3 (sonido), canales, frecuencia. Así la web no
# tiene que suponer el formato.
HEADER = bytes([3, CHANNELS]) + RATE.to_bytes(4, "little")


def chunk_bytes(rate: int = RATE, channels: int = CHANNELS, ms: int = CHUNK_MS) -> int:
    """Bytes de un trozo de `ms` milisegundos (siempre un número entero de muestras)."""
    return rate * ms // 1000 * 2 * channels


def capture_commands(rate: int = RATE, channels: int = CHANNELS) -> list:
    """Las órdenes que se prueban, por orden: las que no estén instaladas se saltan."""
    return [
        ["pw-record", "-P", "{ stream.capture.sink=true }", "--format", "s16", "--rate", str(rate),
         "--channels", str(channels), "--latency", f"{CHUNK_MS}ms", "-"],
        ["parec", "--device=@DEFAULT_MONITOR@", "--format=s16le", f"--rate={rate}",
         f"--channels={channels}", f"--latency-msec={CHUNK_MS}", "--raw"],
    ]


def strip_wav_header(buf: bytes):
    """`pw-record` a una tubería escribe un WAV: se salta la cabecera hasta el trozo «data».

    Devuelve (lo que queda de sonido, ¿hecho?). Si aún no ha llegado la cabecera entera,
    (b"", False): hay que juntar más."""
    if buf[:4] != b"RIFF":
        return buf, True
    i = buf.find(b"data", 12)
    if i < 0 or len(buf) < i + 8:
        return b"", False
    return buf[i + 8:], True


class Splitter:
    """Junta lo que llega y lo devuelve en trozos de muestras enteras (2 bytes por muestra y
    canal): un byte suelto entre dos mensajes desordenaría todo el sonido."""

    def __init__(self, channels: int = CHANNELS):
        self.frame = 2 * channels
        self.buf = b""
        self.header_done = False

    def feed(self, data: bytes) -> bytes:
        self.buf += data
        if not self.header_done:
            rest, self.header_done = strip_wav_header(self.buf)
            if not self.header_done:
                return b""
            self.buf = rest
        usable = len(self.buf) - len(self.buf) % self.frame
        out, self.buf = self.buf[:usable], self.buf[usable:]
        return out


async def start_capture(env: dict):
    """Arranca la primera orden de captura que dé sonido en 3 s; None si ninguna."""
    for cmd in capture_commands():
        if not shutil.which(cmd[0]):
            continue
        proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.DEVNULL, env=env)
        try:
            first = await asyncio.wait_for(proc.stdout.read(chunk_bytes()), 3)
        except asyncio.TimeoutError:
            first = b""
        if first:
            return proc, first
        proc.kill()
        await proc.wait()
    return None


async def set_speaker_mute(on: bool, env: dict) -> bool:
    """Silencia (o no) el altavoz del Cardputer. True si ha ido bien."""
    if not shutil.which("wpctl"):
        return False
    proc = await asyncio.create_subprocess_exec("wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1" if on else "0",
                                                stdout=asyncio.subprocess.DEVNULL,
                                                stderr=asyncio.subprocess.DEVNULL, env=env)
    try:
        return await asyncio.wait_for(proc.wait(), 5) == 0
    except asyncio.TimeoutError:
        proc.kill()
        return False
