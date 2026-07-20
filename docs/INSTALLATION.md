# LEDPi Installation

## Supported reference system

The reference installation uses:

- Raspberry Pi OS or Debian 13
- Python 3
- Two chained 64 x 32 HUB75 RGB panels
- Adafruit RGB Matrix HAT-compatible wiring
- Combined resolution of 128 x 32

## Fresh installation

Clone the repository:

    git clone https://github.com/avtransfersuk-gif/Led-pi.git
    cd Led-pi

Review the configuration:

    nano config/ledpi.example.conf

Run the installer:

    sudo bash install.sh

The installer will install dependencies, build the RGB matrix library, create
the Python virtual environment, copy the LEDPi software, install systemd
services and timers, and start the display.

## Integrations

After installation, edit:

    /home/howard/ledpi/config/integrations.json

This controls AVTV, radio, railway and weather integrations.

## Web interface

The default address is:

    http://ledpi.local:8080

## Service commands

    systemctl status ledpi-display.service
    systemctl status ledpi-queue.service
    systemctl status ledpi-web.service

## Power warning

Do not power the LED panels directly from the Raspberry Pi.

Use a suitable external 5V power supply and ensure the panel supply and
Raspberry Pi share a common ground.
