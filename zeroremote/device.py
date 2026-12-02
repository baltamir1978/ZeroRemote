# SPDX-License-Identifier: MIT
"""El panel «Aparato» de la web: batería, CPU, memoria, disco, wifi, registro, reiniciar y
apagar. Todo se lee de /proc y /sys (bajo una raíz que las pruebas cambian) o con órdenes
cortas; nada necesita root salvo reiniciar y apagar.

La idea del panel viene de BlackLight, de rwr0n1n (MIT, github.com/rwr0N1N/BlackLight); el
código es propio.
"""

import os
import shutil
import subprocess


def _read(root: str, rel: str) -> str:
    try:
        with open(os.path.join(root, rel.lstrip("/"))) as f:
            return f.read().strip()
    except OSError:
        return ""


def _int(text: str):
    try:
        return int(text)
    except ValueError:
        return None


def meminfo(text: str) -> dict:
    """MemTotal, MemAvailable, SwapTotal y SwapFree de /proc/meminfo, en MB."""
    out = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        if key in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree"):
            value = _int(rest.split()[0]) if rest.split() else None
            if value is not None:
                out[key] = value // 1024
    return out


def wifi_signal(text: str, iface: str = "wlan0"):
    """La calidad del enlace (0-70 en el brcmfmac) de /proc/net/wireless, en %; None si no hay."""
    for line in text.splitlines():
        if line.strip().startswith(iface + ":"):
            parts = line.split()
            try:
                return min(100, round(float(parts[2].rstrip(".")) * 100 / 70))
            except (IndexError, ValueError):
                return None
    return None


def hours_left(charge_mah, draw_ma):
    """Horas que quedan a este consumo (como la pantalla Battery de ZeroPower)."""
    if charge_mah is None or not draw_ma or draw_ma <= 0:
        return None
    return round(charge_mah / draw_ma, 1)


def _run(cmd, timeout=3) -> str:
    if not shutil.which(cmd[0]):
        return ""
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def wifi_name() -> str:
    """El nombre de la wifi conectada, de NetworkManager (sin root)."""
    for line in _run(["nmcli", "-t", "-f", "ACTIVE,SSID", "device", "wifi"]).splitlines():
        if line.startswith("yes:"):
            return line[4:].replace("\\:", ":")
    return ""


def info(battery: str, root: str = "/", disk: str = "/") -> dict:
    """Todo lo del panel. `battery` es la carpeta del medidor (o "")."""
    def bat(name):
        return _read(root, os.path.join(battery, name)) if battery else ""

    current = _int(bat("current_now"))
    draw = round(-current / 1000) if current is not None else None
    charge = _int(bat("charge_now"))
    charge_mah = charge // 1000 if charge is not None else None
    voltage = _int(bat("voltage_now"))
    load = _read(root, "proc/loadavg").split()
    temp = _int(_read(root, "sys/class/thermal/thermal_zone0/temp"))
    freq = _int(_read(root, "sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq"))
    uptime = _read(root, "proc/uptime").split()
    mem = meminfo(_read(root, "proc/meminfo"))
    try:
        st = os.statvfs(disk)
        disk_total, disk_free = st.f_blocks * st.f_frsize, st.f_bavail * st.f_frsize
    except OSError:
        disk_total = disk_free = None
    status = bat("status")
    return {
        "battery": {
            "percent": _int(bat("capacity")),
            "status": status,
            "draw_ma": draw,
            "voltage": round(voltage / 1e6, 2) if voltage else None,
            "hours_left": hours_left(charge_mah, draw) if status != "Charging" else None,
        },
        "cpu": {
            "load": float(load[0]) if load else None,
            "cores": os.cpu_count(),
            "temp_c": round(temp / 1000, 1) if temp is not None else None,
            "mhz": freq // 1000 if freq is not None else None,
        },
        "memory": {
            "total_mb": mem.get("MemTotal"),
            "available_mb": mem.get("MemAvailable"),
            "swap_used_mb": (mem["SwapTotal"] - mem["SwapFree"]) if "SwapTotal" in mem and "SwapFree" in mem else None,
        },
        "disk": {"total": disk_total, "free": disk_free},
        "wifi": {"signal": wifi_signal(_read(root, "proc/net/wireless"))},
        "uptime_s": int(float(uptime[0])) if uptime else None,
    }


# Registros que se pueden ver: nombre en la web → orden de journalctl. Una lista cerrada:
# nada de lo que llega de la web acaba en la línea de órdenes.
LOGS = {
    "launcher": ["journalctl", "--user", "-u", "APPLaunch"],
    "zeroremote": ["journalctl", "-u", "zeroremote"],
    "zeropower": ["journalctl", "-u", "zeropowerd"],
    "system": ["journalctl"],
}


def log_command(name: str, lines: int):
    base = LOGS.get(name)
    if base is None:
        return None
    lines = max(10, min(int(lines), 500))
    return base + ["-n", str(lines), "--no-pager", "-o", "short", "-q"]


def power_commands(action: str):
    """Reiniciar o apagar: primero `systemctl` (polkit lo deja al usuario del aparato con
    sesión, o con la regla de ZeroPower sin escritorio) y, si no, `sudo -n`, con el sudo sin
    contraseña que trae el usuario de fábrica."""
    if action not in ("reboot", "poweroff"):
        return None
    return [["systemctl", action], ["sudo", "-n", "systemctl", action]]
