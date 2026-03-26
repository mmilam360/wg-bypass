#!/bin/bash
# WG Bypass - Setup and Test Script (Linux/macOS)

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
COMPANION_DIR="$SCRIPT_DIR/companion"

echo "========================================"
echo "WG Bypass - Setup and Test"
echo "========================================"
echo ""

# Step 1: Run installer
echo "Step 1: Running installer..."
echo ""

SYSTEM="$(uname -s)"
case "$SYSTEM" in
    Linux)
        bash "$COMPANION_DIR/install-linux.sh"
        ;;
    Darwin)
        bash "$COMPANION_DIR/install-macos.sh"
        ;;
    *)
        echo "[ERROR] Unsupported system: $SYSTEM"
        exit 1
        ;;
esac

echo ""

# Step 2: Run companion test
echo "Step 2: Running companion test..."
echo ""

if command -v python3 &>/dev/null; then
    python3 "$COMPANION_DIR/wg_bypass_companion.py" --test
else
    python "$COMPANION_DIR/wg_bypass_companion.py" --test
fi

echo ""

# Step 3: Print Firefox instructions
echo "========================================"
echo "Setup complete! To load the extension:"
echo ""
echo "  1. Open Firefox"
echo "  2. Go to: about:debugging#/runtime/this-firefox"
echo "  3. Click 'Load Temporary Add-on...'"
echo "  4. Navigate to: $SCRIPT_DIR/extension/"
echo "  5. Select manifest.json"
echo ""
echo "The WG Bypass icon will appear in your toolbar."
echo "========================================"
