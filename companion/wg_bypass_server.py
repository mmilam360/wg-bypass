#!/usr/bin/env python3
"""
WG Bypass Companion Server
Runs on localhost:8765, accepts requests from the Firefox extension.
"""
import http.server
import json
import logging
import os
import platform
import socket
import socketserver
import subprocess
import sys
from ipaddress import IPv4Address, IPv4Network, summarize_address_range
from pathlib import Path

PORT = 8765
SCRIPT_DIR = Path(__file__).resolve().parent
CONFIG_FILE = SCRIPT_DIR / "config.json"
LOG_FILE = SCRIPT_DIR / "wg_bypass.log"

logging.basicConfig(
    handlers=[logging.FileHandler(LOG_FILE), logging.StreamHandler()],
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger("wg_bypass")

def load_config():
    defaults = {
        "wireguard_config": "",
        "tunnel_name": "wg0",
        "cidr_mask": 24,
        "dns_servers": ["1.1.1.1", "8.8.8.8"],
        "refresh_interval_hours": 6,
    }
    try:
        with open(CONFIG_FILE) as f:
            defaults.update(json.load(f))
    except Exception:
        pass
    return defaults

def resolve_domain(domain):
    try:
        results = socket.getaddrinfo(domain, None, socket.AF_INET)
        return list(set(r[4][0] for r in results))
    except Exception:
        return []

def get_cidr(ip, mask=24):
    try:
        network = IPv4Network(f"{ip}/{mask}", strict=False)
        return network
    except Exception:
        return IPv4Network(f"{ip}/32")

def compute_allowed_ips(excluded_cidrs):
    full = IPv4Network("0.0.0.0/0")
    remaining = [full]
    for excl in excluded_cidrs:
        new_remaining = []
        for net in remaining:
            if net.overlaps(excl):
                new_remaining.extend(net.address_exclude(excl))
            else:
                new_remaining.append(net)
        remaining = new_remaining
    return sorted(set(remaining), key=lambda n: (n.network_address, n.prefixlen))

def update_wireguard_config(config_path, allowed_ips):
    path = Path(config_path)
    if not path.is_file():
        raise FileNotFoundError(f"Config not found: {config_path}")
    content = path.read_text()
    # Make backup
    path.with_suffix(".conf.bak").write_text(content)
    # Replace AllowedIPs line in [Peer] section
    lines = content.splitlines()
    new_lines = []
    in_peer = False
    replaced = False
    allowed_str = ", ".join(str(n) for n in allowed_ips)
    for line in lines:
        if line.strip() == "[Peer]":
            in_peer = True
        if in_peer and line.strip().startswith("AllowedIPs"):
            new_lines.append(f"AllowedIPs = {allowed_str}")
            replaced = True
            in_peer = False
        else:
            new_lines.append(line)
    if not replaced:
        new_lines.append(f"AllowedIPs = {allowed_str}")
    path.write_text("\n".join(new_lines))
    return allowed_str

def restart_wireguard(tunnel_name, config_path, wg_exe=""):
    system = platform.system().lower()
    try:
        if system in ("linux", "darwin"):
            subprocess.run(["sudo", "wg-quick", "down", tunnel_name], capture_output=True, timeout=15)
            result = subprocess.run(["sudo", "wg-quick", "up", tunnel_name], capture_output=True, text=True, timeout=15)
            if result.returncode != 0:
                raise RuntimeError(result.stderr)
        elif system == "windows":
            if not wg_exe or not Path(wg_exe).is_file():
                wg_exe = r"C:\Program Files\WireGuard\wireguard.exe"
            if not Path(wg_exe).is_file():
                raise RuntimeError(f"WireGuard not found at {wg_exe}")

            # Write an elevated restart script and run it via ShellExecute runas
            restart_script = Path(os.environ.get("TEMP", "C:\\Temp")) / "wg_restart.bat"
            restart_script.write_text(
                f'@echo off\n'
                f'"{wg_exe}" /uninstalltunnelservice "{tunnel_name}"\n'
                f'timeout /t 2 >nul\n'
                f'"{wg_exe}" /installtunnelservice "{config_path}"\n'
            )

            import ctypes
            ret = ctypes.windll.shell32.ShellExecuteW(
                None, "runas", "cmd.exe",
                f'/c "{restart_script}"',
                None, 0  # SW_HIDE
            )
            if ret <= 32:
                raise RuntimeError(f"ShellExecute failed with code {ret}")

    except Exception as e:
        raise RuntimeError(f"Restart failed: {e}")

class BypassHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        logger.info(format % args)

    def send_json(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", len(body))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        if self.path == "/status":
            config = load_config()
            self.send_json({
                "running": True,
                "tunnel_name": config.get("tunnel_name", ""),
                "wireguard_config": config.get("wireguard_config", ""),
                "version": "3.0.0"
            })
        elif self.path == "/config":
            self.send_json(load_config())
        else:
            self.send_json({"error": "Not found"}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)
        try:
            data = json.loads(body)
        except Exception:
            self.send_json({"error": "Invalid JSON"}, 400)
            return

        if self.path == "/bypass":
            self.handle_bypass(data)
        elif self.path == "/config":
            self.handle_save_config(data)
        else:
            self.send_json({"error": "Not found"}, 404)

    def handle_bypass(self, data):
        config = load_config()
        domains = data.get("domains", [])
        if not domains:
            self.send_json({"success": True, "message": "No domains to bypass"})
            return

        excluded_cidrs = set()
        resolution = {}
        mask = config.get("cidr_mask", 24)

        for domain in domains:
            ips = resolve_domain(domain)
            resolution[domain] = ips
            for ip in ips:
                excluded_cidrs.add(get_cidr(ip, mask))

        allowed_ips = compute_allowed_ips(list(excluded_cidrs))
        config_path = config.get("wireguard_config", "")
        warning = None

        if config_path:
            try:
                update_wireguard_config(config_path, allowed_ips)
            except Exception as e:
                self.send_json({"success": False, "error": f"Failed to update config: {e}"})
                return
            try:
                restart_wireguard(config.get("tunnel_name", "wg0"), config_path, config.get("wireguard_exe", ""))
            except Exception as e:
                warning = str(e)
        else:
            warning = "No WireGuard config path set. Config not updated."

        result = {
            "success": True,
            "message": f"Bypassed {len(domains)} domain(s), {len(excluded_cidrs)} CIDR blocks excluded.",
            "allowed_ips_count": len(allowed_ips),
            "resolution": resolution,
        }
        if warning:
            result["warning"] = warning
        self.send_json(result)

    def handle_save_config(self, data):
        try:
            existing = load_config()
            existing.update(data)
            with open(CONFIG_FILE, "w") as f:
                json.dump(existing, f, indent=2)
            self.send_json({"success": True})
        except Exception as e:
            self.send_json({"success": False, "error": str(e)})

def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--test":
        config = load_config()
        print(f"Config: {config}")
        ips = resolve_domain("google.com")
        print(f"google.com IPs: {ips}")
        cidrs = [get_cidr(ip) for ip in ips[:2]]
        allowed = compute_allowed_ips(cidrs)
        print(f"AllowedIPs count: {len(allowed)}")
        print("Test passed!")
        return

    logger.info("Starting WG Bypass server on localhost:%d", PORT)
    try:
        with socketserver.TCPServer(("127.0.0.1", PORT), BypassHandler) as httpd:
            httpd.allow_reuse_address = True
            logger.info("Server ready. Press Ctrl+C to stop.")
            httpd.serve_forever()
    except OSError as e:
        logger.error("Could not start server: %s", e)
        sys.exit(1)

if __name__ == "__main__":
    main()
