#!/bin/bash
# WireGuard Bypass Companion - Linux Installer

set -e

echo "========================================"
echo "WG Bypass Companion - Linux Installer"
echo "========================================"
echo ""

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
COMPANION="$SCRIPT_DIR/wg_bypass_companion.py"
MANIFEST_DIR="$HOME/.mozilla/native-messaging-hosts"
MANIFEST_FILE="$MANIFEST_DIR/wg_bypass.json"

# Check Python
if command -v python3 &>/dev/null; then
    PYTHON="python3"
    echo "[OK] Python3 found: $(python3 --version)"
elif command -v python &>/dev/null; then
    PYTHON="python"
    echo "[OK] Python found: $(python --version)"
else
    echo "[ERROR] Python 3 is not installed."
    echo "Install it with: sudo apt install python3 python3-pip"
    exit 1
fi

# Install dnspython
echo ""
echo "Installing dnspython..."
$PYTHON -m pip install --user dnspython 2>/dev/null || pip3 install --user dnspython 2>/dev/null || {
    echo "[WARNING] Could not install dnspython via pip."
    echo "Try: sudo apt install python3-dnspython"
    echo "Or:  pip3 install dnspython"
}

# Make companion executable
chmod +x "$COMPANION"
echo "[OK] Made companion script executable"

# Create native messaging manifest directory
mkdir -p "$MANIFEST_DIR"

# Generate native messaging manifest with absolute path
cat > "$MANIFEST_FILE" <<MANIFEST
{
  "name": "wg_bypass",
  "description": "WireGuard Bypass Companion",
  "path": "$COMPANION",
  "type": "stdio",
  "allowed_extensions": ["wg-bypass@example.com"]
}
MANIFEST

echo "[OK] Native messaging manifest created: $MANIFEST_FILE"

# Add crontab entry for periodic IP refresh (every 6 hours)
CRON_CMD="0 */6 * * * cd $SCRIPT_DIR && $PYTHON $COMPANION --refresh 2>&1 >> $SCRIPT_DIR/wg_bypass_cron.log"
CRON_COMMENT="# WG Bypass - periodic IP refresh"

# Check if cron entry already exists
if crontab -l 2>/dev/null | grep -q "wg_bypass_companion"; then
    echo "[OK] Crontab entry already exists"
else
    (crontab -l 2>/dev/null; echo "$CRON_COMMENT"; echo "$CRON_CMD") | crontab -
    echo "[OK] Crontab entry added (every 6 hours)"
fi

echo ""
echo "========================================"
echo "Installation complete!"
echo ""
echo "Next steps:"
echo "  1. Edit config.json to set your WireGuard config path"
echo "  2. Load the extension in Firefox:"
echo "     - Go to about:debugging#/runtime/this-firefox"
echo "     - Click 'Load Temporary Add-on...'"
echo "     - Select extension/manifest.json"
echo "  3. Test: $PYTHON $COMPANION --test"
echo "========================================"
