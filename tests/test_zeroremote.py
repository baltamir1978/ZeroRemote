# SPDX-License-Identifier: MIT
"""Pruebas de lo que no necesita el aparato: WebSocket, franjas de pantalla, teclas, estado."""

import asyncio
import json
import os
import string
import struct
import tempfile
import time
import unittest
import zlib
from types import SimpleNamespace

import threading
import urllib.error
import urllib.parse
import urllib.request

from zeroremote import audio, config, device, files, keys, screen, server, ws


class WebSocketTest(unittest.TestCase):
    def test_accept_key_rfc_example(self):
        # El ejemplo de la RFC 6455, sección 1.3.
        self.assertEqual(ws.accept_key("dGhlIHNhbXBsZSBub25jZQ=="), "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=")

    def test_encode_lengths(self):
        self.assertEqual(ws.encode_frame(b"hi", ws.OP_TEXT), b"\x81\x02hi")
        mid = ws.encode_frame(b"x" * 300, ws.OP_BINARY)
        self.assertEqual(mid[:4], b"\x82\x7e\x01\x2c")
        big = ws.encode_frame(b"x" * 70000, ws.OP_BINARY)
        self.assertEqual(big[1], 127)
        self.assertEqual(struct.unpack(">Q", big[2:10])[0], 70000)

    def _masked(self, payload, opcode=ws.OP_TEXT, mask=b"\x11\x22\x33\x44"):
        n = len(payload)
        head = bytes([0x80 | opcode])
        head += bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n)
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        return head + mask + body

    def _read(self, data):
        async def go():
            r = asyncio.StreamReader()
            r.feed_data(data)
            r.feed_eof()
            return await ws.read_frame(r)
        return asyncio.run(go())

    def test_read_masked_frames(self):
        self.assertEqual(self._read(self._masked(b'{"t":"tap","code":1}')), (ws.OP_TEXT, b'{"t":"tap","code":1}'))
        self.assertEqual(self._read(self._masked(b"a" * 1000)), (ws.OP_TEXT, b"a" * 1000))
        self.assertEqual(self._read(self._masked(b"", ws.OP_CLOSE)), (ws.OP_CLOSE, b""))

    def test_rejects_unmasked_and_fragmented(self):
        with self.assertRaises(ws.ProtocolError):
            self._read(b"\x81\x02hi")  # sin máscara
        with self.assertRaises(ws.ProtocolError):
            self._read(b"\x01\x82" + b"\0\0\0\0hi")  # sin FIN

    def test_unmask_matches_bytewise(self):
        data = bytes(range(256)) * 3 + b"xyz"
        mask = b"\xde\xad\xbe\xef"
        self.assertEqual(ws.unmask(data, mask), bytes(b ^ mask[i % 4] for i, b in enumerate(data)))


def frame_with(rows_changed=(), base=b"\x00"):
    data = bytearray(base * screen.FRAME_BYTES)
    for y in rows_changed:
        data[y * screen.STRIDE] = 0xFF
    return bytes(data)


class ScreenTest(unittest.TestCase):
    def test_first_frame_is_whole_screen(self):
        self.assertEqual(screen.changed_bands(None, frame_with()), [(0, screen.HEIGHT)])

    def test_no_change(self):
        f = frame_with()
        self.assertEqual(screen.changed_bands(f, f), [])

    def test_bands_merge_close_rows(self):
        old = frame_with()
        # 3 y 7 están a 4 filas: una franja; 100 va aparte; la última fila también cuenta.
        new = frame_with([3, 7, 100, screen.HEIGHT - 1])
        self.assertEqual(screen.changed_bands(old, new), [(3, 5), (100, 1), (screen.HEIGHT - 1, 1)])

    def test_encode_band_roundtrip(self):
        f = bytes((i * 7) & 0xFF for i in range(screen.FRAME_BYTES))
        msg = screen.encode_band(f, 10, 3)
        kind, y, rows = struct.unpack("<BHH", msg[:5])
        self.assertEqual((kind, y, rows), (screen.MSG_BAND, 10, 3))
        self.assertEqual(zlib.decompress(msg[5:]), f[10 * screen.STRIDE:13 * screen.STRIDE])


class LockscreenTest(unittest.TestCase):
    """Con las 20 filas de arriba de capturas reales del aparato (22-nov-2026)."""

    @staticmethod
    def frame(name):
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
        with open(os.path.join(here, f"top_{name}.bin"), "rb") as f:
            top = zlib.decompress(f.read())
        return top + bytes(screen.FRAME_BYTES - len(top))

    def test_real_screens(self):
        self.assertTrue(screen.is_lockscreen(self.frame("lock_tab")))    # «Press TAB to unlock»
        self.assertTrue(screen.is_lockscreen(self.frame("lock_enter")))  # «Press ENTER to unlock»
        self.assertFalse(screen.is_lockscreen(self.frame("home")))       # el lanzador («ZERO»)

    @staticmethod
    def home_frame():
        """Lanzador: las filas 0-19 y 76-99 de una captura real, el resto negro."""
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
        with open(os.path.join(here, "top_home.bin"), "rb") as f:
            top = zlib.decompress(f.read())
        with open(os.path.join(here, "mid_home.bin"), "rb") as f:
            mid = zlib.decompress(f.read())
        frame = bytearray(screen.FRAME_BYTES)
        frame[:len(top)] = top
        frame[76 * screen.STRIDE:76 * screen.STRIDE + len(mid)] = mid
        return bytes(frame)

    def test_launcher_home(self):
        self.assertTrue(screen.is_launcher_home(self.home_frame()))
        self.assertFalse(screen.is_lockscreen(self.home_frame()))
        # El bloqueo no tiene «ZERO» (tiene su aviso): no es la pantalla de inicio.
        self.assertFalse(screen.is_launcher_home(self.frame("lock_tab")))
        self.assertFalse(screen.is_launcher_home(bytes(screen.FRAME_BYTES)))
        # «ZERO» sin las flechas (otra pantalla con el mismo título): tampoco.
        no_arrows = bytearray(self.home_frame())
        no_arrows[76 * screen.STRIDE:100 * screen.STRIDE] = bytes(24 * screen.STRIDE)
        self.assertFalse(screen.is_launcher_home(bytes(no_arrows)))

    def test_black_and_yellow_photo(self):
        self.assertFalse(screen.is_lockscreen(bytes(screen.FRAME_BYTES)))  # negra
        yellow = struct.pack("<H", (28 << 11) | (50 << 5) | 4)
        self.assertFalse(screen.is_lockscreen(yellow * (screen.FRAME_BYTES // 2)))  # todo amarillo
        # Mitad amarilla, mitad azul: amarillo de sobra pero no es una barra negra.
        blue = struct.pack("<H", (4 << 11) | (10 << 5) | 28)
        row = (yellow + blue) * (screen.WIDTH // 2)
        self.assertFalse(screen.is_lockscreen(row * screen.HEIGHT))


class KeyboardTest(unittest.TestCase):
    def test_press_release_and_release_all(self):
        with tempfile.NamedTemporaryFile() as tmp:
            kb = keys.Keyboard(tmp.name)
            kb.set(30, True)
            kb.set(30, True)   # repetida: se manda (el núcleo la trata como repetición)
            kb.set(31, False)  # no estaba pulsada: nada
            kb.set(0, True)    # código no válido: nada
            kb.set(1, True)
            kb.close()         # suelta las dos que siguen pulsadas (A y Esc)
            data = open(tmp.name, "rb").read()
        events = [keys.EVENT.unpack_from(data, i)[2:] for i in range(0, len(data), keys.EVENT.size)]
        key_events = [e for e in events if e[0] == keys.EV_KEY]
        self.assertEqual(key_events[:3], [(1, 30, 1), (1, 30, 1), (1, 1, 1)])
        self.assertEqual(sorted(key_events[3:]), [(1, 1, 0), (1, 30, 0)])
        # Cada tecla va seguida de su SYN_REPORT.
        self.assertEqual(len(events), 2 * len(key_events))


class SymbolsTest(unittest.TestCase):
    def test_from_keymap_file(self):
        with tempfile.NamedTemporaryFile("w", suffix=".map") as tmp:
            tmp.write("# nada\nkeycode 51 = ampersand\n  keycode 90 = comma\nkeycode 30 = a\n")
            tmp.flush()
            self.assertEqual(keys.symbols(tmp.name), {"&": 51, ",": 90})

    def test_default_has_every_ascii_symbol(self):
        table = keys.symbols("/no/existe")
        self.assertEqual(set(table), set(string.punctuation))
        self.assertEqual(len(set(table.values())), len(table))  # ningún código repetido
        self.assertEqual(set(table), set(keys.KEYSYMS.values()))


class StatusTest(unittest.TestCase):
    def test_device_status_from_sysfs(self):
        with tempfile.TemporaryDirectory() as root:
            bat = os.path.join(root, "bq27220-0")
            os.makedirs(bat)
            for name, value in {"type": "Battery", "capacity": "57", "status": "Discharging",
                                "current_now": "-231000"}.items():
                with open(os.path.join(bat, name), "w") as f:
                    f.write(value + "\n")
            bl = os.path.join(root, "backlight")
            os.makedirs(bl)
            with open(os.path.join(bl, "brightness"), "w") as f:
                f.write("100\n")
            self.assertEqual(server.find_battery(root), bat)
            s = server.device_status(bat, bl)
        self.assertEqual(s, {"t": "status", "battery": 57, "charging": False, "draw_ma": 231, "brightness": 100})

    def test_status_without_battery(self):
        s = server.device_status("", "")
        self.assertIsNone(s["battery"])
        self.assertIsNone(s["brightness"])

    def test_only_tailnet_and_loopback_clients(self):
        srv = server.Server.__new__(server.Server)
        srv.args = SimpleNamespace(any_client=False)
        self.assertTrue(srv.allowed(("100.101.102.103", 5000)))
        self.assertTrue(srv.allowed(("127.0.0.1", 5000)))
        self.assertFalse(srv.allowed(("192.168.1.20", 5000)))
        self.assertFalse(srv.allowed(("8.8.8.8", 5000)))
        self.assertFalse(srv.allowed(None))


class SameSiteTest(unittest.TestCase):
    def test_same_site(self):
        ok = server.same_site
        self.assertTrue(ok({"host": "100.101.102.103:8320"}))  # curl, guiones
        self.assertTrue(ok({"host": "100.101.102.103:8320", "origin": "http://100.101.102.103:8320"}))
        self.assertTrue(ok({"host": "cpzero:8320", "origin": "http://cpzero:8320", "sec-fetch-site": "same-origin"}))
        self.assertTrue(ok({"host": "cpzero.tail1234.ts.net:8320"}))
        self.assertFalse(ok({"host": "100.101.102.103:8320", "origin": "http://evil.example"}))
        self.assertFalse(ok({"host": "100.101.102.103:8320", "origin": "http://100.101.102.103:9999"}))
        self.assertFalse(ok({"host": "100.101.102.103:8320", "origin": "null"}))
        self.assertFalse(ok({"host": "100.101.102.103:8320", "sec-fetch-site": "cross-site"}))
        self.assertFalse(ok({"host": "rebind.evil.example:8320", "origin": "http://rebind.evil.example:8320"}))


class StaticTest(unittest.TestCase):
    def test_every_static_file_exists(self):
        for name, _ in server.STATIC.values():
            self.assertTrue(os.path.isfile(os.path.join(server.WEB_DIR, name)), name)


class FilesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "Music")
        os.makedirs(os.path.join(self.root, "Album"))
        open(os.path.join(self.root, "a.mp3"), "w").close()
        open(os.path.join(self.root, ".oculto"), "w").close()
        open(os.path.join(self.root, "subiendo.mp3.part"), "w").close()

    def tearDown(self):
        self.tmp.cleanup()

    def test_resolve_stays_inside(self):
        self.assertEqual(files.resolve(self.root, "Album"), os.path.join(os.path.realpath(self.root), "Album"))
        self.assertEqual(files.resolve(self.root, "/Album"), os.path.join(os.path.realpath(self.root), "Album"))
        for bad in ("..", "../..", "Album/../../x", "../Music2"):
            with self.assertRaises(files.FileError):
                files.resolve(self.root, bad)

    def test_symlink_out_is_refused(self):
        os.symlink("/etc", os.path.join(self.root, "fuera"))
        with self.assertRaises(files.FileError):
            files.resolve(self.root, "fuera/passwd")

    def test_names(self):
        self.assertEqual(files.check_name(" canción.mp3 "), "canción.mp3")
        for bad in ("", ".", "..", "a/b", "x\0y", "n" * 300):
            with self.assertRaises(files.FileError):
                files.check_name(bad)

    def test_list_hides_dotfiles_and_parts_dirs_first(self):
        names = [(e["name"], e["dir"]) for e in files.list_dir(self.root)]
        self.assertEqual(names, [("Album", True), ("a.mp3", False)])

    def test_unique_path_never_overwrites(self):
        self.assertEqual(os.path.basename(files.unique_path(self.root, "b.mp3")), "b.mp3")
        self.assertEqual(os.path.basename(files.unique_path(self.root, "a.mp3")), "a (1).mp3")
        open(os.path.join(self.root, "a (1).mp3"), "w").close()
        self.assertEqual(os.path.basename(files.unique_path(self.root, "a.mp3")), "a (2).mp3")

    def test_delete_refuses_root(self):
        with self.assertRaises(files.FileError):
            files.delete(self.root, self.root)
        files.delete(os.path.join(self.root, "Album"), self.root)
        self.assertFalse(os.path.exists(os.path.join(self.root, "Album")))

    def test_space(self):
        with self.assertRaises(files.FileError):
            files.check_space(self.root, 10 ** 15)
        files.check_space(self.root, 10)


class RangeTest(unittest.TestCase):
    def test_parse_range(self):
        self.assertIsNone(files.parse_range("", 1000))
        self.assertIsNone(files.parse_range("bytes=0-1,5-9", 1000))  # varios tramos: entero
        self.assertEqual(files.parse_range("bytes=0-", 1000), (0, 999))
        self.assertEqual(files.parse_range("bytes=10-19", 1000), (10, 19))
        self.assertEqual(files.parse_range("bytes=990-5000", 1000), (990, 999))
        self.assertEqual(files.parse_range("bytes=-100", 1000), (900, 999))
        for bad in ("bytes=1000-", "bytes=20-10"):
            with self.assertRaises(files.FileError):
                files.parse_range(bad, 1000)


class ConfigTest(unittest.TestCase):
    def test_defaults_and_parse(self):
        self.assertEqual(config.parse(""), config.Settings(screen=True, files=False))
        s = config.parse("# x\nscreen = off\nfiles=on\nfiles=maybe\nbasura\n")
        self.assertEqual(s, config.Settings(screen=False, files=True))
        self.assertTrue(s.any)
        self.assertFalse(config.Settings(screen=False, files=False).any)

    def test_status_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "zeroremote", "status")
            config.write_status(path, {"listening": 1, "url": "http://x:8320/"})
            self.assertEqual(open(path).read(), "listening=1\nurl=http://x:8320/\n")


class AudioTest(unittest.TestCase):
    def test_chunk_is_whole_samples(self):
        self.assertEqual(audio.chunk_bytes(22050, 1, 40), 1764)
        self.assertEqual(audio.chunk_bytes(48000, 2, 40) % 4, 0)
        self.assertEqual(audio.HEADER[:2], bytes([3, 1]))
        self.assertEqual(int.from_bytes(audio.HEADER[2:6], "little"), 22050)

    def test_wav_header_is_skipped(self):
        wav = b"RIFF" + b"\0" * 4 + b"WAVEfmt " + b"\0" * 20 + b"data" + b"\xff\xff\xff\x7f" + b"\x01\x02\x03\x04"
        self.assertEqual(audio.strip_wav_header(wav), (b"\x01\x02\x03\x04", True))
        self.assertEqual(audio.strip_wav_header(b"RIFF\0\0\0\0WAVE"), (b"", False))  # aún no ha llegado
        self.assertEqual(audio.strip_wav_header(b"\x05\x06"), (b"\x05\x06", True))  # parec: sin cabecera

    def test_splitter_keeps_samples_whole(self):
        sp = audio.Splitter(channels=1)
        self.assertEqual(sp.feed(b"RIFF\0\0\0\0WAVE"), b"")
        self.assertEqual(sp.feed(b"fmt " + b"\0" * 20 + b"data\0\0\0\0" + b"\x01\x02\x03"), b"\x01\x02")
        self.assertEqual(sp.feed(b"\x04"), b"\x03\x04")
        raw = audio.Splitter(channels=2)
        self.assertEqual(raw.feed(b"\x01\x02\x03\x04\x05"), b"\x01\x02\x03\x04")


class DeviceTest(unittest.TestCase):
    def test_parsers(self):
        mem = device.meminfo("MemTotal:  423968 kB\nMemAvailable: 200704 kB\nSwapTotal: 204800 kB\nSwapFree: 153600 kB\n")
        self.assertEqual(mem, {"MemTotal": 414, "MemAvailable": 196, "SwapTotal": 200, "SwapFree": 150})
        wireless = ("Inter-| sta-|   Quality        |\n face | tus | link level noise |\n"
                    " wlan0: 0000   56.  -54.  -256        0      0      0      0      0        0\n")
        self.assertEqual(device.wifi_signal(wireless), 80)
        self.assertIsNone(device.wifi_signal(""))
        self.assertEqual(device.hours_left(1000, 400), 2.5)
        self.assertIsNone(device.hours_left(1000, -100))  # cargando
        self.assertIsNone(device.hours_left(None, 400))

    def test_info_from_a_fake_tree(self):
        with tempfile.TemporaryDirectory() as root:
            def put(rel, text):
                path = os.path.join(root, rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w") as f:
                    f.write(text)
            bat = "sys/class/power_supply/bq27220-0"
            put(f"{bat}/capacity", "81\n")
            put(f"{bat}/status", "Discharging\n")
            put(f"{bat}/current_now", "-400000\n")
            put(f"{bat}/charge_now", "1000000\n")
            put(f"{bat}/voltage_now", "3920000\n")
            put("proc/loadavg", "1.00 0.5 0.2 1/100 99\n")
            put("proc/meminfo", "MemTotal: 423968 kB\nMemAvailable: 200704 kB\n")
            put("proc/uptime", "3725.4 100.0\n")
            put("sys/class/thermal/thermal_zone0/temp", "45678\n")
            put("sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq", "1000000\n")
            d = device.info(bat, root=root, disk=root)
        self.assertEqual(d["battery"], {"percent": 81, "status": "Discharging", "draw_ma": 400, "voltage": 3.92, "hours_left": 2.5})
        self.assertEqual((d["cpu"]["load"], d["cpu"]["temp_c"], d["cpu"]["mhz"]), (1.0, 45.7, 1000))
        self.assertEqual(d["memory"]["available_mb"], 196)
        self.assertEqual(d["uptime_s"], 3725)
        self.assertGreater(d["disk"]["total"], 0)

    def test_only_known_logs_and_actions(self):
        self.assertEqual(device.log_command("zeroremote", 80)[:3], ["journalctl", "-u", "zeroremote"])
        self.assertIn("500", device.log_command("system", 10**6))  # con tope
        self.assertIsNone(device.log_command("; rm -rf /", 10))
        self.assertEqual(device.power_commands("reboot")[0], ["systemctl", "reboot"])
        self.assertIsNone(device.power_commands("halt"))


class FileApiTest(unittest.TestCase):
    """El servidor de verdad, en 127.0.0.1, con un HOME de mentira."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name
        args = SimpleNamespace(fb="/nonexistent", fps=1, keyboard="/nonexistent", any_client=False, silence=1)
        self.srv = server.Server(args)
        self.srv.home = self.home
        self.srv.settings = config.Settings(screen=True, files=True)
        self.loop = asyncio.new_event_loop()
        ready = threading.Event()

        def run():
            asyncio.set_event_loop(self.loop)
            self.listener = self.loop.run_until_complete(asyncio.start_server(self.srv.handle, "127.0.0.1", 0))
            self.port = self.listener.sockets[0].getsockname()[1]
            ready.set()
            self.loop.run_forever()

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        ready.wait(5)

    def tearDown(self):
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(5)
        self.tmp.cleanup()

    def call(self, method, endpoint, body=None, headers=None, **params):
        url = f"http://127.0.0.1:{self.port}{endpoint}?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)

    def test_other_sites_are_refused(self):
        """Una página de otra web no puede mandar nada: ni POST ni WebSocket."""
        mine = f"http://127.0.0.1:{self.port}"
        self.assertEqual(self.call("POST", "/api/settings", headers={"Origin": mine}, files="on")[0], 200)
        for headers in ({"Origin": "http://evil.example"}, {"Origin": "null"},
                        {"Sec-Fetch-Site": "cross-site"}, {"Host": "evil.example"}):
            self.assertEqual(self.call("POST", "/api/settings", headers=headers, files="off")[0], 403, headers)
            self.assertEqual(self.call("GET", "/api/files", headers=headers, root="music")[0], 403, headers)
        self.assertTrue(self.srv.settings.files)
        # La página sí se puede abrir desde un enlace de fuera.
        self.assertEqual(self.call("GET", "/", headers={"Sec-Fetch-Site": "cross-site"})[0], 200)
        upgrade = {"Connection": "Upgrade", "Upgrade": "websocket", "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ=="}
        self.assertEqual(self.call("GET", "/ws", headers={**upgrade, "Origin": "http://evil.example"})[0], 403)

    def test_silent_viewer_is_dropped(self):
        """Quien mira y deja de dar señales (móvil bloqueado) se corta; con latido, no."""
        import socket as so
        import struct as st

        def frame(text):
            data = text.encode()
            return bytes([0x81, 0x80 | len(data)]) + b"\0\0\0\0" + data

        def open_ws():
            c = so.create_connection(("127.0.0.1", self.port), timeout=5)
            c.sendall(b"GET /ws HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                      b"Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n\r\n")
            self.assertIn(b"101", c.recv(4096))
            return c

        quiet, alive = open_ws(), open_ws()
        for _ in range(5):
            time.sleep(0.5)
            alive.sendall(frame('{"t":"alive"}'))
        self.assertEqual(len(self.srv.screen_clients), 1)
        alive.close()
        quiet.close()
        time.sleep(0.3)  # que el servidor recoja las dos conexiones antes de parar

    def test_two_uploads_of_the_same_name(self):
        """Dos subidas a la vez del mismo nombre: dos archivos enteros, ninguno mezclado."""
        import concurrent.futures
        bodies = [b"a" * 300000, b"b" * 300000]
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            codes = list(pool.map(lambda b: self.call("POST", "/api/upload", b, root="music", name="x.bin")[0], bodies))
        self.assertEqual(codes, [200, 200])
        got = sorted(open(os.path.join(self.home, "Music", n), "rb").read() for n in os.listdir(os.path.join(self.home, "Music")))
        self.assertEqual(got, bodies)

    def test_upload_list_download_mkdir_delete(self):
        data = os.urandom(200_000)
        code, body, _ = self.call("POST", "/api/upload", data, root="music", path="", name="canción.mp3")
        self.assertEqual((code, json.loads(body)["name"]), (200, "canción.mp3"))
        code, body, _ = self.call("POST", "/api/upload", b"x", root="music", path="", name="canción.mp3")
        self.assertEqual(json.loads(body)["name"], "canción (1).mp3")  # no pisa

        code, body, _ = self.call("GET", "/api/files", root="music", path="")
        listing = json.loads(body)
        self.assertEqual([e["name"] for e in listing["entries"]], ["canción (1).mp3", "canción.mp3"])
        self.assertGreater(listing["free"], 0)

        code, body, headers = self.call("GET", "/api/download", root="music", path="canción.mp3")
        self.assertEqual((code, body), (200, data))
        self.assertIn("attachment", headers["Content-Disposition"])

        self.assertEqual(self.call("POST", "/api/mkdir", root="music", path="", name="Disco")[0], 200)
        self.assertEqual(self.call("POST", "/api/upload", b"y", root="music", path="Disco", name="t.mp3")[0], 200)
        self.assertTrue(os.path.isfile(os.path.join(self.home, "Music", "Disco", "t.mp3")))
        self.assertEqual(self.call("POST", "/api/delete", root="music", path="Disco")[0], 200)
        self.assertFalse(os.path.exists(os.path.join(self.home, "Music", "Disco")))

    def test_settings_from_the_web(self):
        conf = os.path.join(self.home, "conf", "remote.conf")
        os.environ["XDG_CONFIG_HOME"] = os.path.join(self.home, "conf-root")
        try:
            path = config.config_path()
            code, body, _ = self.call("POST", "/api/settings", files="off")
            self.assertEqual((code, json.loads(body)), (200, {"screen": True, "files": False}))
            self.assertEqual(config.load(path), config.Settings(screen=True, files=False))
            self.assertEqual(open(path).read(), config.settings_text(config.Settings(True, False)))
            # Con archivos apagados, los ajustes se pueden seguir cambiando (es como se encienden).
            self.assertEqual(self.call("POST", "/api/settings", files="on")[0], 200)
            self.assertTrue(self.srv.settings.files)
            self.assertEqual(self.call("POST", "/api/settings", files="maybe")[0], 400)
        finally:
            del os.environ["XDG_CONFIG_HOME"]

    def test_open_inline_and_ranges(self):
        data = bytes(range(256)) * 40
        self.call("POST", "/api/upload", data, root="videos", path="", name="clip.mp4")
        code, body, h = self.call("GET", "/api/download", root="videos", path="clip.mp4", inline="1")
        self.assertEqual((code, body), (200, data))
        self.assertTrue(h["Content-Disposition"].startswith("inline"))
        # Sin sandbox: el reproductor de Chrome no podría pedir el vídeo (pasaba en 0.4.1).
        self.assertNotIn("Content-Security-Policy", h)
        # Lo que puede llevar código: el HTML se descarga siempre; el SVG se abre sin scripts.
        self.call("POST", "/api/upload", b"<script>1</script>", root="videos", path="", name="x.html")
        hh = self.call("GET", "/api/download", root="videos", path="x.html", inline="1")[2]
        self.assertTrue(hh["Content-Disposition"].startswith("attachment"))
        self.call("POST", "/api/upload", b"<svg/>", root="videos", path="", name="x.svg")
        hs = self.call("GET", "/api/download", root="videos", path="x.svg", inline="1")[2]
        self.assertTrue(hs["Content-Disposition"].startswith("inline"))
        self.assertIn("sandbox", hs["Content-Security-Policy"])
        self.assertEqual((h["Content-Type"], h["Accept-Ranges"]), ("video/mp4", "bytes"))
        # Un tramo, como pide el reproductor de vídeo para adelantar.
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/download?root=videos&path=clip.mp4",
                                     headers={"Range": "bytes=100-199"})
        with urllib.request.urlopen(req, timeout=5) as r:
            self.assertEqual((r.status, r.read(), r.headers["Content-Range"]), (206, data[100:200], f"bytes 100-199/{len(data)}"))
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/download?root=videos&path=clip.mp4",
                                     headers={"Range": "bytes=999999-"})
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(e.exception.code, 416)

    def test_device_api(self):
        code, body, _ = self.call("GET", "/api/device")
        self.assertEqual(code, 200)
        d = json.loads(body)
        self.assertIn("memory", d)
        self.assertEqual(d["version"], server.__version__)
        self.assertEqual(self.call("GET", "/api/logs", unit="nope")[0], 400)
        self.assertEqual(self.call("POST", "/api/power", action="halt")[0], 400)
        self.srv.settings = config.Settings(screen=False, files=True)
        self.assertEqual(self.call("POST", "/api/power", action="reboot")[0], 403)

    def test_refusals(self):
        open(os.path.join(self.home, "secreto"), "w").close()
        self.assertEqual(self.call("GET", "/api/download", root="music", path="../secreto")[0], 403)
        self.assertEqual(self.call("GET", "/api/files", root="etc", path="")[0], 404)
        self.assertEqual(self.call("POST", "/api/upload", b"x", root="music", path="", name="../x")[0], 400)
        self.assertEqual(self.call("POST", "/api/delete", root="music", path="")[0], 403)
        self.srv.settings = config.Settings(screen=True, files=False)
        code, body, _ = self.call("GET", "/api/files", root="music", path="")
        self.assertEqual(code, 403)
        info = json.loads(self.call("GET", "/api/info")[1])
        self.assertEqual((info["screen"], info["files"]), (True, False))
        self.assertIn(",", info["symbols"])


if __name__ == "__main__":
    unittest.main()
