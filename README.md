# WireGuard Bypass Manager

A Firefox browser extension + local companion script that lets you bypass your self-hosted WireGuard VPN for specific websites that block datacenter IPs.

## The Problem

When routing all traffic through a WireGuard VPN (`AllowedIPs = 0.0.0.0/0`), some websites block access because they detect datacenter IP ranges. Banks, streaming services, and other sites may refuse connections or trigger CAPTCHAs.

## The Solution

WG Bypass Manager lets you click a button in Firefox to exclude specific domains from your VPN tunnel. It:

1. Resolves the domain's IP addresses
2. Calculates the WireGuard `AllowedIPs` that route everything *except* those IPs through the tunnel
3. Updates your WireGuard config and restarts the tunnel

Traffic to bypassed sites goes through your regular ISP connection while everything else stays protected by the VPN.

## Quick Start

### Windows — GUI Wizard

Double-click `installer-windows.vbs` to launch the setup wizard (no terminal window).

Or from a terminal:
```
python installer-windows.py
```

The wizard will:
- Auto-detect your WireGuard installation
- Let you select a tunnel from a dropdown
- Install dependencies, register with Firefox, and create a scheduled refresh task
- No manual config editing needed

<!-- Screenshot: wizard welcome screen -->
<!-- Screenshot: tunnel selection -->

### Linux — Terminal Installer

```bash
chmod +x installer-linux.sh && ./installer-linux.sh
```

Uses whiptail for a guided TUI experience with auto-detection.

### macOS

```bash
cd companion && chmod +x install-macos.sh && ./install-macos.sh
```

### Load the Extension in Firefox

1. Open Firefox and navigate to `about:debugging#/runtime/this-firefox`
2. Click "Load Temporary Add-on..."
3. Select `extension/manifest.json`
4. The WG Bypass icon appears in your toolbar

### Use It

1. Visit a site you want to bypass (e.g., your bank's website)
2. Click the WG Bypass icon in the toolbar
3. Click **Bypass This Site**
4. Click **Apply Changes**
5. The companion script updates your WireGuard config and restarts the tunnel

<!-- Screenshot: extension popup with bypassed domains -->

## How It Works

1. **Extension popup** shows the current site and lets you add/remove it from the bypass list
2. **Background script** communicates with the companion via Firefox Native Messaging
3. **Companion script** (Python) resolves domains to IPs, computes new `AllowedIPs`, updates the WireGuard config, and restarts the tunnel
4. **Scheduled task** re-resolves IPs every 6 hours to handle DNS changes

See [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md) for technical details.

## Companion CLI

The companion script supports several modes:

```bash
# Interactive setup — auto-detects WireGuard and writes config.json
python companion/wg_bypass_companion.py --setup

# Test mode — validates DNS, CIDR computation, config paths
python companion/wg_bypass_companion.py --test

# Refresh — re-resolves saved domains and updates WireGuard (used by cron/scheduler)
python companion/wg_bypass_companion.py --refresh

# Detection only — outputs JSON with found WireGuard info
python companion/wg_bypass_companion.py --detect
```

## Configuration

The installer writes `companion/config.json` automatically. You can also edit it manually:

| Key | Default | Description |
|-----|---------|-------------|
| `wireguard_config` | `/etc/wireguard/wg0.conf` | Path to your WireGuard config file |
| `tunnel_name` | `wg0` | WireGuard tunnel/interface name |
| `cidr_mask` | `24` | CIDR block size for exclusions (24 = /24) |
| `dns_servers` | `["1.1.1.1", "8.8.8.8"]` | DNS servers for domain resolution |
| `refresh_interval_hours` | `6` | How often to re-resolve IPs (via cron/scheduler) |

## Requirements

- Firefox 109+
- Python 3.8+
- WireGuard installed and configured
- Admin/root privileges (for WireGuard config changes)
- `dnspython` Python package (installed automatically by the wizard)

## Project Structure

```
wg-bypass/
├── installer-windows.py          # GUI setup wizard (tkinter)
├── installer-linux.sh            # TUI setup wizard (whiptail)
├── extension/
│   ├── manifest.json
│   ├── popup.html / popup.css / popup.js
│   ├── background.js
│   ├── utils/domain-utils.js
│   └── icons/
├── companion/
│   ├── wg_bypass_companion.py    # Companion script
│   ├── config.json
│   ├── requirements.txt
│   └── install-*.sh / .bat       # Legacy platform installers
└── docs/
```

## FAQ

**Q: Does this disable the VPN entirely?**
No. Only traffic to the specific bypassed domains goes outside the tunnel. All other traffic remains routed through WireGuard.

**Q: What if a site's IP changes?**
The installer sets up a scheduled task (Windows) or cron job (Linux/macOS) to re-resolve IPs every 6 hours. You can also click "Apply Changes" manually.

**Q: Can I use this with multiple WireGuard tunnels?**
Set the tunnel name in the extension's Settings panel or edit `config.json`.

**Q: Is this safe?**
The extension only communicates with the local companion script via Native Messaging. No data is sent to external servers. The companion modifies your local WireGuard config only.

**Q: The companion can't connect — what do I check?**
Run `python companion/wg_bypass_companion.py --test` to verify the setup. Check that the native messaging manifest is in the correct location for your OS.

## Contributing

See [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md).

## License

MIT License. See [LICENSE](LICENSE).
