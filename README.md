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

### 1. Install the Companion Script

**Windows:**
```
Double-click install-windows.bat
```

**Linux:**
```bash
cd companion && chmod +x install-linux.sh && ./install-linux.sh
```

**macOS:**
```bash
cd companion && chmod +x install-macos.sh && ./install-macos.sh
```

### 2. Load the Extension in Firefox

1. Open Firefox and navigate to `about:debugging#/runtime/this-firefox`
2. Click "Load Temporary Add-on..."
3. Select `extension/manifest.json`

### 3. Use It

1. Visit a site you want to bypass (e.g., your bank's website)
2. Click the WG Bypass icon in the toolbar
3. Click "Bypass This Site"
4. Click "Apply Changes"
5. The companion script updates your WireGuard config and restarts the tunnel

## How It Works

1. **Extension popup** shows the current site and lets you add/remove it from the bypass list
2. **Background script** communicates with the companion via Firefox Native Messaging
3. **Companion script** (Python) resolves domains to IPs, computes new `AllowedIPs`, updates the WireGuard config, and restarts the tunnel

See [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md) for technical details.

## Configuration

Edit `companion/config.json`:

| Key | Default | Description |
|-----|---------|-------------|
| `wireguard_config` | `/etc/wireguard/wg0.conf` | Path to your WireGuard config file |
| `tunnel_name` | `wg0` | WireGuard tunnel/interface name |
| `cidr_mask` | `24` | CIDR block size for exclusions (24 = /24) |
| `log_file` | `wg_bypass.log` | Log file path (relative to companion dir) |
| `dns_servers` | `["1.1.1.1", "8.8.8.8"]` | DNS servers for domain resolution |
| `refresh_interval_hours` | `6` | How often to re-resolve IPs (via cron/scheduler) |

## Requirements

- Firefox 109+
- Python 3.8+
- WireGuard installed and configured
- Admin/root privileges (for WireGuard config changes)
- `dnspython` Python package (installed automatically)

## FAQ

**Q: Does this disable the VPN entirely?**
No. Only traffic to the specific bypassed domains goes outside the tunnel. All other traffic remains routed through WireGuard.

**Q: What if a site's IP changes?**
The installers set up a scheduled task (Windows) or cron job (Linux/macOS) to re-resolve IPs every 6 hours. You can also click "Apply Changes" manually.

**Q: Can I use this with multiple WireGuard tunnels?**
Edit `config.json` to point to the correct config file and tunnel name.

**Q: Is this safe?**
The extension only communicates with the local companion script via Native Messaging. No data is sent to external servers. The companion modifies your local WireGuard config only.

## Contributing

See [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md).

## License

MIT License. See [LICENSE](LICENSE).
