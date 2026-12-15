"""Cross-platform login autostart helpers (Linux XDG, macOS LaunchAgents, Windows Startup)."""

import os
import re
import shlex
import shutil
import sys


def autostart_dir():
    """Return the platform directory for login autostart entries, or '' if unsupported."""
    if sys.platform.startswith("win"):
        appdata = os.environ.get("APPDATA")
        if appdata:
            return os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs", "Startup")
        return ""
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/LaunchAgents")
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "autostart")


def autostart_path():
    """Return the full path of LanX's autostart file, or '' if unsupported."""
    base = autostart_dir()
    if not base:
        return ""
    if sys.platform == "darwin":
        return os.path.join(base, "com.lanx.app.plist")
    if sys.platform.startswith("win"):
        return os.path.join(base, "LanX.cmd")
    return os.path.join(base, "lanx.desktop")


def _repo_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def build_command(state):
    """Build the relaunch command for login autostart (passcode is not persisted)."""
    repo_root = _repo_root()
    lanx_py = os.path.join(repo_root, "lanx.py")
    exe = sys.executable or "python3"
    argv0 = os.path.abspath(sys.argv[0]) if sys.argv and sys.argv[0] else ""

    if os.path.isfile(lanx_py):
        cmd = [exe, "-u", lanx_py]
    elif argv0.endswith(".pyz") and os.path.isfile(argv0):
        cmd = [exe, "-u", argv0]
    else:
        cmd = [shutil.which("lanx") or "lanx"]

    cmd += ["--no-browser", "--downloads", state.data_dir]
    if getattr(state, "name", None):
        cmd += ["--name", str(state.name)]
    if getattr(state, "port", None):
        cmd += ["--port", str(int(state.port))]
    if getattr(state, "portal_port", None):
        cmd += ["--portal-port", str(int(state.portal_port))]
    elif getattr(state, "no_portal", False):
        cmd += ["--no-portal"]
    if getattr(state, "discovery_port", None):
        cmd += ["--discovery-port", str(int(state.discovery_port))]
    return cmd


def is_enabled():
    """Return True if login autostart is currently configured and enabled."""
    path = autostart_path()
    if not path or not os.path.exists(path):
        return False
    if not sys.platform.startswith("win") and sys.platform != "darwin":
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as handle:
                txt = handle.read()
        except OSError:
            return True
        hidden = re.search(r"(?im)^Hidden\s*=\s*(true|false)\s*$", txt)
        if hidden and hidden.group(1).lower() == "true":
            return False
        gnome = re.search(r"(?im)^X-GNOME-Autostart-enabled\s*=\s*(true|false)\s*$", txt)
        if gnome:
            return gnome.group(1).lower() == "true"
        return True
    return True


def get_status():
    """Return autostart status payload for the settings UI."""
    path = autostart_path()
    return {
        "ok": True,
        "enabled": is_enabled(),
        "path": path,
        "supported": bool(path),
    }


def _xml_escape(text):
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def set_enabled(enabled, state):
    """Enable or disable login autostart and return status metadata."""
    path = autostart_path()
    if not path:
        raise RuntimeError("Autostart is not supported on this platform")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not enabled:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        return {"ok": True, "enabled": False, "path": path}

    cmd = build_command(state)
    if sys.platform == "darwin":
        prog_args = "".join(f"        <string>{_xml_escape(arg)}</string>\n" for arg in cmd)
        content = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
            '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0"><dict>\n'
            "  <key>Label</key><string>com.lanx.app</string>\n"
            "  <key>ProgramArguments</key><array>\n"
            f"{prog_args}"
            "  </array>\n"
            "  <key>RunAtLoad</key><true/>\n"
            "  <key>KeepAlive</key><false/>\n"
            "</dict></plist>\n"
        )
    elif sys.platform.startswith("win"):
        quoted = " ".join('"%s"' % str(arg).replace('"', "") for arg in cmd)
        content = '@echo off\r\nstart "" ' + quoted + "\r\n"
    else:
        exec_line = " ".join(shlex.quote(str(arg)) for arg in cmd)
        repo_root = _repo_root()
        work_dir = repo_root if os.path.isdir(repo_root) else state.data_dir
        content = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Version=1.0\n"
            "Name=LanX\n"
            "Comment=Start LanX automatically at login\n"
            f"Path={work_dir}\n"
            f"Exec={exec_line}\n"
            "Terminal=false\n"
            "X-GNOME-Autostart-enabled=true\n"
        )

    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content)
    try:
        os.chmod(path, 0o700 if sys.platform.startswith("win") else 0o644)
    except OSError:
        pass
    return {"ok": True, "enabled": True, "path": path, "command": cmd}
