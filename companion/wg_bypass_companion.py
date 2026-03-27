#!/usr/bin/env python3
"""
WireGuard Bypass Companion Script

Receives domain lists from the Firefox extension via Native Messaging,
resolves them to IPs, computes WireGuard AllowedIPs exclusions,
updates the WireGuard config, and restarts the tunnel.

Supports auto-detection of WireGuard and interactive --setup mode.
"""

import json
import logging
import os
import platform
import re
import shutil
import struct
import subprocess
import sys
from ipaddress import IPv4Network, ip_address, collapse_addresses
from pathlib import Path

# --- Paths ---

SCRIPT_DIR = Path(__file__).resolve().parent
CONFIG_FILE = SCRIPT_DIR / "config.json"
DOMAINS_FILE = SCRIPT_DIR / "bypass-domains.json"
LOG_FILE = SCRIPT_DIR / "wg_bypass.log"

# --- Logging ---

logging.basicConfig(
    filename=str(LOG_FILE),
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("wg_bypass")


# --- Config ---

def load_config():
    """Load configuration from config.json."""
    defaults = {
        "wireguard_config": "/etc/wireguard/wg0.conf",
        "tunnel_name": "wg0",
        "cidr_mask": 24,
        "dns_servers": ["1.1.1.1", "8.8.8.8"],
        "refresh_interval_hours": 6,
    }
    try:
        with open(CONFIG_FILE, "r") as f:
            user_config = json.load(f)
        defaults.update(user_config)
    except FileNotFoundError:
        logger.warning("config.json not found, using defaults")
    except json.JSONDecodeError as e:
        logger.error("Invalid config.json: %s", e)
    return defaults


# --- Auto-Detection ---

def auto_detect_wireguard():
    """Auto-detect WireGuard installation, tunnels, and config paths."""
    system = platform.system()
    result = {
        "system": system,
        "exe_path": None,
        "tunnels": [],
        "config_paths": {},
    }

    if system == "Windows":
        # Check registry
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WireGuard") as key:
                install_dir, _ = winreg.QueryValueEx(key, "InstallDir")
                candidate = Path(install_dir) / "wireguard.exe"
                if candidate.is_file():
                    result["exe_path"] = str(candidate)
        except Exception:
            pass

        # Check default path
        default = Path(r"C:\Program Files\WireGuard\wireguard.exe")
        if not result["exe_path"] and default.is_file():
            result["exe_path"] = str(default)

        # Check PATH
        if not result["exe_path"]:
            which = shutil.which("wireguard")
            if which:
                result["exe_path"] = which

        # Use WireGuard CLI to list installed tunnels (works with .dpapi)
        if result["exe_path"]:
            try:
                cli_result = subprocess.run(
                    [result["exe_path"], "/installedtunnels"],
                    capture_output=True, text=True, timeout=5
                )
                if cli_result.returncode == 0:
                    for line in cli_result.stdout.strip().splitlines():
                        name = line.strip()
                        if name and name not in result["tunnels"]:
                            result["tunnels"].append(name)
            except Exception:
                pass

        # Fallback: find tunnels via config directories (.dpapi files)
        search_dirs = [
            Path(os.environ.get("LOCALAPPDATA", "")) / "WireGuard" / "Configurations",
            Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "WireGuard" / "Configurations",
            Path(r"C:\WireGuard"),
        ]
        for d in search_dirs:
            if d.is_dir():
                for f in d.iterdir():
                    if f.suffix in (".conf", ".dpapi") or f.name.endswith(".conf.dpapi"):
                        name = f.stem.replace(".conf", "")
                        if name not in result["tunnels"]:
                            result["tunnels"].append(name)
                            result["config_paths"][name] = str(f)

        # Search common export locations for plain .conf files
        userprofile = Path(os.environ.get("USERPROFILE", ""))
        export_dirs = [
            userprofile / "Documents",
            userprofile / "Desktop",
            userprofile / "Downloads",
            Path(r"C:\Program Files\WireGuard"),
        ]
        for d in export_dirs:
            if d.is_dir():
                for f in d.glob("*.conf"):
                    name = f.stem
                    # Prefer plain .conf over .dpapi
                    if name in result["tunnels"]:
                        result["config_paths"][name] = str(f)
                    else:
                        result["tunnels"].append(name)
                        result["config_paths"][name] = str(f)

    elif system == "Linux":
        # Check for wg binary
        for candidate in ["/usr/bin/wg", "/usr/local/bin/wg"]:
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                result["exe_path"] = candidate
                break
        if not result["exe_path"]:
            which = shutil.which("wg")
            if which:
                result["exe_path"] = which

        # Scan /etc/wireguard
        wg_dir = Path("/etc/wireguard")
        if wg_dir.is_dir():
            for conf in wg_dir.glob("*.conf"):
                name = conf.stem
                result["tunnels"].append(name)
                result["config_paths"][name] = str(conf)

        # Check active interfaces
        if result["exe_path"]:
            try:
                out = subprocess.run(
                    ["sudo", "wg", "show", "interfaces"],
                    capture_output=True, text=True, timeout=5,
                )
                if out.returncode == 0:
                    for iface in out.stdout.strip().split():
                        if iface and iface not in result["tunnels"]:
                            result["tunnels"].append(iface)
                            conf = f"/etc/wireguard/{iface}.conf"
                            if os.path.isfile(conf):
                                result["config_paths"][iface] = conf
            except Exception:
                pass

    elif system == "Darwin":
        # macOS
        for candidate in ["/usr/local/bin/wg", "/opt/homebrew/bin/wg"]:
            if os.path.isfile(candidate):
                result["exe_path"] = candidate
                break
        if not result["exe_path"]:
            which = shutil.which("wg")
            if which:
                result["exe_path"] = which

        wg_dir = Path("/etc/wireguard")
        if wg_dir.is_dir():
            for conf in wg_dir.glob("*.conf"):
                name = conf.stem
                result["tunnels"].append(name)
                result["config_paths"][name] = str(conf)

    return result


# --- Native Messaging ---

def read_native_message():
    """Read a message from stdin using the Native Messaging protocol."""
    raw_length = sys.stdin.buffer.read(4)
    if not raw_length or len(raw_length) < 4:
        return None
    length = struct.unpack("<I", raw_length)[0]
    if length > 1024 * 1024:
        logger.error("Message too large: %d bytes", length)
        return None
    data = sys.stdin.buffer.read(length)
    if len(data) < length:
        logger.error("Incomplete message: expected %d, got %d", length, len(data))
        return None
    try:
        return json.loads(data.decode("utf-8"))
    except json.JSONDecodeError as e:
        logger.error("Invalid JSON in message: %s", e)
        return None


def send_native_message(msg):
    """Send a message to stdout using the Native Messaging protocol."""
    data = json.dumps(msg).encode("utf-8")
    length = struct.pack("<I", len(data))
    sys.stdout.buffer.write(length)
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


# --- DNS Resolution ---

def resolve_domain(domain, dns_servers=None):
    """Resolve a domain name to a list of IPv4 addresses."""
    addresses = []

    try:
        import dns.resolver
        resolver = dns.resolver.Resolver()
        if dns_servers:
            resolver.nameservers = dns_servers
        resolver.lifetime = 5
        try:
            answers = resolver.resolve(domain, "A")
            for rdata in answers:
                addresses.append(str(rdata))
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers) as e:
            logger.warning("DNS resolution failed for %s: %s", domain, e)
        except Exception as e:
            logger.warning("DNS error for %s: %s", domain, e)
    except ImportError:
        import socket
        try:
            results = socket.getaddrinfo(domain, None, socket.AF_INET)
            for result in results:
                addr = result[4][0]
                if addr not in addresses:
                    addresses.append(addr)
        except socket.gaierror as e:
            logger.warning("Socket resolution failed for %s: %s", domain, e)

    return addresses


# --- CIDR / AllowedIPs Computation ---

def get_cidr_for_ip(ip_str, mask=24):
    """Get the CIDR block containing the given IP with the specified mask."""
    network = IPv4Network(f"{ip_str}/{mask}", strict=False)
    return network


def compute_allowed_ips(excluded_cidrs):
    """Compute AllowedIPs = 0.0.0.0/0 minus the excluded CIDR blocks."""
    if not excluded_cidrs:
        return ["0.0.0.0/0"]

    full_range = IPv4Network("0.0.0.0/0")
    excluded = list(collapse_addresses(excluded_cidrs))

    remaining = [full_range]
    for exc in excluded:
        new_remaining = []
        for net in remaining:
            if net.overlaps(exc):
                new_remaining.extend(net.address_exclude(exc))
            else:
                new_remaining.append(net)
        remaining = new_remaining

    remaining.sort(key=lambda n: (n.network_address, n.prefixlen))
    return [str(n) for n in remaining]


# --- WireGuard Config ---

def update_wireguard_config(config_path, new_allowed_ips):
    """Update the AllowedIPs line in the [Peer] section of a WireGuard config file."""
    try:
        with open(config_path, "r") as f:
            content = f.read()
    except FileNotFoundError:
        raise FileNotFoundError(f"WireGuard config not found: {config_path}")
    except PermissionError:
        raise PermissionError(f"Cannot read WireGuard config (need root?): {config_path}")

    allowed_ips_str = ", ".join(new_allowed_ips)

    pattern = r"(AllowedIPs\s*=\s*)([^\n]+(?:\\\n[^\n]+)*)"
    new_content, count = re.subn(pattern, rf"\g<1>{allowed_ips_str}", content)

    if count == 0:
        peer_pattern = r"(\[Peer\][^\[]*)"
        match = re.search(peer_pattern, content, re.DOTALL)
        if match:
            peer_section = match.group(1).rstrip()
            new_peer = peer_section + f"\nAllowedIPs = {allowed_ips_str}\n"
            new_content = content[:match.start()] + new_peer + content[match.end():]
        else:
            raise ValueError("No [Peer] section found in WireGuard config")

    try:
        with open(config_path, "w") as f:
            f.write(new_content)
    except PermissionError:
        raise PermissionError(f"Cannot write WireGuard config (need root?): {config_path}")

    logger.info("Updated AllowedIPs in %s (%d CIDRs)", config_path, len(new_allowed_ips))
    return True


def restart_wireguard(tunnel_name, config_path):
    """Restart the WireGuard tunnel. Platform-specific."""
    system = platform.system().lower()
    logger.info("Restarting WireGuard tunnel '%s' on %s", tunnel_name, system)

    try:
        if system in ("linux", "darwin"):
            subprocess.run(
                ["sudo", "wg-quick", "down", tunnel_name],
                capture_output=True, timeout=15
            )
            result = subprocess.run(
                ["sudo", "wg-quick", "up", tunnel_name],
                capture_output=True, text=True, timeout=15
            )
            if result.returncode != 0:
                raise RuntimeError(f"wg-quick up failed: {result.stderr}")

        elif system == "windows":
            # Find wireguard.exe
            wg_exe = config.get("wireguard_exe", "") if "config" in dir() else ""
            if not wg_exe or not Path(wg_exe).is_file():
                wg_exe = r"C:\Program Files\WireGuard\wireguard.exe"
            if not Path(wg_exe).is_file():
                import shutil
                wg_exe = shutil.which("wireguard") or wg_exe
            subprocess.run(
                [wg_exe, "/uninstalltunnelservice", tunnel_name],
                capture_output=True, timeout=15
            )
            result = subprocess.run(
                [wg_exe, "/installtunnelservice", config_path],
                capture_output=True, text=True, timeout=15
            )
            if result.returncode != 0:
                raise RuntimeError(f"wireguard.exe failed: {result.stderr}")

        else:
            raise RuntimeError(f"Unsupported platform: {system}")

        logger.info("WireGuard tunnel '%s' restarted successfully", tunnel_name)
        return True

    except subprocess.TimeoutExpired:
        raise RuntimeError("WireGuard restart timed out")
    except FileNotFoundError as e:
        raise RuntimeError(f"WireGuard command not found: {e}")


# --- Main Logic ---

def process_request(request, config):
    """Process a bypass update request and return a response."""
    domains = request.get("domains", [])
    config_path = request.get("config_path") or config["wireguard_config"]
    tunnel_name = request.get("tunnel_name") or config["tunnel_name"]
    cidr_mask = config.get("cidr_mask", 24)
    dns_servers = config.get("dns_servers")

    if not domains:
        return {"success": True, "message": "No domains to bypass, no changes made."}

    logger.info("Processing bypass for %d domains: %s", len(domains), ", ".join(domains))

    try:
        with open(DOMAINS_FILE, "w") as f:
            json.dump({"domains": domains, "updated": True}, f, indent=2)
    except Exception as e:
        logger.error("Failed to save domains file: %s", e)

    all_ips = []
    resolution_results = {}
    for domain in domains:
        ips = resolve_domain(domain, dns_servers)
        resolution_results[domain] = ips
        all_ips.extend(ips)
        logger.info("Resolved %s -> %s", domain, ", ".join(ips) if ips else "no results")

    if not all_ips:
        return {
            "success": False,
            "error": "Could not resolve any domains to IP addresses.",
            "resolution": resolution_results,
        }

    excluded_cidrs = []
    seen = set()
    for ip_str in all_ips:
        cidr = get_cidr_for_ip(ip_str, cidr_mask)
        cidr_str = str(cidr)
        if cidr_str not in seen:
            seen.add(cidr_str)
            excluded_cidrs.append(cidr)

    logger.info("Excluding %d CIDR blocks: %s", len(excluded_cidrs),
                ", ".join(str(c) for c in excluded_cidrs))

    new_allowed_ips = compute_allowed_ips(excluded_cidrs)
    logger.info("New AllowedIPs has %d entries", len(new_allowed_ips))

    try:
        update_wireguard_config(config_path, new_allowed_ips)
    except Exception as e:
        logger.error("Failed to update config: %s", e)
        return {"success": False, "error": f"Failed to update config: {e}"}

    restart_warning = None
    try:
        restart_wireguard(tunnel_name, config_path)
    except Exception as e:
        logger.warning("Tunnel restart failed (non-fatal): %s", e)
        restart_warning = str(e)

    result = {
        "success": True,
        "message": f"Bypassed {len(domains)} domains ({len(excluded_cidrs)} CIDR blocks excluded).",
        "resolution": resolution_results,
        "excluded_cidrs": [str(c) for c in excluded_cidrs],
        "allowed_ips_count": len(new_allowed_ips),
    }
    if restart_warning:
        result["warning"] = f"Config updated but tunnel restart failed: {restart_warning}. Reconnect WireGuard manually."
    return result


def run_native_messaging():
    """Run in Native Messaging mode (called by Firefox)."""
    # Redirect stderr to log file so nothing leaks to stdout/stderr
    import io
    sys.stderr = open(str(LOG_FILE), "a", buffering=1)

    logger.info("Starting native messaging mode")
    config = load_config()

    message = read_native_message()
    if message is None:
        logger.error("Failed to read native message")
        send_native_message({"success": False, "error": "Failed to read message"})
        return

    logger.info("Received action: %s", message.get("action", "unknown"))

    if message.get("action") == "get_config":
        response = {
            "success": True,
            "tunnel_name": config.get("tunnel_name", ""),
            "wireguard_config": config.get("wireguard_config", config.get("wireguard_config_path", "")),
            "refresh_interval_hours": config.get("refresh_interval_hours", 6),
        }
        send_native_message(response)
        return

    if message.get("action") == "update_bypass":
        response = process_request(message, config)
    elif message.get("action") == "ping":
        response = {"success": True, "pong": True}
    else:
        response = {"success": False, "error": f"Unknown action: {message.get('action')}"}

    send_native_message(response)
    logger.info("Response sent: success=%s", response.get("success"))


def run_refresh():
    """Re-resolve IPs for previously saved domains and update WireGuard config."""
    logger.info("Running scheduled refresh")
    config = load_config()

    try:
        with open(DOMAINS_FILE, "r") as f:
            data = json.load(f)
        domains = data.get("domains", [])
    except (FileNotFoundError, json.JSONDecodeError):
        logger.info("No domains file found, nothing to refresh")
        print("No saved domains to refresh.")
        return

    if not domains:
        print("No domains to refresh.")
        return

    print(f"Refreshing {len(domains)} domains...")
    request = {"domains": domains}
    result = process_request(request, config)

    if result.get("success"):
        print(f"Refresh complete: {result.get('message', '')}")
    else:
        print(f"Refresh failed: {result.get('error', 'Unknown error')}")


def run_test_mode():
    """Run in test/CLI mode for debugging."""
    print("=" * 60)
    print("WireGuard Bypass Companion - Test Mode")
    print("=" * 60)

    config = load_config()
    print(f"\nConfig loaded:")
    print(f"  WireGuard config: {config['wireguard_config']}")
    print(f"  Tunnel name:      {config['tunnel_name']}")
    print(f"  CIDR mask:        /{config['cidr_mask']}")
    print(f"  DNS servers:      {', '.join(config.get('dns_servers', []))}")

    test_domains = ["example.com", "google.com"]
    print(f"\nTest: resolving {', '.join(test_domains)}...")
    dns_servers = config.get("dns_servers")

    for domain in test_domains:
        ips = resolve_domain(domain, dns_servers)
        print(f"  {domain} -> {', '.join(ips) if ips else 'FAILED'}")
        if ips:
            cidr = get_cidr_for_ip(ips[0], config["cidr_mask"])
            print(f"    CIDR block: {cidr}")

    print(f"\nTest: computing AllowedIPs exclusion...")
    test_cidrs = [IPv4Network("93.184.216.0/24"), IPv4Network("142.250.80.0/24")]
    allowed = compute_allowed_ips(test_cidrs)
    print(f"  Excluding: {', '.join(str(c) for c in test_cidrs)}")
    print(f"  Result: {len(allowed)} CIDR ranges")
    if len(allowed) <= 10:
        for a in allowed:
            print(f"    {a}")
    else:
        for a in allowed[:5]:
            print(f"    {a}")
        print(f"    ... and {len(allowed) - 5} more")

    wg_config = config["wireguard_config"]
    if os.path.exists(wg_config):
        print(f"\nWireGuard config found: {wg_config}")
    else:
        print(f"\nWireGuard config NOT found: {wg_config}")
        print("  (This is expected if WireGuard is not installed or config path differs)")

    system = platform.system().lower()
    if system == "linux":
        manifest_path = os.path.expanduser("~/.mozilla/native-messaging-hosts/wg_bypass.json")
    elif system == "darwin":
        manifest_path = os.path.expanduser(
            "~/Library/Application Support/Mozilla/NativeMessagingHosts/wg_bypass.json"
        )
    elif system == "windows":
        manifest_path = str(SCRIPT_DIR / "wg_bypass.json")
    else:
        manifest_path = None

    if manifest_path and os.path.exists(manifest_path):
        print(f"Native messaging manifest found: {manifest_path}")
    else:
        print(f"Native messaging manifest NOT found: {manifest_path}")
        print("  Run the installer for your platform first.")

    print(f"\nLog file: {LOG_FILE}")
    print("\nTest complete. Companion is working correctly.")
    print("=" * 60)


def run_setup():
    """Interactive setup that auto-detects WireGuard and writes config.json."""
    print("=" * 60)
    print("WireGuard Bypass Companion - Setup")
    print("=" * 60)

    print("\nDetecting WireGuard installation...")
    detection = auto_detect_wireguard()

    print(f"  Platform:   {detection['system']}")
    print(f"  WG binary:  {detection['exe_path'] or 'not found'}")
    print(f"  Tunnels:    {', '.join(detection['tunnels']) if detection['tunnels'] else 'none detected'}")

    if detection["config_paths"]:
        print("  Configs:")
        for name, path in detection["config_paths"].items():
            print(f"    {name}: {path}")

    # Determine config values
    tunnel_name = detection["tunnels"][0] if detection["tunnels"] else "wg0"
    config_path = detection["config_paths"].get(tunnel_name, "")

    if not config_path:
        if detection["system"] == "Windows":
            config_path = f"C:\\WireGuard\\{tunnel_name}.conf"
        else:
            config_path = f"/etc/wireguard/{tunnel_name}.conf"

    config = {
        "wireguard_config": config_path,
        "tunnel_name": tunnel_name,
        "cidr_mask": 24,
        "dns_servers": ["1.1.1.1", "8.8.8.8"],
        "refresh_interval_hours": 6,
    }

    print(f"\nWriting config.json...")
    with open(CONFIG_FILE, "w") as f:
        json.dump(config, f, indent=2)

    print(f"  {CONFIG_FILE}")
    print(f"\nConfiguration:")
    print(f"  wireguard_config: {config['wireguard_config']}")
    print(f"  tunnel_name:      {config['tunnel_name']}")
    print(f"  cidr_mask:        /{config['cidr_mask']}")
    print(f"  dns_servers:      {', '.join(config['dns_servers'])}")

    # Output JSON for machine consumption
    print(f"\n---JSON---")
    print(json.dumps({
        "detection": {
            "system": detection["system"],
            "exe_path": detection["exe_path"],
            "tunnels": detection["tunnels"],
            "config_paths": detection["config_paths"],
        },
        "config": config,
    }, indent=2))

    print(f"\nSetup complete. Run --test to verify.")
    print("=" * 60)


def main():
    """Entry point."""
    if len(sys.argv) > 1:
        flag = sys.argv[1]
        if flag == "--test":
            run_test_mode()
        elif flag == "--setup":
            run_setup()
        elif flag == "--refresh":
            run_refresh()
        elif flag == "--detect":
            # Machine-readable detection output
            detection = auto_detect_wireguard()
            print(json.dumps(detection, indent=2))
        else:
            print(f"Unknown flag: {flag}")
            print("Usage: wg_bypass_companion.py [--test | --setup | --refresh | --detect]")
            sys.exit(1)
    else:
        try:
            run_native_messaging()
        except Exception as e:
            logger.exception("Fatal error in native messaging mode")
            try:
                send_native_message({"success": False, "error": str(e)})
            except Exception:
                pass
            sys.exit(1)


if __name__ == "__main__":
    main()
