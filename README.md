# LEDPi

A Raspberry Pi-powered HUB75 RGB LED matrix display system.

## Features

- Video and animated GIF playback
- Automatic FFmpeg conversion
- Browser upload and queue control
- Browser display simulator
- Weather screens
- Live railway departures
- MPD/Volumio now-playing screens
- AVTV status integration
- Adjustable brightness
- Scheduled sleep and wake
- systemd services

## Reference display

Two chained 64 × 32 HUB75 panels producing a combined 128 × 32 display.

## Repository structure

- `src/` — Python programs
- `web/` — control interface and simulator
- `systemd/` — services and timers
- `scripts/` — sleep and wake utilities
- `config/` — example configuration
- `runtime/` — uploaded and generated files

Personal media, API keys, local settings and generated status files are excluded
from Git.
