#!/usr/bin/env bash
# WG Bypass Setup — Linux TUI Installer
# Uses whiptail (or dialog as fallback) for a terminal-based setup wizard.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
COMPANION_DIR="$SCRIPT_DIR/companion"
COMPANION_SCRIPT="$COMPANION_DIR/wg_bypass_companion.py"
CONFIG_FILE="$COMPANION_DIR/config.json"
EXTENSION_DIR="$SCRIPT_DIR/extension"
NATIVE_HOST_NAME="wg_bypass"
EXTENSION_ID="wg-bypass@example.com"
MANIFEST_DIR="$HOME/.mozilla/native-messaging-hosts"

# --- UI Backend ---

TUI=""
if command -v whiptail &>/dev/null; then
    TUI="whiptail"
elif command -v dialog &>/dev/null; then
    TUI="dialog"
else
    echo "ERROR: whiptail or dialog is required. Install with:"
    echo "  sudo apt install whiptail   # Debian/Ubuntu"
    echo "  sudo dnf install newt       # Fedora"
    exit 1
fi

# Screen dimensions
ROWS=20
COLS=64

msg_box() {
    $TUI --title "$1" --msgbox "$2" $ROWS $COLS
}

yes_no() {
    $TUI --title "$1" --yesno "$2" $ROWS $COLS
    return $?
}

input_box() {
    local title="$1" prompt="$2" default="${3:-}"
    $TUI --title "$title" --inputbox "$prompt" $ROWS $COLS "$default" 3>&1 1>&2 2>&3
}

menu_box() {
    local title="$1" prompt="$2"
    shift 2
    $TUI --title "$title" --menu "$prompt" $ROWS $COLS 6 "$@" 3>&1 1>&2 2>&3
}

gauge_box() {
    local title="$1" pct="$2"
    echo "$pct" | $TUI --title "$title" --gauge " " 8 $COLS "$pct"
}

info_box() {
    $TUI --title "$1" --infobox "$2" $ROWS $COLS
}

# --- Detection ---

detect_wireguard() {
    local wg_path=""

    # Check common locations
    for candidate in /usr/bin/wg /usr/local/bin/wg; do
        if [ -x "$candidate" ]; then
            wg_path="$candidate"
            break
        fi
    done

    # Check PATH
    if [ -z "$wg_path" ]; then
        wg_path="$(command -v wg 2>/dev/null || true)"
    fi

    echo "$wg_path"
}

list_tunnels() {
    local tunnels=()

    # Check /etc/wireguard for .conf files
    if [ -d /etc/wireguard ]; then
        for conf in /etc/wireguard/*.conf; do
            [ -f "$conf" ] || continue
            local name
            name="$(basename "$conf" .conf)"
            tunnels+=("$name")
        done
    fi

    # Check active interfaces via wg show
    if command -v wg &>/dev/null; then
        while IFS= read -r iface; do
            [ -z "$iface" ] && continue
            local found=0
            for t in "${tunnels[@]+"${tunnels[@]}"}"; do
                [ "$t" = "$iface" ] && found=1 && break
            done
            [ "$found" -eq 0 ] && tunnels+=("$iface")
        done < <(sudo wg show interfaces 2>/dev/null | tr ' ' '\n')
    fi

    if [ ${#tunnels[@]} -eq 0 ]; then
        echo "wg0"
    else
        printf '%s\n' "${tunnels[@]}"
    fi
}

find_config_path() {
    local tunnel="$1"
    local conf="/etc/wireguard/${tunnel}.conf"
    if [ -f "$conf" ]; then
        echo "$conf"
    else
        echo "/etc/wireguard/${tunnel}.conf"
    fi
}

# --- Screens ---

screen_welcome() {
    msg_box "WG Bypass Setup" \
"Welcome to the WG Bypass Setup Wizard.

This will:
  • Detect your WireGuard installation
  • Install Python dependencies
  • Register the companion with Firefox
  • Set up automatic IP refresh (cron)

Press OK to continue."
}

screen_detect() {
    local wg_path
    wg_path="$(detect_wireguard)"

    if [ -n "$wg_path" ]; then
        WG_EXE="$wg_path"
        msg_box "WireGuard Detected" \
"WireGuard found at:
  $wg_path

The wizard will use this installation."
    else
        if yes_no "WireGuard Not Found" \
"WireGuard was not detected on this system.

Install it with:
  sudo apt install wireguard    # Debian/Ubuntu
  sudo dnf install wireguard    # Fedora
  sudo pacman -S wireguard      # Arch

Continue anyway?"; then
            WG_EXE="wg"
        else
            echo "Setup cancelled."
            exit 0
        fi
    fi
}

screen_tunnel() {
    local tunnels_raw
    tunnels_raw="$(list_tunnels)"

    local menu_items=()
    local first=""
    while IFS= read -r t; do
        [ -z "$t" ] && continue
        [ -z "$first" ] && first="$t"
        local status="inactive"
        if command -v wg &>/dev/null; then
            if sudo wg show "$t" &>/dev/null 2>&1; then
                status="active"
            fi
        fi
        menu_items+=("$t" "$status")
    done <<< "$tunnels_raw"

    if [ ${#menu_items[@]} -eq 0 ]; then
        menu_items=("wg0" "default")
    fi

    TUNNEL_NAME="$(menu_box "Select Tunnel" "Choose the WireGuard tunnel to manage:" "${menu_items[@]}")" || TUNNEL_NAME="$first"

    CONFIG_PATH="$(find_config_path "$TUNNEL_NAME")"
    CONFIG_PATH="$(input_box "Config Path" "WireGuard config file path:" "$CONFIG_PATH")" || true
}

screen_install() {
    local step=0
    local total=5
    local errors=""

    # Step 1: Check Python
    info_box "Installing" "Checking Python..."
    sleep 0.3
    if python3 --version &>/dev/null; then
        PY_VERSION="$(python3 --version 2>&1)"
        step=$((step + 1))
    else
        errors="${errors}\n• Python 3 not found"
    fi

    # Step 2: Install dependencies
    info_box "Installing" "Installing dependencies..."
    if python3 -m pip install --quiet dnspython\>=2.3.0 2>/dev/null; then
        step=$((step + 1))
    elif pip3 install --quiet dnspython\>=2.3.0 2>/dev/null; then
        step=$((step + 1))
    else
        errors="${errors}\n• Failed to install dnspython"
    fi

    # Step 3: Make companion executable
    info_box "Installing" "Configuring companion..."
    chmod +x "$COMPANION_SCRIPT" 2>/dev/null || true
    step=$((step + 1))

    # Step 4: Write config
    info_box "Installing" "Writing configuration..."
    cat > "$CONFIG_FILE" << CONF
{
  "wireguard_config": "${CONFIG_PATH:-/etc/wireguard/wg0.conf}",
  "tunnel_name": "${TUNNEL_NAME:-wg0}",
  "cidr_mask": 24,
  "dns_servers": ["1.1.1.1", "8.8.8.8"],
  "refresh_interval_hours": 6
}
CONF
    step=$((step + 1))

    # Step 5: Register native messaging host
    info_box "Installing" "Registering with Firefox..."
    mkdir -p "$MANIFEST_DIR"
    cat > "$MANIFEST_DIR/wg_bypass.json" << MANIFEST
{
  "name": "$NATIVE_HOST_NAME",
  "description": "WG Bypass companion script",
  "path": "$COMPANION_SCRIPT",
  "type": "stdio",
  "allowed_extensions": ["$EXTENSION_ID"]
}
MANIFEST
    step=$((step + 1))

    # Step 6: Setup cron
    info_box "Installing" "Setting up cron job..."
    local cron_line="0 */6 * * * $(command -v python3) $COMPANION_SCRIPT --refresh"
    (crontab -l 2>/dev/null | grep -v "wg_bypass_companion" ; echo "$cron_line") | crontab - 2>/dev/null || true

    if [ -n "$errors" ]; then
        msg_box "Install Warnings" "Completed with warnings:$errors"
    fi
}

screen_done() {
    msg_box "Setup Complete" \
"WG Bypass has been configured successfully.

To load the Firefox extension:

  1. Open Firefox
  2. Go to  about:debugging#/runtime/this-firefox
  3. Click \"Load Temporary Add-on...\"
  4. Select  extension/manifest.json

To test the companion:
  python3 $COMPANION_SCRIPT --test"

    # Offer to run test
    if yes_no "Test" "Run companion test now?"; then
        local output
        output="$(python3 "$COMPANION_SCRIPT" --test 2>&1)" || true
        msg_box "Test Results" "$output"
    fi
}

# --- Main ---

main() {
    screen_welcome
    screen_detect
    screen_tunnel
    screen_install
    screen_done

    echo ""
    echo "Setup complete. Load the extension in Firefox to get started."
    echo ""
}

main "$@"
