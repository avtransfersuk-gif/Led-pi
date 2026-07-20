#!/usr/bin/env python3

import json
from pathlib import Path
import os
import urllib.request
from PIL import Image, ImageDraw, ImageFont

CONFIG_FILE = (
    Path(__file__).resolve().parent.parent
    / "config"
    / "integrations.json"
)


def load_train_config():
    defaults = {
        "enabled": False,
        "station_code": "ELS",
        "api_key": ""
    }

    try:
        if CONFIG_FILE.exists():
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            defaults.update(data.get("trains", {}))
    except Exception as exc:
        print(f"Could not load train configuration: {exc}")

    return defaults


TRAIN_CONFIG = load_train_config()
API_KEY = TRAIN_CONFIG.get("api_key", "")
STATION_CODE = TRAIN_CONFIG.get("station_code", "ELS")



API_URL = (
    "https://api1.raildata.org.uk/"
    "1010-live-arrival-and-departure-boards-arr-and-dep1_1/"
    "LDBWS/api/20220120/"
    "GetArrDepBoardWithDetails/ELS?numRows=10"
)

OUTPUT_FILE = "/home/howard/ledpi/inbox/elstree-trains.png"

WIDTH = 128
HEIGHT = 32

BLACK = (0, 0, 0)
AMBER = (255, 180, 40)
BRIGHT = (255, 220, 120)
RED = (255, 70, 70)
ORANGE = (255, 140, 0)


def short_destination(name):
    mapping = {
        "St Albans": "STALBNS",
        "Sutton (London)": "SUTTON",
        "Luton": "LUTON",
        "Rainham (Kent)": "RAINHAM",
        "St Pancras International": "STPNCRS",
        "Bedford": "BEDFORD",
    }
    name = mapping.get(name, name.upper().replace(" ", ""))
    return name[:7]


def short_status(expected, scheduled):
    if not expected or expected == "On time" or expected == scheduled:
        return "ONT", BRIGHT
    if expected == "Cancelled":
        return "CAN", RED
    return expected[:5], ORANGE


request = urllib.request.Request(
    API_URL,
    headers={
        "x-apikey": API_KEY,
        "User-Agent": "LEDPI-Train-Board/1.0",
    },
)

services = []
try:
    with urllib.request.urlopen(request, timeout=15) as response:
        data = json.load(response)
    services = data.get("trainServices", [])
except Exception:
    services = []

img = Image.new("RGB", (WIDTH, HEIGHT), BLACK)
draw = ImageDraw.Draw(img)

# PIL default font is bitmap-like and usually looks cleaner on LED panels
font = ImageFont.load_default()

# Header
draw.rectangle((0, 0, WIDTH - 1, 7), fill=(40, 20, 0))
draw.text((2, 0), "ELS DEP   DEST    ETD", font=font, fill=AMBER)

if not services:
    draw.text((2, 12), "NO LIVE DATA", font=font, fill=RED)
else:
    y = 9
    for service in services[:3]:
        scheduled = service.get("std") or service.get("sta") or "--:--"

        dests = service.get("destination") or []
        if dests:
            destination = dests[0].get("locationName", "UNKNOWN")
        else:
            destination = "UNKNOWN"

        expected = service.get("etd") or service.get("eta") or ""
        destination = short_destination(destination)
        status, status_colour = short_status(expected, scheduled)

        # Slightly cleaner fixed layout
        draw.text((2, y), scheduled, font=font, fill=BRIGHT)
        draw.text((40, y), destination, font=font, fill=AMBER)
        draw.text((94, y), status, font=font, fill=status_colour)

        y += 8

tmp_file = OUTPUT_FILE + ".tmp.png"
img.save(tmp_file)
os.replace(tmp_file, OUTPUT_FILE)

print(f"Created: {OUTPUT_FILE}")
