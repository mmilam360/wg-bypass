# WireGuard Bypass Manager

A Firefox browser extension + local companion server that lets you bypass your self-hosted WireGuard VPN for specific websites that block datacenter IPs.

## The Problem

When routing all traffic through a WireGuard VPN (`AllowedIPs = 0.0.0.0/0`), some websites block access because they detect datacenter IP ranges. Banks, streaming services, and other sites may refuse connections or trigger CAPTCHAs.

## The Solution

WG Bypass Manager lets you click a button in Firefox to exclude specific domains from your VPN tunnel. It:

1. Resolves the domain's IP addresses
2. Calculates the WireGuard `AllowedIPs` that route everything *except* those IPs through the tunnel
3. Updates your WireGuard config and restarts the tunnel

Traffic to bypassed sites goes through your regular ISP connection while everything else stays protected by the VPN.

## Installation

### Step 1: Run the installer
Double-click `install-windows.bat` (run as Administrator)
This starts the companion server and sets it to auto-start on login.

### Step 2: Load the Firefox extension
1. Open Firefox → `about:debugging#/runtime/this-firefox`
2. Click "Load Temporary Add-on..."
3. Select `extension/manifest.json`

### Step 3: Done!
Click the WG Bypass icon on any blocked site → "Bypass This Site" → "Apply Changes"

**To verify the companion is running:** Open http://localhost:8765/status in your browser.
If you see JSON, it's working.

**If the extension shows "Companion not running":**
Double-click `start-companion.bat` to start it manually.

### Linux / macOS

```bash
cd companion && python3 wg_bypass_server.py &
```

### Use It

1. Visit a site you want to bypass (e.g., your bank's website)
2. Click the WG Bypass icon in the toolbar
3. Click **Bypass This Site**
4. Click **Apply Changes**
5. The companion server updates your WireGuard config and restarts the tunnel

## How It Works

1. **Extension popup** shows the current site and lets you add/remove it from the bypass list
2. **Popup** communicates with the companion via HTTP (`localhost:8765`)
3. **Companion server** (Python) resolves domains to IPs, computes new `AllowedIPs`, updates the WireGuard config, and restarts the tunnel

See [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md) for technical details.

## Configuration

The companion reads `companion/config.json`. Edit it manually or use the extension's Settings panel:

| Key | Default | Description |
|-----|---------|-------------|
| `wireguard_config` | `""` | Path to your WireGuard config file |
| `tunnel_name` | `wg0` | WireGuard tunnel/interface name |
| `cidr_mask` | `24` | CIDR block size for exclusions (24 = /24) |
| `dns_servers` | `["1.1.1.1", "8.8.8.8"]` | DNS servers for domain resolution |
| `refresh_interval_hours` | `6` | How often to re-resolve IPs |

## Requirements

- Firefox 109+
- Python 3.8+
- WireGuard installed and configured
- Admin/root privileges (for WireGuard config changes)

## Project Structure

```
wg-bypass/
├── install-windows.bat              # Windows installer (Task Scheduler)
├── start-companion.bat              # Manual server start
├── extension/
│   ├── manifest.json
│   ├── popup.html / popup.css / popup.js
│   ├── utils/domain-utils.js
│   └── icons/
├── companion/
│   ├── wg_bypass_server.py          # HTTP server (localhost:8765)
│   └── config.json
└── docs/
```

## FAQ

**Q: Does this disable the VPN entirely?**
No. Only traffic to the specific bypassed domains goes outside the tunnel. All other traffic remains routed through WireGuard.

**Q: What if a site's IP changes?**
Click "Apply Changes" to re-resolve IPs.

**Q: Can I use this with multiple WireGuard tunnels?**
Set the tunnel name in the extension's Settings panel or edit `config.json`.

**Q: Is this safe?**
The companion server only listens on `127.0.0.1` (localhost). No data is sent to external servers. The extension communicates only with the local server.

## License

MIT License. See [LICENSE](LICENSE).
