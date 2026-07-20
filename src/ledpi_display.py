#!/home/howard/ledpi-venv/bin/python

import json
import math
import random
import signal
import socket
import subprocess
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from rgbmatrix import RGBMatrix, RGBMatrixOptions

# ---------------------------------------------------------------------
# Optional local integrations configuration
#
# Copy config/integrations.example.json to config/integrations.json and
# edit it for your own network. integrations.json is excluded from Git.
# ---------------------------------------------------------------------

INTEGRATIONS_FILE = (
    Path(__file__).resolve().parent.parent
    / "config"
    / "integrations.json"
)


def load_integrations():
    defaults = {
        "avtv": {
            "enabled": False,
            "status_url": ""
        },
        "radios": [],
        "trains": {
            "enabled": False,
            "station_code": "ELS",
            "api_key": ""
        },
        "weather": {
            "enabled": True,
            "location": "Borehamwood"
        }
    }

    try:
        if INTEGRATIONS_FILE.exists():
            supplied = json.loads(
                INTEGRATIONS_FILE.read_text(encoding="utf-8")
            )

            for section, value in supplied.items():
                if (
                    section in defaults
                    and isinstance(defaults[section], dict)
                    and isinstance(value, dict)
                ):
                    defaults[section].update(value)
                else:
                    defaults[section] = value
    except Exception as exc:
        print(f"Could not load integrations configuration: {exc}")

    return defaults


INTEGRATIONS = load_integrations()

AVTV_CONFIG = INTEGRATIONS.get("avtv", {})
AVTV_STATUS_URL = AVTV_CONFIG.get("status_url", "")

RADIO_STATIONS = [
    (
        station.get("name", "RADIO"),
        station.get("host", ""),
        int(station.get("port", 6600)),
    )
    for station in INTEGRATIONS.get("radios", [])
    if station.get("enabled", True) and station.get("host")
]

TRAIN_CONFIG = INTEGRATIONS.get("trains", {})
TRAIN_API_KEY = TRAIN_CONFIG.get("api_key", "")
TRAIN_STATION_CODE = TRAIN_CONFIG.get("station_code", "ELS")


BASE = Path("/home/howard/ledpi")
STATUS_FILE = BASE / "status/current.json"
WEATHER_FILE = BASE / "status/weather.json"


AVTV_TOKEN = "AVTV-LOCAL-2026"
AVTV_REFRESH_SECONDS = 300

avtv_cached_status = None
avtv_last_fetch = 0.0

WIDTH = 128
HEIGHT = 32
FPS = 30
FRAME_SIZE = WIDTH * HEIGHT * 3
ROTATE_180 = True

VIDEO_CLOCK_INTERVAL = 60
VIDEO_CLOCK_SECONDS = 5

TRAIN_BOARD_INTERVAL = 360
TRAIN_BOARD_SECONDS = 12

RADIO_BOARD_INTERVAL = 360
RADIO_PAGE_SECONDS = 4



TRAIN_API_URL = (
    "https://api1.raildata.org.uk/"
    "1010-live-arrival-and-departure-boards-arr-and-dep1_1/"
    "LDBWS/api/20220120/"
    "GetArrDepBoardWithDetails/ELS?numRows=10"
)

# First trains after three minutes; first radios after six minutes.
next_train_board_time = time.monotonic() + 180
next_radio_board_time = time.monotonic() + 360

options = RGBMatrixOptions()
options.rows = 32
options.cols = 64
options.chain_length = 2
options.parallel = 1
options.hardware_mapping = "adafruit-hat"
options.gpio_slowdown = 8
options.brightness = 50
options.pwm_bits = 11

matrix = RGBMatrix(options=options)
canvas = matrix.CreateFrameCanvas()

try:
    clock_font = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        15,
    )
except OSError:
    clock_font = ImageFont.load_default()

try:
    weather_font = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        7,
    )
except OSError:
    weather_font = ImageFont.load_default()

# Crisp bitmap-style font for the 128 x 32 railway board.
try:
    train_font = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        12,
    )
except OSError:
    train_font = ImageFont.load_default()


stars = [
    (
        random.randrange(WIDTH),
        random.randrange(HEIGHT),
        random.randrange(80, 256),
    )
    for _ in range(45)
]

planet_left = True
previous_mode = None

INFO_INTERVAL = 300
last_info_time = time.monotonic()
info_active = False
cached_ip = "ledpi.local"

try:
    info_font = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        8,
    )
except OSError:
    info_font = ImageFont.load_default()


def read_status():
    try:
        return json.loads(STATUS_FILE.read_text())
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {"mode": "clock", "current": None}


def output_image(image):
    global canvas

    image = image.convert("RGB")

    if ROTATE_180:
        image = image.rotate(180)

    canvas.SetImage(image)
    canvas = matrix.SwapOnVSync(canvas)


def draw_planet(draw, x, y):
    draw.ellipse((x - 8, y - 8, x + 8, y + 8), fill=(45, 10, 95))
    draw.ellipse((x - 6, y - 6, x + 3, y + 3), fill=(120, 40, 190))
    draw.arc(
        (x - 13, y - 5, x + 13, y + 5),
        start=190,
        end=350,
        fill=(60, 170, 255),
        width=2,
    )


def get_current_ip():
    try:
        result = subprocess.check_output(
            ["/usr/bin/hostname", "-I"],
            text=True,
        )

        addresses = [
            item for item in result.split()
            if item.count(".") == 3
        ]

        if addresses:
            return addresses[0]

    except (subprocess.SubprocessError, OSError):
        pass

    return "ledpi.local"


def centred_text(draw, y, text, font, colour):
    box = draw.textbbox((0, 0), text, font=font)
    width = box[2] - box[0]
    draw.text(
        ((WIDTH - width) // 2, y),
        text,
        font=font,
        fill=colour,
    )


def draw_info_screen():
    image = Image.new("RGB", (WIDTH, HEIGHT), "black")
    draw = ImageDraw.Draw(image)

    centred_text(
        draw, 0,
        "WEB CONTROL",
        info_font,
        (255, 60, 60),
    )

    centred_text(
        draw, 10,
        f"{cached_ip}:8080",
        info_font,
        (0, 255, 255),
    )

    centred_text(
        draw, 21,
        "NO LOGIN REQUIRED",
        info_font,
        (80, 255, 80),
    )

    output_image(image)


def centred_weather_text(draw, y, text, colour):
    box = draw.textbbox((0, 0), text, font=weather_font)
    width = box[2] - box[0]

    draw.text(
        ((WIDTH - width) // 2, y),
        text,
        font=weather_font,
        fill=colour,
    )


def draw_weather():
    image = Image.new("RGB", (WIDTH, HEIGHT), "black")
    draw = ImageDraw.Draw(image)

    try:
        weather = json.loads(WEATHER_FILE.read_text())

        location = str(
            weather.get("location", "BOREHAMWOOD")
        ).upper()

        temperature = weather.get("temperature", "?")
        condition = str(
            weather.get("condition", "WEATHER")
        ).upper()

        rain = weather.get("rain_percent", "?")
        wind = weather.get("wind_mph", "?")

        centred_weather_text(
            draw,
            0,
            f"{location}  {temperature}C",
            (255, 200, 40),
        )

        centred_weather_text(
            draw,
            10,
            condition[:22],
            (80, 210, 255),
        )

        centred_weather_text(
            draw,
            21,
            f"RAIN {rain}%  WIND {wind}MPH",
            (100, 255, 130),
        )

    except (
        FileNotFoundError,
        json.JSONDecodeError,
        OSError,
    ):
        centred_weather_text(
            draw,
            11,
            "WEATHER UNAVAILABLE",
            (255, 60, 60),
        )

    output_image(image)


fire_heat = [
    [0 for _ in range(WIDTH)]
    for _ in range(HEIGHT + 2)
]


def fire_colour(value):
    value = max(0, min(255, int(value)))

    if value < 64:
        return (value * 3, 0, 0)

    if value < 128:
        return (255, (value - 64) * 3, 0)

    if value < 192:
        return (255, 192 + (value - 128), 0)

    return (255, 255, min(255, (value - 192) * 4))


def draw_fire():
    # Seed the bottom line with constantly changing heat.
    for x in range(WIDTH):
        fire_heat[HEIGHT][x] = random.randrange(150, 256)
        fire_heat[HEIGHT + 1][x] = random.randrange(180, 256)

    # Move and cool the heat as it rises.
    for y in range(HEIGHT):
        for x in range(WIDTH):
            left = fire_heat[y + 1][(x - 1) % WIDTH]
            centre = fire_heat[y + 1][x]
            right = fire_heat[y + 1][(x + 1) % WIDTH]
            below = fire_heat[min(y + 2, HEIGHT + 1)][x]

            cooling = random.randrange(0, 18)

            fire_heat[y][x] = max(
                0,
                (left + centre + right + below) // 4 - cooling,
            )

    image = Image.new("RGB", (WIDTH, HEIGHT), "black")
    pixels = image.load()

    for y in range(HEIGHT):
        for x in range(WIDTH):
            pixels[x, y] = fire_colour(fire_heat[y][x])

    output_image(image)


def fetch_avtv_status():
    global avtv_cached_status, avtv_last_fetch

    now = time.monotonic()

    # Return the cached result without contacting AVTV again.
    if (
        avtv_cached_status is not None
        and now - avtv_last_fetch < AVTV_REFRESH_SECONDS
    ):
        return avtv_cached_status

    request = urllib.request.Request(
        AVTV_STATUS_URL,
        headers={
            "X-AVTV-Token": AVTV_TOKEN,
            "User-Agent": "LEDPI/1.0",
        },
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=2,
        ) as response:
            status = json.load(response)

        avtv_cached_status = status
        avtv_last_fetch = now
        return status

    except Exception as error:
        print(
            f"AVTV status fetch failed: {error}",
            flush=True,
        )

        # Continue displaying the previous successful result.
        if avtv_cached_status is not None:
            return avtv_cached_status

        return None


def fitted_font(draw, text, max_width, max_size, min_size=5):
    text = str(text)

    for size in range(max_size, min_size - 1, -1):
        try:
            font = ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/"
                "DejaVuSans-Bold.ttf",
                size,
            )
        except OSError:
            font = ImageFont.load_default()

        box = draw.textbbox((0, 0), text, font=font)
        width = box[2] - box[0]

        if width <= max_width:
            return font

    return ImageFont.load_default()


def centred_fitted_text(
    draw,
    y,
    text,
    max_width,
    max_size,
    colour,
):
    font = fitted_font(
        draw,
        text,
        max_width,
        max_size,
    )

    box = draw.textbbox((0, 0), text, font=font)
    width = box[2] - box[0]

    draw.text(
        ((WIDTH - width) // 2, y),
        text,
        font=font,
        fill=colour,
    )


def draw_avtv():
    image = Image.new("RGB", (WIDTH, HEIGHT), "black")
    draw = ImageDraw.Draw(image)

    status = fetch_avtv_status()

    if not status:
        centred_fitted_text(
            draw,
            10,
            "AVTV UNAVAILABLE",
            WIDTH - 4,
            9,
            (255, 60, 60),
        )
        output_image(image)
        return

    mode = str(
        status.get("mode", "AVTV")
    ).upper()

    title = str(
        status.get("title", "NO PROGRAMME")
    )

    next_title = str(
        status.get("next", "NOT SCHEDULED")
    )

    centred_fitted_text(
        draw,
        0,
        f"AVTV {mode}",
        WIDTH - 2,
        8,
        (255, 70, 70),
    )

    centred_fitted_text(
        draw,
        10,
        title,
        WIDTH - 4,
        10,
        (255, 255, 255),
    )

    centred_fitted_text(
        draw,
        22,
        f"NEXT: {next_title}",
        WIDTH - 4,
        7,
        (70, 210, 255),
    )

    output_image(image)


def short_train_destination(name):
    replacements = {
        "St Albans": "STALBNS",
        "Sutton (London)": "SUTTON",
        "Rainham (Kent)": "RAINHAM",
        "St Pancras International": "PANCRAS",
        "Three Bridges": "3BRIDGE",
        "Bedford": "BEDFORD",
        "Luton": "LUTON",
    }

    name = replacements.get(name, str(name).upper())
    name = name.replace("  ", " ").replace(".", "")
    return name[:7]

def get_train_services():
    request = urllib.request.Request(
        TRAIN_API_URL,
        headers={
            "x-apikey": TRAIN_API_KEY,
            "User-Agent": "LEDPI-Live-Trains/1.0",
        },
    )

    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            data = json.load(response)

        return data.get("trainServices", [])

    except Exception as error:
        print(f"Train API error: {error}", flush=True)
        return []


def format_train_message(service):
    scheduled = service.get("std") or service.get("sta") or "--:--"

    destinations = service.get("destination") or []
    if destinations:
        destination = destinations[0].get(
            "locationName",
            "UNKNOWN",
        )
    else:
        destination = "UNKNOWN"

    expected = service.get("etd") or service.get("eta") or ""
    platform = service.get("platform") or ""

    destination = str(destination).upper()

    if expected == "Cancelled":
        status = "CANCELLED"
    elif expected == "On time" or not expected:
        status = "ON TIME"
    else:
        status = f"EXPECTED {expected}"

    message = f"{scheduled}  {destination}  {status}"

    if platform:
        message += f"  PLATFORM {platform}"

    return message


def make_train_header():
    image = Image.new("RGB", (WIDTH, HEIGHT), "black")
    draw = ImageDraw.Draw(image)

    draw.rectangle(
        (0, 0, WIDTH - 1, 9),
        fill=(38, 20, 0),
    )

    draw.text(
        (10, -1),
        "ELSTREE LIVE DEPARTURES",
        font=weather_font,
        fill=(255, 220, 80),
    )

    return image


def show_scrolling_train_message(
    message,
    expected_video=None,
):
    amber = (255, 185, 25)
    red = (255, 55, 40)

    colour = red if "CANCELLED" in message else amber

    dummy = Image.new("RGB", (WIDTH, HEIGHT), "black")
    dummy_draw = ImageDraw.Draw(dummy)

    box = dummy_draw.textbbox(
        (0, 0),
        message,
        font=train_font,
    )

    text_width = box[2] - box[0]
    text_height = box[3] - box[1]

    x = WIDTH
    y = 17 - (text_height // 2) - box[1]

    while x > -text_width:
        if expected_video is not None:
            current_status = read_status()

            if (
                current_status.get("mode") != "video"
                or current_status.get("current")
                != expected_video
            ):
                return False

        image = make_train_header()
        draw = ImageDraw.Draw(image)

        draw.text(
            (x, y),
            message,
            font=train_font,
            fill=colour,
        )

        output_image(image)

        x -= 1
        time.sleep(0.045)

    return True


def show_train_board(
    seconds=TRAIN_BOARD_SECONDS,
    expected_video=None,
):
    services = get_train_services()

    if not services:
        image = make_train_header()
        draw = ImageDraw.Draw(image)

        centred_text(
            draw,
            17,
            "TRAINS OFFLINE",
            weather_font,
            (255, 55, 40),
        )

        output_image(image)
        ends = time.monotonic() + 5

        while time.monotonic() < ends:
            time.sleep(0.1)

        return

    for service in services[:2]:
        message = format_train_message(service)

        if not show_scrolling_train_message(
            message,
            expected_video=expected_video,
        ):
            return

def clean_radio_text(value):
    value = str(value or "").strip()
    value = value.replace("_", " ")

    while "  " in value:
        value = value.replace("  ", " ")

    return value


def get_radio_now_playing(name, host, port):
    try:
        with socket.create_connection(
            (host, port),
            timeout=1.5,
        ) as sock:
            sock.settimeout(1.5)

            greeting = sock.recv(1024).decode(
                "utf-8",
                errors="replace",
            )

            if not greeting.startswith("OK MPD"):
                raise RuntimeError("Invalid MPD response")

            sock.sendall(b"currentsong\nclose\n")

            chunks = []

            while True:
                try:
                    chunk = sock.recv(4096)
                except socket.timeout:
                    break

                if not chunk:
                    break

                chunks.append(chunk)

        response = b"".join(chunks).decode(
            "utf-8",
            errors="replace",
        )

        fields = {}

        for line in response.splitlines():
            if ": " in line:
                key, value = line.split(": ", 1)
                fields.setdefault(key, value)

        artist = clean_radio_text(
            fields.get("Artist")
            or fields.get("AlbumArtist")
            or ""
        )

        title = clean_radio_text(fields.get("Title") or "")

        filename = clean_radio_text(fields.get("file") or "")
        filename = filename.rsplit("/", 1)[-1]

        if "." in filename:
            filename = filename.rsplit(".", 1)[0]

        if not title:
            title = filename or "UNKNOWN TRACK"

        return {
            "name": name,
            "online": True,
            "artist": artist,
            "title": title,
        }

    except Exception as error:
        print(
            f"{name} unavailable: {error}",
            flush=True,
        )

        return {
            "name": name,
            "online": False,
            "artist": "",
            "title": "OFFLINE",
        }


def make_radio_page(station):
    image = Image.new("RGB", (WIDTH, HEIGHT), "black")
    draw = ImageDraw.Draw(image)

    cyan = (40, 220, 255)
    yellow = (255, 210, 60)
    white = (255, 255, 255)
    red = (255, 55, 45)

    name = station["name"]

    draw.rectangle(
        (0, 0, WIDTH - 1, 8),
        fill=(0, 30, 42),
    )

    centred_text(
        draw,
        0,
        name,
        train_font,
        cyan,
    )

    if not station["online"]:
        centred_text(
            draw,
            13,
            "OFFLINE",
            train_font,
            red,
        )
        return image

    artist = station["artist"].upper()
    title = station["title"].upper()

    if not artist:
        artist = "NOW PLAYING"

    def fitted_radio_font(text_value, max_width, max_size=9, min_size=5):
        text_value = str(text_value)

        for size in range(max_size, min_size - 1, -1):
            try:
                font = ImageFont.truetype(
                    "/usr/share/fonts/truetype/dejavu/"
                    "DejaVuSansMono-Bold.ttf",
                    size,
                )
            except OSError:
                font = ImageFont.load_default()

            box = draw.textbbox(
                (0, 0),
                text_value,
                font=font,
            )

            if box[2] - box[0] <= max_width:
                return font

        return ImageFont.load_default()

    artist_font = fitted_radio_font(
        artist,
        WIDTH - 4,
        max_size=9,
        min_size=5,
    )

    title_font = fitted_radio_font(
        title,
        WIDTH - 4,
        max_size=9,
        min_size=5,
    )

    centred_text(
        draw,
        10,
        artist,
        artist_font,
        yellow,
    )

    centred_text(
        draw,
        21,
        title,
        title_font,
        white,
    )

    return image


def get_all_radio_pages():
    stations = []

    for name, host, port in RADIO_STATIONS:
        stations.append(
            get_radio_now_playing(name, host, port)
        )

    return [
        make_radio_page(station)
        for station in stations
    ]


def show_radio_pages(
    seconds_per_page=RADIO_PAGE_SECONDS,
    expected_video=None,
):
    pages = get_all_radio_pages()

    for image in pages:
        output_image(image)
        page_ends = time.monotonic() + seconds_per_page

        while time.monotonic() < page_ends:
            if expected_video is not None:
                current_status = read_status()

                if (
                    current_status.get("mode") != "video"
                    or current_status.get("current")
                    != expected_video
                ):
                    return

            time.sleep(0.1)


def draw_clock():
    image = Image.new("RGB", (WIDTH, HEIGHT), "black")
    draw = ImageDraw.Draw(image)

    pulse = (math.sin(time.monotonic() * 3) + 1) / 2

    for x, y, level in stars:
        brightness = int(level * (0.55 + pulse * 0.45))
        draw.point((x, y), fill=(brightness, brightness, brightness))

    if planet_left:
        draw_planet(draw, 13, 16)
    else:
        draw_planet(draw, 115, 16)

    text = datetime.now().strftime("%H:%M:%S")
    box = draw.textbbox((0, 0), text, font=clock_font)

    text_width = box[2] - box[0]
    text_height = box[3] - box[1]

    x = (WIDTH - text_width) // 2
    y = (HEIGHT - text_height) // 2 - box[1]

    draw.text((x + 1, y), text, font=clock_font, fill=(80, 0, 0))
    draw.text((x, y), text, font=clock_font, fill=(255, 0, 0))

    output_image(image)


def play_video(path):
    global next_train_board_time
    global next_radio_board_time

    print(f"Opening video: {path.name}", flush=True)

    command = [
        "/usr/bin/ffmpeg",
        "-hide_banner",
        "-loglevel", "error",
        "-i", str(path),
        "-an",
        "-vf", f"scale={WIDTH}:{HEIGHT}:flags=neighbor,fps={FPS}",
        "-pix_fmt", "rgb24",
        "-f", "rawvideo",
        "pipe:1",
    ]

    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=FRAME_SIZE * 4,
    )

    frame_period = 1.0 / FPS
    next_frame_time = time.monotonic()
    next_video_clock = time.monotonic() + VIDEO_CLOCK_INTERVAL
    information_screen = 0

    try:
        while True:
            status = read_status()

            if status.get("mode") != "video":
                print("Queue changed to clock", flush=True)
                break

            if status.get("current") != path.name:
                print("Queue changed to another video", flush=True)
                break

            if time.monotonic() >= next_train_board_time:
                print(
                    f"Showing live train board during {path.name}",
                    flush=True,
                )

                process.send_signal(signal.SIGSTOP)

                try:
                    show_train_board(
                        expected_video=path.name,
                    )
                finally:
                    process.send_signal(signal.SIGCONT)

                next_train_board_time = (
                    time.monotonic() + TRAIN_BOARD_INTERVAL
                )
                next_frame_time = time.monotonic()
                continue

            if time.monotonic() >= next_radio_board_time:
                print(
                    f"Showing radio pages during {path.name}",
                    flush=True,
                )

                process.send_signal(signal.SIGSTOP)

                try:
                    show_radio_pages(
                        expected_video=path.name,
                    )
                finally:
                    process.send_signal(signal.SIGCONT)

                next_radio_board_time = (
                    time.monotonic() + RADIO_BOARD_INTERVAL
                )

                # Prevent the normal clock appearing immediately after.
                next_video_clock = (
                    time.monotonic() + VIDEO_CLOCK_INTERVAL
                )

                next_frame_time = time.monotonic()
                continue

            if time.monotonic() >= next_video_clock:
                print(
                    f"Showing five-second clock during {path.name}",
                    flush=True,
                )

                process.send_signal(signal.SIGSTOP)
                clock_ends = time.monotonic() + VIDEO_CLOCK_SECONDS

                try:
                    while time.monotonic() < clock_ends:
                        current_status = read_status()

                        if (
                            current_status.get("mode") != "video"
                            or current_status.get("current") != path.name
                        ):
                            break

                        if information_screen == 0:
                            draw_clock()
                        elif information_screen == 1:
                            draw_weather()
                        elif information_screen == 2:
                            draw_fire()
                        else:
                            draw_avtv()

                        time.sleep(0.05)
                finally:
                    process.send_signal(signal.SIGCONT)

                information_screen = (
                    information_screen + 1
                ) % 4

                next_video_clock = (
                    time.monotonic() + VIDEO_CLOCK_INTERVAL
                )
                next_frame_time = time.monotonic()
                continue

            frame = process.stdout.read(FRAME_SIZE)

            if len(frame) != FRAME_SIZE:
                error = process.stderr.read().decode(
                    "utf-8", errors="replace"
                ).strip()

                print(
                    f"Video ended: {path.name}"
                    + (f" — {error}" if error else ""),
                    flush=True,
                )
                break

            image = Image.frombytes("RGB", (WIDTH, HEIGHT), frame)
            output_image(image)

            next_frame_time += frame_period
            delay = next_frame_time - time.monotonic()

            if delay > 0:
                time.sleep(delay)
            else:
                next_frame_time = time.monotonic()

    finally:
        process.terminate()

        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()


def clear_display():
    output_image(Image.new("RGB", (WIDTH, HEIGHT), "black"))


def main():
    global planet_left, previous_mode
    global last_info_time, info_active, cached_ip
    global next_train_board_time
    global next_radio_board_time

    print("LEDPI physical display started", flush=True)

    try:
        while True:
            status = read_status()
            mode = status.get("mode", "clock")
            filename = status.get("current")

            if mode == "video" and filename:
                current = BASE / "converted" / filename

                if current.is_file():
                    previous_mode = "video"
                    play_video(current)
                else:
                    print(f"Missing video: {current}", flush=True)
                    time.sleep(0.5)
            else:
                if time.monotonic() >= next_radio_board_time:
                    print(
                        "Showing radio pages over clock",
                        flush=True,
                    )

                    show_radio_pages()

                    next_radio_board_time = (
                        time.monotonic() + RADIO_BOARD_INTERVAL
                    )
                    continue

                if time.monotonic() >= next_train_board_time:
                    print(
                        "Showing live train board over clock",
                        flush=True,
                    )

                    show_train_board()
                    next_train_board_time = (
                        time.monotonic() + TRAIN_BOARD_INTERVAL
                    )
                    continue

                if previous_mode != "clock":
                    planet_left = not planet_left

                    if time.monotonic() - last_info_time >= INFO_INTERVAL:
                        info_active = True
                        cached_ip = get_current_ip()
                        last_info_time = time.monotonic()
                    else:
                        info_active = False

                previous_mode = "clock"

                if info_active:
                    draw_info_screen()
                else:
                    draw_clock()

                time.sleep(0.05)

    except KeyboardInterrupt:
        pass
    finally:
        clear_display()


if __name__ == "__main__":
    main()
