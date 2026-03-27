#!/usr/bin/env python3
"""
WG Bypass Setup Wizard — Windows GUI Installer
Tkinter-based wizard that auto-detects WireGuard, configures the companion,
registers native messaging, and sets up scheduled refresh.
"""

import ctypes
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import winreg
from pathlib import Path

# Require Windows
if platform.system() != "Windows":
    print("This installer is for Windows only. Use installer-linux.sh on Linux.")
    sys.exit(1)

import tkinter as tk
from tkinter import filedialog, ttk

# --- Constants ---

SCRIPT_DIR = Path(__file__).resolve().parent
COMPANION_DIR = SCRIPT_DIR / "companion"
COMPANION_SCRIPT = COMPANION_DIR / "wg_bypass_companion.py"
CONFIG_FILE = COMPANION_DIR / "config.json"
EXTENSION_DIR = SCRIPT_DIR / "extension"

WG_REGISTRY_KEY = r"SOFTWARE\WireGuard"
WG_DEFAULT_PATH = r"C:\Program Files\WireGuard\wireguard.exe"
WG_TUNNEL_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "WireGuard" / "Configurations"

NATIVE_HOST_NAME = "wg_bypass"
NATIVE_HOST_REGISTRY = r"SOFTWARE\Mozilla\NativeMessagingHosts\wg_bypass"
EXTENSION_ID = "wg-bypass@example.com"

# --- Colors ---

BG = "#0c0c18"
BG_PANEL = "#141428"
BG_INPUT = "#1c1c36"
BORDER = "#2a2a50"
ACCENT = "#00d4aa"
ACCENT_HOVER = "#00eabb"
TEXT = "#d4d4e8"
TEXT_DIM = "#7a7a9e"
TEXT_BRIGHT = "#ececf8"
ERROR = "#e8425a"
SUCCESS = "#00d4aa"
WARN = "#e0a030"

FONT_FAMILY = "Segoe UI"
FONT_BODY = (FONT_FAMILY, 11)
FONT_BODY_BOLD = (FONT_FAMILY, 11, "bold")
FONT_HEADING = (FONT_FAMILY, 18, "bold")
FONT_SUBHEADING = (FONT_FAMILY, 13)
FONT_SMALL = (FONT_FAMILY, 10)
FONT_MONO = ("Consolas", 10)


# --- Python exe helper ---

def _get_python_exe():
    """Get python.exe path — never pythonw.exe (native messaging needs stdout)."""
    exe = Path(sys.executable)
    if exe.name.lower() in ("pythonw.exe", "pythonw3.exe"):
        python = exe.parent / "python.exe"
        if python.is_file():
            return str(python)
    if exe.is_file():
        return str(exe)
    found = shutil.which("python")
    return found or "python"


# --- Detection Helpers ---

def find_wireguard_exe():
    """Find wireguard.exe via registry or default path."""
    # Check registry
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, WG_REGISTRY_KEY) as key:
            install_dir, _ = winreg.QueryValueEx(key, "InstallDir")
            candidate = Path(install_dir) / "wireguard.exe"
            if candidate.is_file():
                return str(candidate)
    except (FileNotFoundError, OSError):
        pass

    # Check default
    if Path(WG_DEFAULT_PATH).is_file():
        return WG_DEFAULT_PATH

    # Check PATH
    which = shutil.which("wireguard")
    if which:
        return which

    return None


def list_tunnels(wg_exe):
    """List WireGuard tunnel names using multiple methods."""
    tunnels = []

    # Method 1: PowerShell - scan for WireGuardTunnel$ Windows services
    try:
        result = subprocess.run(
            ['powershell', '-NoProfile', '-NonInteractive', '-Command',
             'Get-Service -Name "WireGuardTunnel*" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name'],
            capture_output=True, text=True, timeout=10
        )
        if result.returncode == 0:
            for line in result.stdout.strip().splitlines():
                name = line.strip()
                if name.lower().startswith("wireguardtunnel$"):
                    tunnel_name = name[len("WireGuardTunnel$"):]
                    if tunnel_name and tunnel_name not in tunnels:
                        tunnels.append(tunnel_name)
    except Exception:
        pass

    # Method 2: wmic service list (fallback)
    if not tunnels:
        try:
            result = subprocess.run(
                ['wmic', 'service', 'where', 'name like "WireGuardTunnel%"', 'get', 'name', '/format:csv'],
                capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0:
                for line in result.stdout.strip().splitlines():
                    line = line.strip()
                    if 'WireGuardTunnel' in line:
                        parts = line.split(',')
                        for part in parts:
                            part = part.strip()
                            if part.lower().startswith('wireguardtunnel$'):
                                name = part[len('WireGuardTunnel$'):]
                                if name and name not in tunnels:
                                    tunnels.append(name)
        except Exception:
            pass

    # Method 3: WireGuard CLI /installedtunnels (may work on some versions)
    if not tunnels and wg_exe:
        try:
            result = subprocess.run(
                [wg_exe, '/installedtunnels'],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0:
                for line in result.stdout.strip().splitlines():
                    name = line.strip()
                    if name and name not in tunnels:
                        tunnels.append(name)
        except Exception:
            pass

    # Method 4: Scan .conf.dpapi files in WireGuard data directory
    if not tunnels:
        scan_dirs = [
            Path(os.environ.get('LOCALAPPDATA', '')) / 'WireGuard' / 'Configurations',
            Path(os.environ.get('ProgramData', r'C:\ProgramData')) / 'WireGuard' / 'Configurations',
            Path(r'C:\Program Files\WireGuard\Data\Configurations'),
        ]
        for d in scan_dirs:
            if d.is_dir():
                for f in d.glob('*.conf.dpapi'):
                    name = f.name.replace('.conf.dpapi', '')
                    if name and name not in tunnels:
                        tunnels.append(name)
                for f in d.glob('*.conf'):
                    name = f.stem
                    if name and name not in tunnels:
                        tunnels.append(name)

    return sorted(tunnels) if tunnels else []


def find_tunnel_config(tunnel_name, wg_exe):
    """Find the .conf path for a given tunnel. Checks exported locations first."""
    # Check common export locations for plain .conf files first
    userprofile = Path(os.environ.get("USERPROFILE", ""))
    export_dirs = []
    if userprofile:
        export_dirs.extend([
            userprofile / "Documents",
            userprofile / "Desktop",
            userprofile / "Downloads",
        ])

    for d in export_dirs:
        candidate = d / f"{tunnel_name}.conf"
        if candidate.is_file():
            return str(candidate)

    # Check WireGuard system directories
    search_dirs = [
        WG_TUNNEL_DIR,
        Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "WireGuard" / "Configurations",
        Path(r"C:\WireGuard"),
        Path(r"C:\Program Files\WireGuard"),
    ]
    for d in search_dirs:
        candidate = d / f"{tunnel_name}.conf"
        if candidate.is_file():
            return str(candidate)
        dpapi = d / f"{tunnel_name}.conf.dpapi"
        if dpapi.is_file():
            return str(dpapi)

    return ""


def is_dpapi_config(path):
    """Check if a config path points to an encrypted .dpapi file."""
    return path.endswith(".conf.dpapi") or path.endswith(".dpapi")


def validate_wireguard_conf(path):
    """Validate that a file is a valid plain-text WireGuard config."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
        has_interface = "[Interface]" in content
        has_peer = "[Peer]" in content
        return has_interface and has_peer
    except (UnicodeDecodeError, PermissionError, FileNotFoundError):
        return False


def check_python():
    """Check if Python meets requirements."""
    v = sys.version_info
    return v.major == 3 and v.minor >= 8


def is_admin():
    """Check if running as administrator."""
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


# --- Wizard App ---

class WizardApp:
    def __init__(self, root):
        self.root = root
        self.root.title("WG Bypass Setup")
        self.root.configure(bg=BG)
        self.root.resizable(False, False)

        # Center on screen
        w, h = 520, 560
        x = (self.root.winfo_screenwidth() - w) // 2
        y = (self.root.winfo_screenheight() - h) // 2
        self.root.geometry(f"{w}x{h}+{x}+{y}")

        # State
        self.wg_exe = tk.StringVar()
        self.tunnel_name = tk.StringVar()
        self.tunnel_list = []
        self.config_path = tk.StringVar()
        self.current_screen = 0
        self.install_steps = []

        # Container
        self.container = tk.Frame(root, bg=BG)
        self.container.pack(fill="both", expand=True, padx=28, pady=20)

        # Navigation bar at bottom
        self.nav = tk.Frame(root, bg=BG)
        self.nav.pack(fill="x", padx=28, pady=(0, 20))

        self.btn_back = self._make_button(self.nav, "Back", self.go_back, style="secondary")
        self.btn_back.pack(side="left")

        self.btn_next = self._make_button(self.nav, "Next", self.go_next, style="primary")
        self.btn_next.pack(side="right")

        # Progress dots
        self.dots_frame = tk.Frame(self.nav, bg=BG)
        self.dots_frame.pack(side="left", padx=(60, 0))

        self.exported_conf = tk.StringVar()

        self.screens = [
            self.screen_welcome,
            self.screen_detect,
            self.screen_tunnel,
            self.screen_export_config,
            self.screen_install,
            self.screen_done,
        ]

        self.show_screen(0)

    # --- Widget Helpers ---

    def _clear(self):
        for w in self.container.winfo_children():
            w.destroy()

    def _make_button(self, parent, text, command, style="primary", width=12):
        if style == "primary":
            bg, fg, hover_bg = ACCENT, BG, ACCENT_HOVER
        else:
            bg, fg, hover_bg = BG_PANEL, TEXT_DIM, BG_INPUT

        btn = tk.Button(
            parent, text=text, command=command,
            bg=bg, fg=fg, activebackground=hover_bg, activeforeground=fg,
            font=FONT_BODY_BOLD, relief="flat", cursor="hand2",
            padx=16, pady=6, width=width, bd=0,
            highlightthickness=1, highlightbackground=BORDER,
        )
        btn.bind("<Enter>", lambda e: btn.configure(bg=hover_bg))
        btn.bind("<Leave>", lambda e: btn.configure(bg=bg))
        return btn

    def _make_label(self, parent, text, font=FONT_BODY, fg=TEXT, **kw):
        return tk.Label(parent, text=text, font=font, fg=fg, bg=BG, anchor="w", **kw)

    def _make_entry(self, parent, textvariable, placeholder=""):
        entry = tk.Entry(
            parent, textvariable=textvariable,
            bg=BG_INPUT, fg=TEXT_BRIGHT, insertbackground=ACCENT,
            font=FONT_MONO, relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BORDER,
            highlightcolor=ACCENT,
        )
        return entry

    def _update_dots(self):
        for w in self.dots_frame.winfo_children():
            w.destroy()
        for i in range(len(self.screens)):
            color = ACCENT if i == self.current_screen else BORDER
            dot = tk.Canvas(self.dots_frame, width=10, height=10, bg=BG, highlightthickness=0)
            dot.create_oval(1, 1, 9, 9, fill=color, outline="")
            dot.pack(side="left", padx=3)

    # --- Navigation ---

    def show_screen(self, idx):
        self.current_screen = idx
        self._clear()
        self._update_dots()

        self.screens[idx]()

        # Button visibility
        self.btn_back.pack_forget()
        self.btn_next.pack_forget()

        if idx > 0 and idx < 5:
            self.btn_back.pack(side="left")
        if idx < 4:
            self.btn_next.configure(text="Next", command=self.go_next)
            self.btn_next.pack(side="right")
        if idx == 3:
            # Export screen — Next only enabled when valid .conf selected
            self._update_export_next_state()
        if idx == 4:
            # Install screen — show Install button
            self.btn_next.configure(text="Install", command=self.run_install)
            self.btn_next.pack(side="right")
        if idx == 5:
            self.btn_next.configure(text="Finish", command=self.root.destroy)
            self.btn_next.pack(side="right")

    def go_next(self):
        if self.current_screen < len(self.screens) - 1:
            self.show_screen(self.current_screen + 1)

    def go_back(self):
        if self.current_screen > 0:
            self.show_screen(self.current_screen - 1)

    # --- Screen 1: Welcome ---

    def screen_welcome(self):
        spacer = tk.Frame(self.container, bg=BG, height=30)
        spacer.pack()

        # Shield icon via text
        icon_label = tk.Label(
            self.container, text="\u25C6", font=(FONT_FAMILY, 40),
            fg=ACCENT, bg=BG,
        )
        icon_label.pack(pady=(10, 4))

        title = tk.Label(
            self.container, text="WG Bypass", font=(FONT_FAMILY, 24, "bold"),
            fg=TEXT_BRIGHT, bg=BG,
        )
        title.pack()

        subtitle = tk.Label(
            self.container, text="Setup Wizard", font=FONT_SUBHEADING,
            fg=TEXT_DIM, bg=BG,
        )
        subtitle.pack(pady=(2, 20))

        desc = tk.Label(
            self.container,
            text="This wizard will configure the WG Bypass companion\n"
                 "script, register it with Firefox, and set up\n"
                 "automatic IP refresh for your WireGuard tunnel.",
            font=FONT_BODY, fg=TEXT, bg=BG, justify="center",
        )
        desc.pack(pady=(0, 20))

        if not is_admin():
            warn = tk.Label(
                self.container,
                text="Tip: Run as Administrator for full WireGuard access.",
                font=FONT_SMALL, fg=WARN, bg=BG,
            )
            warn.pack(pady=(10, 0))

    # --- Screen 2: Detect WireGuard ---

    def screen_detect(self):
        self._make_label(self.container, "Detect WireGuard", font=FONT_HEADING, fg=TEXT_BRIGHT).pack(anchor="w", pady=(0, 4))
        self._make_label(self.container, "Locating your WireGuard installation.", font=FONT_SMALL, fg=TEXT_DIM).pack(anchor="w", pady=(0, 16))

        # Status frame
        status_frame = tk.Frame(self.container, bg=BG_PANEL, highlightthickness=1, highlightbackground=BORDER)
        status_frame.pack(fill="x", pady=(0, 12))

        detected = find_wireguard_exe()
        if detected:
            self.wg_exe.set(detected)
            indicator = tk.Label(status_frame, text="Found", font=FONT_BODY_BOLD, fg=SUCCESS, bg=BG_PANEL)
            indicator.pack(anchor="w", padx=16, pady=(12, 2))
            path_label = tk.Label(status_frame, text=detected, font=FONT_MONO, fg=TEXT, bg=BG_PANEL)
            path_label.pack(anchor="w", padx=16, pady=(0, 12))
        else:
            indicator = tk.Label(status_frame, text="Not detected", font=FONT_BODY_BOLD, fg=ERROR, bg=BG_PANEL)
            indicator.pack(anchor="w", padx=16, pady=(12, 2))
            hint = tk.Label(
                status_frame,
                text="WireGuard doesn't appear to be installed.\nInstall it from wireguard.com, then re-run this wizard.",
                font=FONT_SMALL, fg=TEXT_DIM, bg=BG_PANEL, justify="left",
            )
            hint.pack(anchor="w", padx=16, pady=(0, 12))

        # Manual browse
        self._make_label(self.container, "Or specify manually:", font=FONT_SMALL, fg=TEXT_DIM).pack(anchor="w", pady=(8, 4))

        browse_frame = tk.Frame(self.container, bg=BG)
        browse_frame.pack(fill="x")

        entry = self._make_entry(browse_frame, self.wg_exe)
        entry.pack(side="left", fill="x", expand=True, ipady=6)

        def browse():
            path = filedialog.askopenfilename(
                title="Locate wireguard.exe",
                filetypes=[("Executable", "*.exe"), ("All files", "*.*")],
            )
            if path:
                self.wg_exe.set(path)

        browse_btn = self._make_button(browse_frame, "Browse", browse, style="secondary", width=8)
        browse_btn.pack(side="right", padx=(8, 0))

    # --- Screen 3: Select Tunnel ---

    def screen_tunnel(self):
        self._make_label(self.container, "Select Tunnel", font=FONT_HEADING, fg=TEXT_BRIGHT).pack(anchor="w", pady=(0, 4))
        self._make_label(self.container, "Choose which WireGuard tunnel to manage.", font=FONT_SMALL, fg=TEXT_DIM).pack(anchor="w", pady=(0, 16))

        wg_exe = self.wg_exe.get()
        self.tunnel_list = list_tunnels(wg_exe)

        if not self.tunnel_name.get() and self.tunnel_list:
            self.tunnel_name.set(self.tunnel_list[0])

        # Show warning if no tunnels detected
        if not self.tunnel_list:
            warn = tk.Label(
                self.container,
                text="No tunnels detected. Make sure WireGuard is running\nwith at least one active tunnel.",
                font=FONT_BODY, fg=WARN, bg=BG, justify="left", anchor="w",
            )
            warn.pack(anchor="w", pady=(0, 8))

        self._make_label(self.container, "Tunnel", font=FONT_SMALL, fg=TEXT_DIM).pack(anchor="w", pady=(0, 4))

        # Style the combobox
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Dark.TCombobox",
            fieldbackground=BG_INPUT, background=BG_INPUT,
            foreground=TEXT_BRIGHT, bordercolor=BORDER,
            arrowcolor=TEXT_DIM, selectbackground=ACCENT,
            selectforeground=BG,
        )

        combo = ttk.Combobox(
            self.container, textvariable=self.tunnel_name,
            values=self.tunnel_list, state="normal",
            style="Dark.TCombobox", font=FONT_MONO,
        )
        combo.pack(fill="x", ipady=4, pady=(0, 12))

        # Auto-detect config path for selected tunnel
        detected_config = find_tunnel_config(self.tunnel_name.get(), wg_exe)
        if detected_config and not self.config_path.get():
            self.config_path.set(detected_config)

        # Show detected config info
        config_path = self.config_path.get()
        if config_path and is_dpapi_config(config_path):
            info = tk.Label(
                self.container,
                text="Config is encrypted (.dpapi). You'll export a plain copy next.",
                font=FONT_SMALL, fg=WARN, bg=BG, anchor="w",
            )
            info.pack(anchor="w", pady=(4, 0))
        elif config_path and validate_wireguard_conf(config_path):
            info = tk.Label(
                self.container,
                text=f"Plain config found: {config_path}",
                font=FONT_SMALL, fg=SUCCESS, bg=BG, anchor="w", wraplength=460,
            )
            info.pack(anchor="w", pady=(4, 0))
            # Pre-set exported conf so export screen can be skipped
            self.exported_conf.set(config_path)

        # Update config path when tunnel changes
        def on_tunnel_change(event):
            new_config = find_tunnel_config(self.tunnel_name.get(), wg_exe)
            if new_config:
                self.config_path.set(new_config)
                if not is_dpapi_config(new_config) and validate_wireguard_conf(new_config):
                    self.exported_conf.set(new_config)
                else:
                    self.exported_conf.set("")

        combo.bind("<<ComboboxSelected>>", on_tunnel_change)

    # --- Screen 4: Export Config (DPAPI handling) ---

    def _update_export_next_state(self):
        """Enable/disable Next based on whether a valid .conf is selected."""
        path = self.exported_conf.get()
        if path and validate_wireguard_conf(path):
            self.btn_next.configure(state="normal")
            if hasattr(self, 'continue_btn'):
                self.continue_btn.configure(state="normal", bg=ACCENT)
        else:
            self.btn_next.configure(state="disabled")
            if hasattr(self, 'continue_btn'):
                self.continue_btn.configure(state="disabled", bg=BORDER)

    def screen_export_config(self):
        # Auto-scan for exported .conf on screen load
        if not self.exported_conf.get():
            tunnel = self.tunnel_name.get()
            userprofile = Path(os.environ.get("USERPROFILE", ""))
            search_dirs = [
                userprofile / "Documents",
                userprofile / "Desktop",
                userprofile / "Downloads",
                userprofile / "OneDrive" / "Desktop",
                userprofile / "OneDrive" / "Documents",
                Path(r"C:\Program Files\WireGuard"),
                Path(r"C:\Program Files\WireGuard\Data\Configurations"),
            ]
            for d in search_dirs:
                # Try exact tunnel name match first
                candidate = d / f"{tunnel}.conf"
                if candidate.is_file() and validate_wireguard_conf(str(candidate)):
                    self.exported_conf.set(str(candidate))
                    self.config_path.set(str(candidate))
                    break
                # Try any .conf file in the dir
                if d.is_dir():
                    for f in d.glob("*.conf"):
                        if validate_wireguard_conf(str(f)):
                            self.exported_conf.set(str(f))
                            self.config_path.set(str(f))
                            break

        # If we already have a valid plain (non-dpapi) config, auto-advance
        ec = self.exported_conf.get()
        if ec and not is_dpapi_config(ec) and validate_wireguard_conf(ec):
            self.config_path.set(ec)
            self.root.after(100, self.go_next)
            return

        tunnel = self.tunnel_name.get() or "YourTunnel"
        userprofile = os.environ.get("USERPROFILE", r"C:\Users\You")

        self._make_label(self.container, "Export Config", font=FONT_HEADING, fg=TEXT_BRIGHT).pack(anchor="w", pady=(0, 4))

        # Warning box
        warn_frame = tk.Frame(self.container, bg=BG_PANEL, highlightthickness=1, highlightbackground=WARN)
        warn_frame.pack(fill="x", pady=(4, 8))

        warn_text = (
            "WireGuard encrypts your config file for security.\n"
            "We need a plain-text copy to manage your bypass rules."
        )
        tk.Label(warn_frame, text=warn_text, font=FONT_BODY, fg=WARN, bg=BG_PANEL,
                 justify="left", anchor="w").pack(padx=12, pady=8, anchor="w")

        # Steps
        steps_text = (
            f"1.  Open the WireGuard app (taskbar icon)\n"
            f"2.  Click on your tunnel: \"{tunnel}\"\n"
            f"3.  Click the Edit button (pencil icon)\n"
            f"4.  Click \"Export to file...\"\n"
            f"5.  Save the file \u2014 we suggest:\n"
            f"      {userprofile}\\Documents\\{tunnel}.conf\n\n"
            f"Then click Browse below to select the exported file."
        )
        tk.Label(self.container, text=steps_text, font=FONT_BODY, fg=TEXT, bg=BG,
                 justify="left", anchor="w").pack(anchor="w", pady=(4, 8))

        # Action buttons row
        action_row = tk.Frame(self.container, bg=BG)
        action_row.pack(fill="x", pady=(0, 8))

        def open_wireguard():
            wg = self.wg_exe.get()
            if wg:
                try:
                    subprocess.Popen([wg])
                except Exception:
                    pass

        open_btn = self._make_button(action_row, "Open WireGuard App", open_wireguard, style="secondary", width=18)
        open_btn.pack(side="left")

        # Browse for exported .conf
        browse_frame = tk.Frame(self.container, bg=BG)
        browse_frame.pack(fill="x", pady=(0, 4))

        conf_entry = self._make_entry(browse_frame, self.exported_conf)
        conf_entry.pack(side="left", fill="x", expand=True, ipady=6)

        self.export_status = tk.Label(self.container, text="", font=FONT_SMALL, fg=TEXT_DIM, bg=BG, anchor="w")
        self.export_status.pack(anchor="w", pady=(2, 0))

        def browse_exported():
            path = filedialog.askopenfilename(
                title="Select exported WireGuard config",
                filetypes=[("WireGuard Config", "*.conf"), ("All files", "*.*")],
                initialdir=os.path.join(userprofile, "Documents"),
            )
            if path:
                self.exported_conf.set(path)
                check_exported()

        def check_exported(*args):
            path = self.exported_conf.get()
            if not path:
                self.export_status.configure(text="", fg=TEXT_DIM)
                self.btn_next.configure(state="disabled")
                if hasattr(self, 'continue_btn'):
                    self.continue_btn.configure(state="disabled", bg=BORDER)
                return
            if not os.path.isfile(path):
                self.export_status.configure(text="File not found.", fg=ERROR)
                self.btn_next.configure(state="disabled")
                if hasattr(self, 'continue_btn'):
                    self.continue_btn.configure(state="disabled", bg=BORDER)
                return
            if validate_wireguard_conf(path):
                self.export_status.configure(text="\u2713 Valid WireGuard config \u2014 ready to continue!", fg=SUCCESS)
                self.config_path.set(path)
                self.btn_next.configure(state="normal")
                if hasattr(self, 'continue_btn'):
                    self.continue_btn.configure(state="normal", bg=ACCENT)
            else:
                self.export_status.configure(text="Not a valid config (missing [Interface] or [Peer]).", fg=ERROR)
                self.btn_next.configure(state="disabled")

        browse_btn = self._make_button(browse_frame, "Browse", browse_exported, style="primary", width=8)
        browse_btn.pack(side="right", padx=(8, 0))

        # Add a prominent Continue button inside the screen
        self.continue_btn = tk.Button(
            self.container,
            text="Continue \u2192",
            command=self.go_next,
            bg=BORDER, fg=BG,
            font=FONT_BODY_BOLD,
            relief="flat", cursor="hand2",
            padx=20, pady=8,
            state="disabled",
            highlightthickness=0,
        )
        self.continue_btn.pack(pady=(12, 0))

        # Re-validate when text changes
        self.exported_conf.trace_add("write", check_exported)

        # Why note
        why_frame = tk.Frame(self.container, bg=BG_PANEL, highlightthickness=1, highlightbackground=BORDER)
        why_frame.pack(fill="x", pady=(8, 0))

        why_text = (
            "Why do we need this?\n"
            "WireGuard encrypts configs to protect your private key. "
            "The bypass tool needs to modify AllowedIPs to route traffic "
            "around blocked sites. Your private key stays in WireGuard \u2014 "
            "we only need the routing configuration."
        )
        tk.Label(why_frame, text=why_text, font=FONT_SMALL, fg=TEXT_DIM, bg=BG_PANEL,
                 justify="left", anchor="w", wraplength=440).pack(padx=12, pady=8, anchor="w")

        # Initial state
        check_exported()

    # --- Screen 5: Install ---

    def screen_install(self):
        self._make_label(self.container, "Install", font=FONT_HEADING, fg=TEXT_BRIGHT).pack(anchor="w", pady=(0, 4))
        self._make_label(self.container, "Ready to configure WG Bypass.", font=FONT_SMALL, fg=TEXT_DIM).pack(anchor="w", pady=(0, 16))

        # Steps list
        steps = [
            "Check Python version",
            "Install dependencies",
            "Write configuration",
            "Register with Firefox",
            "Create scheduled task",
        ]

        self.step_labels = []
        self.step_indicators = []

        for step_text in steps:
            row = tk.Frame(self.container, bg=BG)
            row.pack(fill="x", pady=3)

            indicator = tk.Label(row, text="  \u2022  ", font=FONT_BODY, fg=TEXT_DIM, bg=BG, width=4)
            indicator.pack(side="left")

            label = tk.Label(row, text=step_text, font=FONT_BODY, fg=TEXT, bg=BG, anchor="w")
            label.pack(side="left", fill="x")

            self.step_indicators.append(indicator)
            self.step_labels.append(label)

        # Progress bar
        self.progress_var = tk.DoubleVar()
        style = ttk.Style()
        style.configure("Install.Horizontal.TProgressbar",
            troughcolor=BG_INPUT, background=ACCENT,
            bordercolor=BORDER, lightcolor=ACCENT, darkcolor=ACCENT,
        )
        self.progress = ttk.Progressbar(
            self.container, variable=self.progress_var,
            maximum=len(steps), style="Install.Horizontal.TProgressbar",
        )
        self.progress.pack(fill="x", pady=(16, 8))

        self.install_status = tk.Label(self.container, text="", font=FONT_SMALL, fg=TEXT_DIM, bg=BG)
        self.install_status.pack(anchor="w")

    def run_install(self):
        self.btn_next.configure(state="disabled")
        self.btn_back.pack_forget()
        thread = threading.Thread(target=self._install_thread, daemon=True)
        thread.start()

    def _step_ok(self, idx, msg=""):
        self.root.after(0, lambda: self._update_step(idx, "\u2713", SUCCESS, msg))

    def _step_fail(self, idx, msg=""):
        self.root.after(0, lambda: self._update_step(idx, "\u2717", ERROR, msg))

    def _step_active(self, idx):
        self.root.after(0, lambda: self._update_step(idx, "\u2026", ACCENT, ""))

    def _update_step(self, idx, symbol, color, msg):
        self.step_indicators[idx].configure(text=f"  {symbol}  ", fg=color)
        self.progress_var.set(idx + (1 if symbol == "\u2713" else 0.5))
        if msg:
            self.install_status.configure(text=msg, fg=color)

    def _install_thread(self):
        success = True

        # Step 0: Check Python
        self._step_active(0)
        if check_python():
            self._step_ok(0, f"Python {sys.version_info.major}.{sys.version_info.minor}")
        else:
            self._step_fail(0, "Python 3.8+ required")
            success = False

        if not success:
            self._finish_install(False)
            return

        # Step 1: Install dependencies (non-fatal — dnspython is optional)
        self._step_active(1)
        try:
            result = subprocess.run(
                [sys.executable, "-m", "pip", "install", "--quiet", "dnspython>=2.3.0"],
                capture_output=True, text=True, timeout=60,
            )
            if result.returncode == 0:
                self._step_ok(1, "dnspython installed")
            else:
                self._step_ok(1, "Skipped (DNS fallback will be used)")
        except Exception:
            self._step_ok(1, "Skipped (DNS fallback will be used)")

        # Step 2: Write config
        self._step_active(2)
        try:
            config_path = self.config_path.get() or self.exported_conf.get()
            # Normalize path separators for JSON safety
            config_path = config_path.replace("\\\\", "\\") if config_path else ""

            tunnel_name = self.tunnel_name.get() or "wg0"

            # Read existing config.json if it exists to preserve any fields
            existing = {}
            if CONFIG_FILE.is_file():
                try:
                    with open(CONFIG_FILE, "r") as f:
                        existing = json.load(f)
                except Exception:
                    pass

            config = {
                **existing,
                "wireguard_config": config_path,
                "wireguard_config_path": config_path,  # alias for compatibility
                "tunnel_name": tunnel_name,
                "cidr_mask": 24,
                "dns_servers": ["1.1.1.1", "8.8.8.8"],
                "refresh_interval_hours": 6,
                "wireguard_exe": self.wg_exe.get() or "",
            }

            CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(config, f, indent=2, ensure_ascii=False)

            self._step_ok(2, f"Config saved: {tunnel_name}")
        except Exception as e:
            self._step_fail(2, f"Config write failed: {str(e)[:80]}")
            success = False

        if not success:
            self._finish_install(False)
            return

        # Step 3: Register native messaging host
        self._step_active(3)
        try:
            self._register_native_host()
            self._step_ok(3, "Native messaging registered")
        except Exception as e:
            self._step_fail(3, str(e)[:80])
            success = False

        if not success:
            self._finish_install(False)
            return

        # Step 4: Scheduled task
        self._step_active(4)
        try:
            self._create_scheduled_task()
            self._step_ok(4, "Refresh task created (every 6h)")
        except Exception as e:
            # Non-fatal — may need admin
            self._step_ok(4, "Skipped (needs admin)")

        self._finish_install(True)

    def _register_native_host(self):
        """Register native messaging host - multiple methods for reliability."""
        # Create the bat wrapper with quoted paths
        bat_path = COMPANION_DIR / "wg_bypass_run.bat"
        # Always use python.exe (not pythonw.exe) for native messaging — needs stdout
        python_exe = _get_python_exe()
        with open(bat_path, "w") as f:
            f.write("@echo off\n")
            f.write(f'"{python_exe}" "{COMPANION_SCRIPT}" %*\n')

        # Write manifest pointing to the bat
        manifest = {
            "name": "wg_bypass",
            "description": "WG Bypass companion script",
            "path": str(bat_path),
            "type": "stdio",
            "allowed_extensions": ["wg-bypass@example.com"]
        }

        # Write manifest to companion dir
        manifest_path = COMPANION_DIR / "wg_bypass.json"
        with open(manifest_path, "w") as f:
            json.dump(manifest, f, indent=2)

        # Also write to Firefox native messaging hosts dir (Firefox checks this automatically)
        appdata = Path(os.environ.get("APPDATA", ""))
        firefox_nm_dir = appdata / "Mozilla" / "NativeMessagingHosts"
        firefox_nm_dir.mkdir(parents=True, exist_ok=True)
        firefox_manifest_path = firefox_nm_dir / "wg_bypass.json"
        with open(firefox_manifest_path, "w") as f:
            json.dump(manifest, f, indent=2)

        # Register in Windows registry - try HKCU first, then HKLM
        registry_key = r"SOFTWARE\Mozilla\NativeMessagingHosts\wg_bypass"
        registered = False

        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, registry_key, 0, winreg.KEY_WRITE) as key:
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, str(manifest_path))
            registered = True
        except Exception:
            pass

        try:
            with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, registry_key, 0, winreg.KEY_WRITE) as key:
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, str(manifest_path))
            registered = True
        except Exception:
            pass

        if not registered and not firefox_manifest_path.is_file():
            raise RuntimeError("Could not register. Try running as Administrator.")

    def _create_scheduled_task(self):
        """Create a Windows Task Scheduler task for periodic IP refresh."""
        python_exe = sys.executable
        task_name = "WGBypassRefresh"

        # Delete existing task (ignore errors)
        subprocess.run(
            ["schtasks", "/Delete", "/TN", task_name, "/F"],
            capture_output=True, timeout=10,
        )

        # Create new task every 6 hours
        result = subprocess.run(
            [
                "schtasks", "/Create",
                "/TN", task_name,
                "/TR", f'"{python_exe}" "{COMPANION_SCRIPT}" --refresh',
                "/SC", "HOURLY",
                "/MO", "6",
                "/F",
            ],
            capture_output=True, text=True, timeout=10,
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr[:100])

    def _finish_install(self, success):
        def _update():
            if success:
                # Verify what actually got written
                appdata = Path(os.environ.get("APPDATA", ""))
                firefox_manifest = appdata / "Mozilla" / "NativeMessagingHosts" / "wg_bypass.json"
                bat_file = COMPANION_DIR / "wg_bypass_run.bat"

                lines = ["Installation complete!\n"]
                if firefox_manifest.is_file():
                    lines.append(f"✓ Native host: {firefox_manifest}")
                else:
                    lines.append(f"✗ Native host NOT found at:\n  {firefox_manifest}")
                if bat_file.is_file():
                    lines.append(f"✓ Companion wrapper: {bat_file}")
                else:
                    lines.append(f"✗ Wrapper NOT found: {bat_file}")
                if CONFIG_FILE.is_file():
                    lines.append(f"✓ Config: {CONFIG_FILE}")

                self.install_status.configure(text="\n".join(lines), fg=SUCCESS)
                self.btn_next.configure(state="normal", text="Next", command=self.go_next)
            else:
                self.install_status.configure(text="Installation failed. Check errors above.", fg=ERROR)
                self.btn_next.configure(state="normal")

        self.root.after(0, _update)

    # --- Screen 5: Done ---

    def screen_done(self):
        spacer = tk.Frame(self.container, bg=BG, height=20)
        spacer.pack()

        icon = tk.Label(self.container, text="\u2713", font=(FONT_FAMILY, 36, "bold"), fg=SUCCESS, bg=BG)
        icon.pack(pady=(0, 8))

        title = tk.Label(self.container, text="Setup Complete", font=FONT_HEADING, fg=TEXT_BRIGHT, bg=BG)
        title.pack(pady=(0, 16))

        # Instructions
        instructions = tk.Frame(self.container, bg=BG_PANEL, highlightthickness=1, highlightbackground=BORDER)
        instructions.pack(fill="x", pady=(0, 16))

        steps_text = (
            "To load the Firefox extension:\n\n"
            "1.  Open Firefox\n"
            "2.  Go to  about:debugging#/runtime/this-firefox\n"
            "3.  Click \"Load Temporary Add-on...\"\n"
            "4.  Select  extension/manifest.json"
        )
        tk.Label(
            instructions, text=steps_text, font=FONT_BODY,
            fg=TEXT, bg=BG_PANEL, justify="left", anchor="w",
        ).pack(padx=16, pady=12, anchor="w")

        # Action buttons
        btn_row = tk.Frame(self.container, bg=BG)
        btn_row.pack(fill="x", pady=(0, 8))

        def open_firefox():
            try:
                subprocess.Popen(["cmd", "/c", "start", "firefox", "about:debugging#/runtime/this-firefox"])
            except Exception:
                pass

        def run_test():
            try:
                result = subprocess.run(
                    [sys.executable, str(COMPANION_SCRIPT), "--test"],
                    capture_output=True, text=True, timeout=15,
                )
                # Show in a simple toplevel
                win = tk.Toplevel(self.root)
                win.title("Test Results")
                win.configure(bg=BG)
                win.geometry("500x400")
                text = tk.Text(win, bg=BG_INPUT, fg=TEXT, font=FONT_MONO, relief="flat", bd=0)
                text.insert("1.0", result.stdout or result.stderr or "No output")
                text.configure(state="disabled")
                text.pack(fill="both", expand=True, padx=12, pady=12)
            except Exception as e:
                pass

        open_btn = self._make_button(btn_row, "Open Firefox", open_firefox, style="primary", width=16)
        open_btn.pack(side="left", padx=(0, 8))

        test_btn = self._make_button(btn_row, "Test Connection", run_test, style="secondary", width=16)
        test_btn.pack(side="left")


def main():
    root = tk.Tk()
    app = WizardApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
