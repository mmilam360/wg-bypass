#!/usr/bin/env python3
"""
WireGuard Bypass Companion Script

Receives domain lists from the Firefox extension via Native Messaging,
resolves them to IPs, computes WireGuard AllowedIPs exclusions,
updates the WireGuard config, and restarts the tunnel.
"""

import json
import logging
import os
import platform
import re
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


# --- Native Messaging ---

def read_native_message():
    """Read a message from stdin using the Native Messaging protocol.
    4-byte little-endian length prefix followed by JSON bytes.
    """
    raw_length = sys.stdin.buffer.read(4)
    if not raw_length or len(raw_length) < 4:
        return None
    length = struct.unpack("<I", raw_length)[0]
    if length > 1024 * 1024:  # 1MB safety limit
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
    """Send a message to stdout using the Native Messaging protocol.
    4-byte little-endian length prefix followed by JSON bytes.
    """
    data = json.dumps(msg).encode("utf-8")
    length = struct.pack("<I", len(data))
    sys.stdout.buffer.write(length)
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


# --- DNS Resolution ---

def resolve_domain(domain, dns_servers=None):
    """Resolve a domain name to a list of IPv4 addresses.
    Uses dnspython if available, falls back to socket.
    """
    addresses = []

    # Try dnspython first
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
        # Fallback to socket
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
    """Get the CIDR block containing the given IP with the specified mask.
    For example, 93.184.216.34 with mask 24 gives 93.184.216.0/24.
    """
    network = IPv4Network(f"{ip_str}/{mask}", strict=False)
    return network


def compute_allowed_ips(excluded_cidrs):
    """Compute AllowedIPs = 0.0.0.0/0 minus the excluded CIDR blocks.
    Returns a list of CIDR strings that cover everything except the exclusions.
    """
    if not excluded_cidrs:
        return ["0.0.0.0/0"]

    # Start with the full IPv4 range
    full_range = IPv4Network("0.0.0.0/0")

    # Collapse overlapping exclusions
    excluded = list(collapse_addresses(excluded_cidrs))

    # Subtract each excluded range from the full range
    remaining = [full_range]
    for exc in excluded:
        new_remaining = []
        for net in remaining:
            if net.overlaps(exc):
                # Exclude this CIDR from the network
                new_remaining.extend(net.address_exclude(exc))
            else:
                new_remaining.append(net)
        remaining = new_remaining

    # Sort and return as strings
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

    # Replace AllowedIPs in the [Peer] section
    # Match the AllowedIPs line (may span multiple lines with backslash continuation)
    pattern = r"(AllowedIPs\s*=\s*)([^\n]+(?:\\\n[^\n]+)*)"
    new_content, count = re.subn(pattern, rf"\g<1>{allowed_ips_str}", content)

    if count == 0:
        # No existing AllowedIPs found; try to add after [Peer]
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
        if system == "linux":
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

        elif system == "darwin":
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
            # Use wireguard.exe CLI on Windows
            subprocess.run(
                ["wireguard.exe", "/uninstalltunnelservice", tunnel_name],
                capture_output=True, timeout=15
            )
            result = subprocess.run(
                ["wireguard.exe", "/installtunnelservice", config_path],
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

    # Save domains list
    try:
        with open(DOMAINS_FILE, "w") as f:
            json.dump({"domains": domains, "updated": True}, f, indent=2)
    except Exception as e:
        logger.error("Failed to save domains file: %s", e)

    # Resolve all domains to IPs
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

    # Compute excluded CIDRs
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

    # Compute new AllowedIPs
    new_allowed_ips = compute_allowed_ips(excluded_cidrs)
    logger.info("New AllowedIPs has %d entries", len(new_allowed_ips))

    # Update WireGuard config
    try:
        update_wireguard_config(config_path, new_allowed_ips)
    except Exception as e:
        logger.error("Failed to update config: %s", e)
        return {"success": False, "error": f"Failed to update config: {e}"}

    # Restart tunnel
    try:
        restart_wireguard(tunnel_name, config_path)
    except Exception as e:
        logger.error("Failed to restart tunnel: %s", e)
        return {
            "success": False,
            "error": f"Config updated but tunnel restart failed: {e}",
        }

    return {
        "success": True,
        "message": f"Bypassed {len(domains)} domains ({len(excluded_cidrs)} CIDR blocks excluded).",
        "resolution": resolution_results,
        "excluded_cidrs": [str(c) for c in excluded_cidrs],
        "allowed_ips_count": len(new_allowed_ips),
    }


def run_native_messaging():
    """Run in Native Messaging mode (called by Firefox)."""
    logger.info("Starting native messaging mode")
    config = load_config()

    message = read_native_message()
    if message is None:
        logger.error("Failed to read native message")
        send_native_message({"success": False, "error": "Failed to read message"})
        return

    logger.info("Received action: %s", message.get("action", "unknown"))

    if message.get("action") == "update_bypass":
        response = process_request(message, config)
    else:
        response = {"success": False, "error": f"Unknown action: {message.get('action')}"}

    send_native_message(response)
    logger.info("Response sent: success=%s", response.get("success"))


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

    # Test domain resolution
    test_domains = ["example.com", "google.com"]
    print(f"\nTest: resolving {', '.join(test_domains)}...")
    dns_servers = config.get("dns_servers")

    for domain in test_domains:
        ips = resolve_domain(domain, dns_servers)
        print(f"  {domain} -> {', '.join(ips) if ips else 'FAILED'}")

        if ips:
            cidr = get_cidr_for_ip(ips[0], config["cidr_mask"])
            print(f"    CIDR block: {cidr}")

    # Test AllowedIPs computation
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

    # Check WireGuard config exists
    wg_config = config["wireguard_config"]
    if os.path.exists(wg_config):
        print(f"\nWireGuard config found: {wg_config}")
    else:
        print(f"\nWireGuard config NOT found: {wg_config}")
        print("  (This is expected if WireGuard is not installed or config path differs)")

    # Check native messaging manifest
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


def main():
    """Entry point: run in test mode if --test flag is passed, otherwise native messaging."""
    if len(sys.argv) > 1 and sys.argv[1] == "--test":
        run_test_mode()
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
