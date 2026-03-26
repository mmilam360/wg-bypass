# Setup Guide

## Prerequisites

- **Firefox** 109 or later
- **Python** 3.8 or later
- **WireGuard** installed and configured with a working tunnel
- **Admin/root access** for modifying WireGuard configs and restarting tunnels

## Quick Install

### Windows

1. Double-click `setup-and-test.bat` in the project root
2. The script will install dependencies, configure native messaging, and run a test
3. Follow the on-screen instructions to load the extension in Firefox

### Linux

```bash
chmod +x setup-and-test.sh
./setup-and-test.sh
```

### macOS

```bash
chmod +x setup-and-test.sh
./setup-and-test.sh
```

## Manual Install

### 1. Install Python Dependencies

```bash
pip install dnspython
```

### 2. Configure the Companion

Edit `companion/config.json`:

```json
{
  "wireguard_config": "/etc/wireguard/wg0.conf",
  "tunnel_name": "wg0",
  "cidr_mask": 24,
  "dns_servers": ["1.1.1.1", "8.8.8.8"],
  "refresh_interval_hours": 6
}
```

Set `wireguard_config` to your actual WireGuard config file path.

### 3. Set Up Native Messaging

The companion script communicates with Firefox via Native Messaging. This requires a JSON manifest file in a specific location.

**Linux:** `~/.mozilla/native-messaging-hosts/wg_bypass.json`

**macOS:** `~/Library/Application Support/Mozilla/NativeMessagingHosts/wg_bypass.json`

**Windows:** Registry key at `HKCU\SOFTWARE\Mozilla\NativeMessagingHosts\wg_bypass` pointing to the manifest file.

The manifest must contain:

```json
{
  "name": "wg_bypass",
  "description": "WireGuard Bypass Companion",
  "path": "/absolute/path/to/companion/wg_bypass_companion.py",
  "type": "stdio",
  "allowed_extensions": ["wg-bypass@example.com"]
}
```

The `path` must be an absolute path to the companion script.

### 4. Load the Extension

1. Open Firefox
2. Navigate to `about:debugging#/runtime/this-firefox`
3. Click "Load Temporary Add-on..."
4. Select `extension/manifest.json`

### 5. Test

Run the companion in test mode to verify everything works:

```bash
python3 companion/wg_bypass_companion.py --test
```

## Troubleshooting

### "Companion not found" error in extension

- Verify the native messaging manifest exists in the correct location
- Check that the `path` in the manifest is an absolute path
- Make sure the companion script is executable (`chmod +x` on Linux/macOS)
- Check `companion/wg_bypass.log` for errors

### "Permission denied" errors

- WireGuard config modification requires root/admin access
- On Linux/macOS, the companion may need to run commands with `sudo`
- On Windows, run Firefox as Administrator if needed

### DNS resolution fails

- Check your DNS server settings in `config.json`
- Verify `dnspython` is installed: `python3 -c "import dns.resolver; print('OK')"`
- Check `companion/wg_bypass.log` for detailed error messages

### Extension doesn't appear in Firefox

- Make sure you selected `manifest.json`, not the folder
- Check the Browser Console (Ctrl+Shift+J) for errors
- Verify `manifest.json` has valid JSON syntax
