#!/bin/bash

set -Eeuo pipefail

INSTALLER_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_FILE="$INSTALLER_DIR/config/ledpi.conf"
LOG_FILE="/var/log/ledpi-installer.log"

exec > >(tee -a "$LOG_FILE") 2>&1

echo
echo "=================================================="
echo "             LEDPI AUTOMATIC INSTALLER"
echo "=================================================="
echo

if [ "$(id -u)" -ne 0 ]; then
    echo "Please run this installer using:"
    echo "sudo bash install.sh"
    exit 1
fi

if [ ! -f "$CONFIG_FILE" ]; then
    echo "ERROR: Missing configuration file:"
    echo "$CONFIG_FILE"
    exit 1
fi

# shellcheck disable=SC1090
source "$CONFIG_FILE"

TARGET_USER="${LEDPI_USER:-howard}"
TARGET_GROUP="${LEDPI_GROUP:-$TARGET_USER}"
TARGET_HOME="${LEDPI_HOME:-/home/$TARGET_USER}"
TARGET_DIR="${LEDPI_DIR:-$TARGET_HOME/ledpi}"
VENV_DIR="${LEDPI_VENV:-$TARGET_HOME/ledpi-venv}"
RGB_SOURCE="${RGB_MATRIX_SOURCE:-$TARGET_HOME/rpi-rgb-led-matrix}"

PANEL_ROWS="${PANEL_ROWS:-32}"
PANEL_COLS="${PANEL_COLS:-64}"
CHAIN_LENGTH="${CHAIN_LENGTH:-2}"
PARALLEL="${PARALLEL:-1}"
HARDWARE_MAPPING="${HARDWARE_MAPPING:-adafruit-hat}"
GPIO_SLOWDOWN="${GPIO_SLOWDOWN:-8}"
DEFAULT_BRIGHTNESS="${DEFAULT_BRIGHTNESS:-50}"
WEB_PORT="${WEB_PORT:-8080}"
SLEEP_TIME="${SLEEP_TIME:-23:00}"
WAKE_TIME="${WAKE_TIME:-07:05}"
NEW_HOSTNAME="${HOSTNAME:-ledpi}"

echo "Installation target:"
echo "  User:          $TARGET_USER"
echo "  Application:   $TARGET_DIR"
echo "  Python venv:   $VENV_DIR"
echo "  Matrix source: $RGB_SOURCE"
echo "  Matrix size:   ${PANEL_COLS} x $((PANEL_ROWS * PARALLEL))"
echo "  Chain length:  $CHAIN_LENGTH"
echo

if ! id "$TARGET_USER" >/dev/null 2>&1; then
    echo "User '$TARGET_USER' does not exist."
    read -r -p "Create this user now? [Y/n]: " CREATE_USER
    CREATE_USER="${CREATE_USER:-Y}"

    if [[ "$CREATE_USER" =~ ^[Yy]$ ]]; then
        useradd -m -s /bin/bash "$TARGET_USER"
        usermod -aG sudo "$TARGET_USER"
        TARGET_HOME="$(getent passwd "$TARGET_USER" | cut -d: -f6)"
        TARGET_DIR="$TARGET_HOME/ledpi"
        VENV_DIR="$TARGET_HOME/ledpi-venv"
        RGB_SOURCE="$TARGET_HOME/rpi-rgb-led-matrix"
    else
        echo "Installation cancelled."
        exit 1
    fi
fi

echo
read -r -p "Set hostname to '$NEW_HOSTNAME'? [Y/n]: " SET_HOSTNAME
SET_HOSTNAME="${SET_HOSTNAME:-Y}"

if [[ "$SET_HOSTNAME" =~ ^[Yy]$ ]]; then
    hostnamectl set-hostname "$NEW_HOSTNAME"
fi

echo
echo "Installing required Debian packages..."

apt-get update

DEBIAN_FRONTEND=noninteractive apt-get install -y \
    git \
    build-essential \
    cmake \
    pkg-config \
    python3 \
    python3-dev \
    python3-pip \
    python3-venv \
    python3-pil \
    ffmpeg \
    samba \
    samba-common-bin \
    network-manager \
    fonts-dejavu-core \
    rsync \
    curl

echo
echo "Creating LEDPI folders..."

install -d -o "$TARGET_USER" -g "$TARGET_GROUP" -m 0775 \
    "$TARGET_DIR" \
    "$TARGET_DIR/inbox" \
    "$TARGET_DIR/converted" \
    "$TARGET_DIR/originals" \
    "$TARGET_DIR/failed" \
    "$TARGET_DIR/media" \
    "$TARGET_DIR/images" \
    "$TARGET_DIR/status" \
    "$TARGET_DIR/config"

echo
echo "Installing LEDPI programs..."

rsync -a \
    --exclude='__pycache__' \
    "$INSTALLER_DIR/src/" "$TARGET_DIR/"

rsync -a \
    "$INSTALLER_DIR/web/" "$TARGET_DIR/"

if [ -f "$INSTALLER_DIR/config/integrations.example.json" ]; then
    cp "$INSTALLER_DIR/config/integrations.example.json" \
       "$TARGET_DIR/config/integrations.example.json"

    if [ ! -f "$TARGET_DIR/config/integrations.json" ]; then
        cp "$INSTALLER_DIR/config/integrations.example.json" \
           "$TARGET_DIR/config/integrations.json"
    fi
fi

chown -R "$TARGET_USER:$TARGET_GROUP" "$TARGET_DIR"

find "$TARGET_DIR" -type d -exec chmod 0775 {} +
find "$TARGET_DIR" -type f -exec chmod 0664 {} +

chmod 0775 \
    "$TARGET_DIR/ledpi_display.py" \
    "$TARGET_DIR/ledpi_queue.py" \
    "$TARGET_DIR/ledpi_web.py" \
    "$TARGET_DIR/ledpi_blanker.py" \
    "$TARGET_DIR/train_board.py" \
    "$TARGET_DIR/weather_fetch.py"

echo
echo "Applying panel and web settings..."

python3 - "$TARGET_DIR/ledpi_display.py" \
    "$PANEL_ROWS" \
    "$PANEL_COLS" \
    "$CHAIN_LENGTH" \
    "$PARALLEL" \
    "$HARDWARE_MAPPING" \
    "$GPIO_SLOWDOWN" \
    "$DEFAULT_BRIGHTNESS" <<'PYTHON'
import re
import sys
from pathlib import Path

path = Path(sys.argv[1])
rows, cols, chain, parallel = sys.argv[2:6]
mapping, slowdown, brightness = sys.argv[6:9]

text = path.read_text()

replacements = {
    r'options\.rows\s*=\s*\d+': f'options.rows = {rows}',
    r'options\.cols\s*=\s*\d+': f'options.cols = {cols}',
    r'options\.chain_length\s*=\s*\d+': f'options.chain_length = {chain}',
    r'options\.parallel\s*=\s*\d+': f'options.parallel = {parallel}',
    r'options\.hardware_mapping\s*=\s*["\'][^"\']+["\']':
        f'options.hardware_mapping = "{mapping}"',
    r'options\.gpio_slowdown\s*=\s*\d+':
        f'options.gpio_slowdown = {slowdown}',
    r'options\.brightness\s*=\s*\d+':
        f'options.brightness = {brightness}',
}

for pattern, replacement in replacements.items():
    text, count = re.subn(pattern, replacement, text)
    if count == 0:
        print(f"WARNING: Could not find setting: {pattern}")

path.write_text(text)
PYTHON

python3 - "$TARGET_DIR/ledpi_blanker.py" \
    "$PANEL_ROWS" \
    "$PANEL_COLS" \
    "$CHAIN_LENGTH" \
    "$PARALLEL" \
    "$HARDWARE_MAPPING" \
    "$GPIO_SLOWDOWN" <<'PYTHON'
import re
import sys
from pathlib import Path

path = Path(sys.argv[1])
rows, cols, chain, parallel = sys.argv[2:6]
mapping, slowdown = sys.argv[6:8]

text = path.read_text(encoding="utf-8")

replacements = {
    r'options\.rows\s*=\s*\d+':
        f'options.rows = {rows}',

    r'options\.cols\s*=\s*\d+':
        f'options.cols = {cols}',

    r'options\.chain_length\s*=\s*\d+':
        f'options.chain_length = {chain}',

    r'options\.parallel\s*=\s*\d+':
        f'options.parallel = {parallel}',

    r'options\.hardware_mapping\s*=\s*["\'][^"\']+["\']':
        f'options.hardware_mapping = "{mapping}"',

    r'options\.gpio_slowdown\s*=\s*\d+':
        f'options.gpio_slowdown = {slowdown}',
}

for pattern, replacement in replacements.items():
    text, count = re.subn(pattern, replacement, text)

    if count == 0:
        print(f"WARNING: Blanker setting not found: {pattern}")

path.write_text(text, encoding="utf-8")
PYTHON

python3 - "$TARGET_DIR/ledpi_web.py" "$WEB_PORT" <<'PYTHON'
import re
import sys
from pathlib import Path

path = Path(sys.argv[1])
port = sys.argv[2]

text = path.read_text()
text, count = re.subn(r'^PORT\s*=\s*\d+', f'PORT = {port}', text, flags=re.M)

if count == 0:
    print("WARNING: Could not automatically set web port.")

path.write_text(text)
PYTHON

chown "$TARGET_USER:$TARGET_GROUP" \
    "$TARGET_DIR/ledpi_display.py" \
    "$TARGET_DIR/ledpi_web.py"

chmod 0775 \
    "$TARGET_DIR/ledpi_display.py" \
    "$TARGET_DIR/ledpi_web.py"

echo
echo "Creating Python virtual environment..."

rm -rf "$VENV_DIR"

sudo -u "$TARGET_USER" python3 -m venv "$VENV_DIR"

"$VENV_DIR/bin/pip" install --upgrade \
    pip \
    setuptools \
    wheel \
    packaging \
    pillow

echo
echo "Installing RGB matrix library..."

if [ -d "$RGB_SOURCE/.git" ]; then
    echo "Existing RGB matrix source found; updating it."
    sudo -u "$TARGET_USER" git -C "$RGB_SOURCE" pull --ff-only || true
else
    rm -rf "$RGB_SOURCE"

    sudo -u "$TARGET_USER" git clone \
        https://github.com/hzeller/rpi-rgb-led-matrix.git \
        "$RGB_SOURCE"
fi

make -C "$RGB_SOURCE" -j"$(nproc)"

make -C "$RGB_SOURCE/bindings/python" \
    PYTHON="$VENV_DIR/bin/python" \
    build

"$VENV_DIR/bin/pip" install "$RGB_SOURCE/bindings/python"

echo
echo "Installing systemd services..."

cat > /etc/systemd/system/ledpi-display.service <<EOF
[Unit]
Description=LEDPI Physical RGB Matrix Display
After=ledpi-queue.service
Requires=ledpi-queue.service
Conflicts=ledpi-blanker.service

[Service]
Type=simple
User=root
WorkingDirectory=$TARGET_DIR
ExecStart=$VENV_DIR/bin/python $TARGET_DIR/ledpi_display.py
Restart=always
RestartSec=3
UMask=0002

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/ledpi-blanker.service <<EOF
[Unit]
Description=LEDPI Black Screen Keeper
After=network.target
Conflicts=ledpi-display.service

[Service]
Type=simple
User=root
WorkingDirectory=$TARGET_DIR
ExecStart=$VENV_DIR/bin/python $TARGET_DIR/ledpi_blanker.py
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/ledpi-queue.service <<EOF
[Unit]
Description=LEDPI Automatic Video Converter and Queue
After=network.target

[Service]
Type=simple
User=$TARGET_USER
Group=$TARGET_GROUP
WorkingDirectory=$TARGET_DIR
ExecStart=/usr/bin/python3 $TARGET_DIR/ledpi_queue.py
Restart=always
RestartSec=3
UMask=0002

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/ledpi-web.service <<EOF
[Unit]
Description=LEDPI Control Centre Web Server
After=network.target

[Service]
Type=simple
User=$TARGET_USER
Group=$TARGET_GROUP
WorkingDirectory=$TARGET_DIR
ExecStart=/usr/bin/python3 $TARGET_DIR/ledpi_web.py
Restart=always
RestartSec=3
UMask=0002

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/ledpi-weather.service <<EOF
[Unit]
Description=LEDPI Weather Update
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=$TARGET_USER
Group=$TARGET_GROUP
WorkingDirectory=$TARGET_DIR
ExecStart=/usr/bin/python3 $TARGET_DIR/weather_fetch.py
UMask=0002
EOF

cat > /etc/systemd/system/ledpi-weather.timer <<'EOF'
[Unit]
Description=Refresh LEDPI Weather

[Timer]
OnBootSec=30
OnUnitActiveSec=10min
Persistent=true

[Install]
WantedBy=timers.target
EOF


install -m 0755 "$INSTALLER_DIR/scripts/ledpi-sleep" /usr/local/bin/ledpi-sleep
install -m 0755 "$INSTALLER_DIR/scripts/ledpi-wake" /usr/local/bin/ledpi-wake

cat > /etc/systemd/system/ledpi-sleep.service <<EOF
[Unit]
Description=Put LEDPI display to sleep

[Service]
Type=oneshot
ExecStart=/usr/local/bin/ledpi-sleep
EOF

cat > /etc/systemd/system/ledpi-sleep.timer <<EOF
[Unit]
Description=Sleep LEDPI every night

[Timer]
OnCalendar=*-*-* ${SLEEP_TIME}:00
Persistent=true
Unit=ledpi-sleep.service

[Install]
WantedBy=timers.target
EOF

cat > /etc/systemd/system/ledpi-wake.service <<EOF
[Unit]
Description=Wake LEDPI display

[Service]
Type=oneshot
ExecStart=/usr/local/bin/ledpi-wake
EOF

cat > /etc/systemd/system/ledpi-wake.timer <<EOF
[Unit]
Description=Wake LEDPI every morning

[Timer]
OnCalendar=*-*-* ${WAKE_TIME}:00
Persistent=true
Unit=ledpi-wake.service

[Install]
WantedBy=timers.target
EOF

chmod 0644 /etc/systemd/system/ledpi-*.service
chmod 0644     /etc/systemd/system/ledpi-weather.timer     /etc/systemd/system/ledpi-sleep.timer     /etc/systemd/system/ledpi-wake.timer

echo
echo "Configuring writable Samba share..."

cp -a /etc/samba/smb.conf \
    "/etc/samba/smb.conf.backup-before-ledpi-$(date +%Y%m%d-%H%M%S)"

python3 - "$TARGET_DIR" "$TARGET_USER" "$TARGET_GROUP" <<'PYTHON'
import re
import sys
from pathlib import Path

target_dir, user, group = sys.argv[1:4]
path = Path("/etc/samba/smb.conf")
text = path.read_text()

text = re.sub(
    r'\n\[LEDPI\][\s\S]*?(?=\n\[[^\]]+\]|\Z)',
    '',
    text,
    flags=re.I,
)

share = f"""

[LEDPI]
    comment = LEDPI Media Folders
    path = {target_dir}
    browseable = yes
    read only = no
    guest ok = yes
    guest only = yes
    force user = {user}
    force group = {group}
    create mask = 0664
    force create mode = 0664
    directory mask = 0775
    force directory mode = 0775
"""

path.write_text(text.rstrip() + share)
PYTHON

testparm -s >/dev/null

systemctl unmask smbd nmbd 2>/dev/null || true
systemctl enable smbd nmbd
systemctl restart smbd nmbd

echo
echo "Configuring Wi-Fi..."

if command -v nmcli >/dev/null 2>&1; then
    read -r -p "Keep the Pi's existing Wi-Fi configuration? [Y/n]: " KEEP_WIFI
    KEEP_WIFI="${KEEP_WIFI:-Y}"

    if [[ ! "$KEEP_WIFI" =~ ^[Yy]$ ]]; then
        read -r -p "Primary Wi-Fi network name: " WIFI_NAME
        read -r -s -p "Primary Wi-Fi password: " WIFI_PASSWORD
        echo

        if [ -n "$WIFI_NAME" ]; then
            nmcli connection delete "LEDPI-WIFI" >/dev/null 2>&1 || true

            nmcli connection add \
                type wifi \
                ifname wlan0 \
                con-name "LEDPI-WIFI" \
                ssid "$WIFI_NAME"

            nmcli connection modify "LEDPI-WIFI" \
                wifi-sec.key-mgmt wpa-psk \
                wifi-sec.psk "$WIFI_PASSWORD" \
                connection.autoconnect yes \
                connection.autoconnect-priority 100

            nmcli connection up "LEDPI-WIFI" || \
                echo "Wi-Fi saved. It may connect after reboot."
        fi
    fi

    read -r -p "Add a fallback Wi-Fi network? [y/N]: " ADD_FALLBACK
    ADD_FALLBACK="${ADD_FALLBACK:-N}"

    if [[ "$ADD_FALLBACK" =~ ^[Yy]$ ]]; then
        read -r -p "Fallback Wi-Fi network name: " FALLBACK_NAME
        read -r -s -p "Fallback Wi-Fi password: " FALLBACK_PASSWORD
        echo

        if [ -n "$FALLBACK_NAME" ]; then
            nmcli connection delete "LEDPI-WIFI-FALLBACK" \
                >/dev/null 2>&1 || true

            nmcli connection add \
                type wifi \
                ifname wlan0 \
                con-name "LEDPI-WIFI-FALLBACK" \
                ssid "$FALLBACK_NAME"

            nmcli connection modify "LEDPI-WIFI-FALLBACK" \
                wifi-sec.key-mgmt wpa-psk \
                wifi-sec.psk "$FALLBACK_PASSWORD" \
                connection.autoconnect yes \
                connection.autoconnect-priority 50
        fi
    fi
else
    echo "WARNING: NetworkManager nmcli was not found."
fi

echo
echo "Reapplying strict ownership and writable permissions..."

chown -R "$TARGET_USER:$TARGET_GROUP" "$TARGET_DIR"

find "$TARGET_DIR" -type d -exec chmod 0775 {} +
find "$TARGET_DIR" -type f -exec chmod 0664 {} +

chmod 0775 \
    "$TARGET_DIR/ledpi_display.py" \
    "$TARGET_DIR/ledpi_queue.py" \
    "$TARGET_DIR/ledpi_web.py" \
    "$TARGET_DIR/weather_fetch.py"

echo
echo "Testing write permissions..."

TEST_FILES=(
    "$TARGET_DIR/inbox/.installer-write-test"
    "$TARGET_DIR/converted/.installer-write-test"
    "$TARGET_DIR/originals/.installer-write-test"
    "$TARGET_DIR/failed/.installer-write-test"
    "$TARGET_DIR/status/.installer-write-test"
)

for TEST_FILE in "${TEST_FILES[@]}"; do
    sudo -u "$TARGET_USER" touch "$TEST_FILE"
    sudo -u "$TARGET_USER" rm -f "$TEST_FILE"
done

echo "Local write tests passed."

echo
echo "Testing Samba configuration..."
testparm -s >/dev/null
echo "Samba configuration passed."

echo
echo "Enabling LEDPI services..."

systemctl daemon-reload

systemctl enable \
    ledpi-display.service \
    ledpi-queue.service \
    ledpi-web.service \
    ledpi-weather.timer \
    ledpi-sleep.timer \
    ledpi-wake.timer

systemctl restart ledpi-queue.service
systemctl restart ledpi-web.service
systemctl restart ledpi-weather.timer
systemctl start ledpi-weather.service || true
systemctl restart ledpi-display.service

sleep 3

echo
echo "Service status:"
systemctl --no-pager --full status \
    ledpi-display.service \
    ledpi-queue.service \
    ledpi-web.service \
    ledpi-weather.timer || true

IP_ADDRESS="$(hostname -I 2>/dev/null | awk '{print $1}')"

echo
echo "=================================================="
echo "          LEDPI INSTALLATION COMPLETED"
echo "=================================================="
echo
echo "Application folder: $TARGET_DIR"
echo "Samba share:        \\\\$NEW_HOSTNAME\\LEDPI"
echo "Web control:        http://${IP_ADDRESS:-$NEW_HOSTNAME}:$WEB_PORT"
echo "Installer log:      $LOG_FILE"
echo
echo "A reboot is recommended:"
echo "sudo reboot"
echo
