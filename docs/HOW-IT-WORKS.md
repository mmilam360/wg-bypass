# How It Works

## Overview

WG Bypass Manager modifies your WireGuard tunnel's `AllowedIPs` configuration to exclude specific domains from VPN routing. Traffic to those domains goes through your regular ISP connection instead.

## Architecture

```
┌─────────────────┐     Native Messaging     ┌─────────────────────┐
│  Firefox Popup   │ ◄──────────────────────► │  Python Companion   │
│  (popup.js)      │                          │  (wg_bypass_        │
│                  │     browser.runtime      │   companion.py)     │
│  Background      │ ◄──────────────────────► │                     │
│  (background.js) │                          │  ┌───────────────┐  │
└─────────────────┘                          │  │ DNS Resolver   │  │
                                              │  │ CIDR Computer  │  │
                                              │  │ Config Writer  │  │
                                              │  │ WG Restarter   │  │
                                              │  └───────────────┘  │
                                              └─────────────────────┘
                                                        │
                                                        ▼
                                              ┌─────────────────────┐
                                              │  WireGuard Config    │
                                              │  (wg0.conf)          │
                                              │  AllowedIPs = ...    │
                                              └─────────────────────┘
```

## Step-by-Step Flow

### 1. User Adds a Domain

When you click "Bypass This Site" in the popup:
- The extension extracts the root domain from the current tab's URL
- It stores the domain in `browser.storage.local`
- The domain appears in the bypassed domains list

### 2. User Clicks "Apply Changes"

The popup sends a message to the background script with the list of bypassed domains.

### 3. Background Script Contacts Companion

The background script uses Firefox's Native Messaging API to communicate with the Python companion script. This is a stdio-based protocol:
- Messages are prefixed with a 4-byte little-endian length
- Message body is JSON

### 4. Companion Resolves Domains

For each bypassed domain, the companion:
1. Resolves it to IPv4 addresses using DNS (via `dnspython` or system resolver)
2. Computes the CIDR block for each IP (default /24)

### 5. Companion Computes New AllowedIPs

The key algorithm:
1. Start with `0.0.0.0/0` (all IPv4 traffic)
2. For each resolved IP, compute its /24 CIDR block
3. Subtract all CIDR blocks from `0.0.0.0/0`
4. The result is a list of CIDR ranges that cover everything *except* the bypassed domains

This uses Python's `ipaddress` module's `address_exclude()` method for precise network arithmetic.

**Example:**
- Bypassing `example.com` (resolves to `93.184.216.34`)
- Exclude CIDR: `93.184.216.0/24`
- New AllowedIPs: `0.0.0.0/1, 128.0.0.0/2, ... ` (all ranges except 93.184.216.0/24)

### 6. Companion Updates WireGuard Config

The companion:
1. Reads the WireGuard config file
2. Finds the `AllowedIPs` line in the `[Peer]` section
3. Replaces it with the computed ranges
4. Writes the file back

### 7. Companion Restarts the Tunnel

Platform-specific restart:
- **Linux/macOS:** `sudo wg-quick down wg0 && sudo wg-quick up wg0`
- **Windows:** `wireguard.exe /uninstalltunnelservice wg0 && wireguard.exe /installtunnelservice <config>`

### 8. Response Sent Back

The companion sends a JSON response back through Native Messaging indicating success or failure, which the extension displays in the popup.

## Periodic Refresh

Domain IP addresses can change. The installers set up:
- **Linux/macOS:** A cron job running every 6 hours
- **Windows:** A Task Scheduler task running every 6 hours

These re-resolve all bypassed domains and update the WireGuard config if IPs have changed.

## Security Considerations

- The extension only communicates with the local companion script (no network requests)
- The companion only modifies the specified WireGuard config file
- Native Messaging is restricted to the specific extension ID (`wg-bypass@example.com`)
- All operations are logged to `wg_bypass.log`
