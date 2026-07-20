#!/usr/bin/env python3

import json
import shutil
import subprocess
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

BASE = Path("/home/howard/ledpi")
STATUS = BASE / "status"
CONVERTED = BASE / "converted"

CURRENT_FILE = STATUS / "current.json"
COMMAND_FILE = STATUS / "control.json"
SETTINGS_FILE = STATUS / "settings.json"
SCHEDULE_FILE = STATUS / "schedule.json"

HOST = "0.0.0.0"
PORT = 8080


def read_json(path, default):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return default


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2))
    temporary.replace(path)


def current_ip():
    try:
        output = subprocess.check_output(
            ["/usr/bin/hostname", "-I"],
            text=True,
        )
        addresses = [
            value for value in output.split()
            if value.count(".") == 3
        ]
        return addresses[0] if addresses else "unknown"
    except Exception:
        return "unknown"


def cpu_temperature():
    try:
        raw = Path(
            "/sys/class/thermal/thermal_zone0/temp"
        ).read_text().strip()
        return round(int(raw) / 1000, 1)
    except Exception:
        return None


def service_active(name):
    result = subprocess.run(
        ["/usr/bin/systemctl", "is-active", "--quiet", name],
        check=False,
    )
    return result.returncode == 0


class LEDPIHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        if self.path == "/" or self.path.startswith("/queue-player.html"):
            self.send_header(
                "Cache-Control",
                "no-store, no-cache, must-revalidate, max-age=0",
            )
            self.send_header("Pragma", "no-cache")
            self.send_header("Expires", "0")

        super().end_headers()

    def __init__(self, *args, **kwargs):
        super().__init__(
            *args,
            directory=str(BASE),
            **kwargs,
        )

    def send_json(self, data, status=200):
        encoded = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)

    def read_request_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        if not raw:
            return {}
        return json.loads(raw.decode("utf-8"))

    def do_GET(self):
        parsed = urlparse(self.path)

        if parsed.path == "/":
            self.send_response(302)
            self.send_header("Location", "/queue-player.html")
            self.end_headers()
            return

        if parsed.path == "/api/schedule":
            schedule = read_json(
                SCHEDULE_FILE,
                {"sleep": "00:00", "wake": "07:00"},
            )

            try:
                timers = subprocess.check_output(
                    [
                        "/usr/bin/systemctl",
                        "list-timers",
                        "--all",
                        "--no-legend",
                        "ledpi-sleep.timer",
                        "ledpi-wake.timer",
                    ],
                    text=True,
                )
            except Exception:
                timers = ""

            next_sleep = "Unavailable"
            next_wake = "Unavailable"

            for line in timers.splitlines():
                if "ledpi-sleep.timer" in line:
                    next_sleep = " ".join(line.split()[:4])
                elif "ledpi-wake.timer" in line:
                    next_wake = " ".join(line.split()[:4])

            schedule.update({
                "next_sleep": next_sleep,
                "next_wake": next_wake,
            })

            self.send_json(schedule)
            return

        if parsed.path == "/api/status":
            status = read_json(
                CURRENT_FILE,
                {
                    "mode": "unknown",
                    "queue": [],
                    "queue_length": 0,
                },
            )

            settings = read_json(
                SETTINGS_FILE,
                {"brightness": 50},
            )

            disk = shutil.disk_usage(BASE)

            status.update({
                "brightness": settings.get("brightness", 50),
                "ip_address": current_ip(),
                "temperature": cpu_temperature(),
                "disk_used_gb": round(
                    (disk.total - disk.free) / 1073741824,
                    1,
                ),
                "disk_total_gb": round(
                    disk.total / 1073741824,
                    1,
                ),
                "queue_service": service_active(
                    "ledpi-queue.service"
                ),
                "display_service": service_active(
                    "ledpi-display.service"
                ),
            })

            self.send_json(status)
            return

        super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)

        try:
            data = self.read_request_json()
        except json.JSONDecodeError:
            self.send_json(
                {"ok": False, "error": "Invalid JSON"},
                400,
            )
            return

        if parsed.path == "/api/command":
            command = data.get("command")

            if command not in {"next", "clock", "restart"}:
                self.send_json(
                    {"ok": False, "error": "Unknown command"},
                    400,
                )
                return

            write_json(
                COMMAND_FILE,
                {
                    "command": command,
                    "created": time.time(),
                },
            )

            self.send_json({"ok": True, "command": command})
            return

        if parsed.path == "/api/brightness":
            try:
                value = int(data.get("value", 50))
            except (TypeError, ValueError):
                value = 50

            value = max(1, min(100, value))

            write_json(
                SETTINGS_FILE,
                {"brightness": value},
            )

            self.send_json(
                {"ok": True, "brightness": value}
            )
            return

        if parsed.path == "/api/schedule":
            sleep_time = str(data.get("sleep", ""))
            wake_time = str(data.get("wake", ""))

            import re

            time_pattern = re.compile(
                r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$"
            )

            if (
                not time_pattern.match(sleep_time)
                or not time_pattern.match(wake_time)
            ):
                self.send_json(
                    {"ok": False, "error": "Invalid time"},
                    400,
                )
                return

            result = subprocess.run(
                [
                    "/usr/bin/sudo",
                    "/usr/local/bin/ledpi-set-schedule",
                    sleep_time,
                    wake_time,
                ],
                capture_output=True,
                text=True,
                check=False,
            )

            if result.returncode != 0:
                self.send_json(
                    {
                        "ok": False,
                        "error": result.stderr.strip()
                        or "Unable to update schedule",
                    },
                    500,
                )
                return

            self.send_json({
                "ok": True,
                "sleep": sleep_time,
                "wake": wake_time,
            })
            return

        if parsed.path == "/api/system":
            action = str(data.get("action", ""))

            if action not in {
                "sleep",
                "wake",
                "restart",
                "shutdown",
            }:
                self.send_json(
                    {"ok": False, "error": "Invalid system action"},
                    400,
                )
                return

            self.send_json({"ok": True, "action": action})

            subprocess.Popen(
                [
                    "/usr/bin/sudo",
                    "/usr/local/bin/ledpi-system-control",
                    action,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return

        if parsed.path == "/api/delete":
            filename = Path(
                str(data.get("filename", ""))
            ).name

            if not filename or not filename.endswith(".mp4"):
                self.send_json(
                    {"ok": False, "error": "Invalid filename"},
                    400,
                )
                return

            current = read_json(CURRENT_FILE, {})

            if current.get("current") == filename:
                self.send_json(
                    {
                        "ok": False,
                        "error": "Press Next before deleting the active video.",
                    },
                    409,
                )
                return

            target = CONVERTED / filename

            if not target.is_file():
                self.send_json(
                    {"ok": False, "error": "File not found"},
                    404,
                )
                return

            target.unlink()
            self.send_json({"ok": True, "deleted": filename})
            return

        self.send_json(
            {"ok": False, "error": "Unknown endpoint"},
            404,
        )


if __name__ == "__main__":
    STATUS.mkdir(parents=True, exist_ok=True)

    if not SETTINGS_FILE.exists():
        write_json(SETTINGS_FILE, {"brightness": 50})

    server = ThreadingHTTPServer(
        (HOST, PORT),
        LEDPIHandler,
    )

    print(f"LEDPI Control Centre listening on port {PORT}")
    server.serve_forever()
