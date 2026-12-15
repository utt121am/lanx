"""Pure-Python multi-OS package, Debian .deb, and zipapp executable builder."""

import base64
import hashlib
import io
import os
import pkgutil
import tarfile
import threading
import zipfile

from .assets import UI_DIR
from .config import PACKAGE_VERSION
from .utils import is_path_within

CORE_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(CORE_DIR)

NATIVE_EXT_MAP = {
    ".exe": ("windows", "Windows Native Executable (.exe)"),
    ".msi": ("windows", "Windows MSI Installer"),
    ".appimage": ("linux", "Linux AppImage (standalone)"),
    ".rpm": ("linux", "Fedora / RHEL RPM Package"),
    ".deb": ("linux", "Debian / Ubuntu Package"),
    ".dmg": ("macos", "macOS Disk Image (.dmg)"),
    ".pkg": ("macos", "macOS Installer Package (.pkg)"),
    ".apk": ("android", "Android APK"),
}

_LANX_PY_ENTRY = (
    "#!/usr/bin/env python3\n"
    '"""LanX v3 - zero-dependency peer-to-peer LAN file sharing and chat."""\n\n'
    "import sys\n"
    "from lanx_core.cli import main\n\n"
    'if __name__ == "__main__":\n'
    "    sys.exit(main())\n"
).encode("utf-8")

_PYPROJECT_FALLBACK = (
    '[build-system]\nrequires = ["setuptools>=68"]\nbuild-backend = "setuptools.build_meta"\n\n'
    '[project]\nname = "lanx"\nversion = "' + PACKAGE_VERSION + '"\n'
    'description = "Fast, zero-dependency peer-to-peer LAN file sharing and chat"\n'
    'requires-python = ">=3.8"\n\n'
    '[project.scripts]\nlanx = "lanx_core.cli:main"\n\n'
    '[tool.setuptools.packages.find]\ninclude = ["lanx_core*"]\n\n'
    '[tool.setuptools.package-data]\nlanx_core = ["ui/*"]\n'
).encode("utf-8")

_CORE_MODULES = (
    "__init__.py", "assets.py", "autostart.py", "cli.py", "config.py", "crypto.py",
    "downloader.py", "net.py", "packager.py", "portal.py", "qr.py", "server.py",
    "state.py", "transfer.py", "utils.py",
)
_UI_FILES = ("app.js", "index.html", "portal.html", "portal.js", "style.css")


def _collect_core_files():
    """Return [(archive_path, bytes, mode), ...] for lanx_core/ and lanx_core/ui/."""
    items = []
    if os.path.isdir(CORE_DIR):
        for fname in sorted(os.listdir(CORE_DIR)):
            if fname.endswith(".py") and not fname.startswith("."):
                fpath = os.path.join(CORE_DIR, fname)
                if os.path.isfile(fpath):
                    with open(fpath, "rb") as handle:
                        items.append((f"lanx_core/{fname}", handle.read(), 0o644))
    else:
        for fname in _CORE_MODULES:
            data = pkgutil.get_data("lanx_core", fname)
            if data is not None:
                items.append((f"lanx_core/{fname}", data, 0o644))

    if os.path.isdir(UI_DIR):
        for fname in sorted(os.listdir(UI_DIR)):
            if not fname.startswith("."):
                fpath = os.path.join(UI_DIR, fname)
                if os.path.isfile(fpath):
                    with open(fpath, "rb") as handle:
                        items.append((f"lanx_core/ui/{fname}", handle.read(), 0o644))
    else:
        for fname in _UI_FILES:
            data = pkgutil.get_data("lanx_core", f"ui/{fname}")
            if data is not None:
                items.append((f"lanx_core/ui/{fname}", data, 0o644))
    return items


def _pyproject_bytes():
    path = os.path.join(REPO_ROOT, "pyproject.toml")
    if os.path.isfile(path):
        with open(path, "rb") as handle:
            return handle.read()
    return _PYPROJECT_FALLBACK


def _release_apk_entry():
    """Return [('releases/lanx-android.apk', bytes, 0o644)] when the APK exists."""
    for root in (REPO_ROOT, os.getcwd()):
        apk_path = os.path.join(root, "releases", "lanx-android.apk")
        if os.path.isfile(apk_path) and not os.path.islink(apk_path):
            with open(apk_path, "rb") as handle:
                return [("releases/lanx-android.apk", handle.read(), 0o644)]
    return []


def _zip_bytes(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, data, mode in entries:
            info = zipfile.ZipInfo(arcname, date_time=(2026, 1, 1, 0, 0, 0))
            info.external_attr = (mode & 0xFFFF) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)
    return buf.getvalue()


def _tar_gz_bytes(entries, prefix="", include_dirs=False):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz", format=tarfile.USTAR_FORMAT) as tf:
        if include_dirs:
            seen_dirs = set()
            root_name = prefix.rstrip("/") or "."
            dirs_to_add = [root_name]
            for arcname, _, _ in entries:
                parts = arcname.split("/")[:-1]
                cur = []
                for part in parts:
                    cur.append(part)
                    dirs_to_add.append(prefix + "/".join(cur))
            for dname in dirs_to_add:
                if dname in seen_dirs:
                    continue
                seen_dirs.add(dname)
                dinfo = tarfile.TarInfo(name=dname if dname == "." else dname.rstrip("/") + "/")
                dinfo.type = tarfile.DIRTYPE
                dinfo.mode = 0o755
                dinfo.mtime = 1767225600
                dinfo.uid = 0
                dinfo.gid = 0
                dinfo.uname = "root"
                dinfo.gname = "root"
                tf.addfile(dinfo)

        for arcname, data, mode in entries:
            info = tarfile.TarInfo(name=prefix + arcname)
            info.size = len(data)
            info.mode = mode
            info.mtime = 1767225600
            info.uid = 0
            info.gid = 0
            info.uname = "root"
            info.gname = "root"
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _ar_archive(members):
    """Build a Unix ar archive (used for Debian .deb packages)."""
    out = bytearray(b"!<arch>\n")
    for name, data, mode in members:
        header = (
            f"{name:<16}"
            f"{0:<12}"
            f"{0:<6}"
            f"{0:<6}"
            f"{mode:<8o}"
            f"{len(data):<10}"
            "`\n"
        ).encode("ascii")
        out.extend(header)
        out.extend(data)
        if len(data) % 2 == 1:
            out.append(0x0A)
    return bytes(out)


def build_zipapp():
    """Build a single-file executable Python zipapp (lanx.pyz)."""
    main_py = (
        "import sys\n"
        "from lanx_core.cli import main\n"
        "sys.exit(main())\n"
    ).encode("utf-8")
    raw_zip = _zip_bytes([("__main__.py", main_py, 0o644)] + _collect_core_files())
    return b"#!/usr/bin/env python3\n" + raw_zip


def build_wheel():
    """Build a standard PEP 427 Python wheel (lanx-3.0.0-py3-none-any.whl)."""
    dist_info = f"lanx-{PACKAGE_VERSION}.dist-info"
    entries = list(_collect_core_files())

    metadata = (
        f"Metadata-Version: 2.1\n"
        f"Name: lanx\n"
        f"Version: {PACKAGE_VERSION}\n"
        f"Summary: Fast, zero-dependency peer-to-peer LAN file sharing and chat\n"
        f"Requires-Python: >=3.8\n"
    ).encode("utf-8")
    wheel_meta = (
        "Wheel-Version: 1.0\n"
        "Generator: lanx-packager\n"
        "Root-Is-Purelib: true\n"
        "Tag: py3-none-any\n"
    ).encode("utf-8")
    entry_points = "[console_scripts]\nlanx = lanx_core.cli:main\n".encode("utf-8")

    entries.append((f"{dist_info}/METADATA", metadata, 0o644))
    entries.append((f"{dist_info}/WHEEL", wheel_meta, 0o644))
    entries.append((f"{dist_info}/entry_points.txt", entry_points, 0o644))

    record_lines = []
    for arcname, data, _ in entries:
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode("ascii")
        record_lines.append(f"{arcname},sha256={digest},{len(data)}")
    record_lines.append(f"{dist_info}/RECORD,,")
    entries.append((f"{dist_info}/RECORD", ("\n".join(record_lines) + "\n").encode("utf-8"), 0o644))
    return _zip_bytes(entries)


def build_deb():
    """Build a standard Debian/Ubuntu .deb package in pure Python."""
    core_files = _collect_core_files()

    bin_launcher = (
        "#!/bin/sh\n"
        'exec python3 /usr/lib/lanx/lanx.py "$@"\n'
    ).encode("utf-8")

    desktop_entry = (
        "[Desktop Entry]\n"
        "Name=LanX\n"
        "Comment=Peer-to-peer LAN file sharing and chat\n"
        "Exec=/usr/bin/lanx\n"
        "Terminal=true\n"
        "Type=Application\n"
        "Categories=Network;FileTransfer;\n"
    ).encode("utf-8")

    data_entries = [("usr/lib/lanx/lanx.py", _LANX_PY_ENTRY, 0o755)]
    for arcname, data, mode in core_files + _release_apk_entry():
        data_entries.append((f"usr/lib/lanx/{arcname}", data, mode))
    data_entries.append(("usr/bin/lanx", bin_launcher, 0o755))
    data_entries.append(("usr/share/applications/lanx.desktop", desktop_entry, 0o644))

    installed_kb = max(1, sum(len(d) for _, d, _ in data_entries) // 1024)
    md5_lines = [
        f"{hashlib.md5(data).hexdigest()}  {arcname}"
        for arcname, data, _ in data_entries
    ]
    md5sums_bytes = ("\n".join(md5_lines) + "\n").encode("utf-8")

    control_txt = (
        f"Package: lanx\n"
        f"Version: {PACKAGE_VERSION}\n"
        f"Architecture: all\n"
        f"Maintainer: LanX <lanx@localhost>\n"
        f"Installed-Size: {installed_kb}\n"
        f"Depends: python3 (>= 3.8)\n"
        f"Section: net\n"
        f"Priority: optional\n"
        f"Homepage: https://github.com/utt121am/lanx\n"
        f"Description: Peer-to-peer LAN file sharing and chat\n"
        f" Zero-dependency LAN file sharing, mesh gossip, QR phone pairing,\n"
        f" parallel chunked transfers, and web UI.\n"
    ).encode("utf-8")

    control_tar = _tar_gz_bytes(
        [("control", control_txt, 0o644), ("md5sums", md5sums_bytes, 0o644)],
        prefix="./",
        include_dirs=True,
    )
    data_tar = _tar_gz_bytes(data_entries, prefix="./", include_dirs=True)
    return _ar_archive([
        ("debian-binary", b"2.0\n", 0o100644),
        ("control.tar.gz", control_tar, 0o100644),
        ("data.tar.gz", data_tar, 0o100644),
    ])


def _win_bat():
    return (
        "@echo off\r\n"
        "setlocal\r\n"
        "where py >nul 2>nul && (py -3 \"%~dp0lanx.py\" %* & goto :eof)\r\n"
        "where python >nul 2>nul && (python \"%~dp0lanx.py\" %* & goto :eof)\r\n"
        "echo Python 3 is required. Run: winget install -e --id Python.Python.3.12\r\n"
        "pause\r\n"
    ).encode("utf-8")


def _win_ps1(portal_origin):
    return (
        '$ErrorActionPreference = "Stop"\r\n'
        f'$Portal = "{portal_origin}"\r\n'
        '$InstallDir = Join-Path $env:LOCALAPPDATA "LanX"\r\n'
        '$BinDir = Join-Path $InstallDir "bin"\r\n'
        '$ZipPath = Join-Path $env:TEMP "lanx-windows.zip"\r\n'
        'Write-Host "Downloading LanX from $Portal ..."\r\n'
        'Invoke-WebRequest -Uri "$Portal/download/lanx-windows.zip" -OutFile $ZipPath\r\n'
        'if (Test-Path $InstallDir) { Remove-Item $InstallDir -Recurse -Force }\r\n'
        'Expand-Archive -Path $ZipPath -DestinationPath $InstallDir -Force\r\n'
        'Remove-Item $ZipPath -Force\r\n'
        'New-Item -ItemType Directory -Force -Path $BinDir | Out-Null\r\n'
        '$CmdPath = Join-Path $BinDir "lanx.cmd"\r\n'
        'Set-Content -Path $CmdPath -Value "@echo off`r`ncall `"$InstallDir\\Run-LanX.bat`" %*"\r\n'
        '$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")\r\n'
        'if ($UserPath -notlike "*$BinDir*") {\r\n'
        '  [Environment]::SetEnvironmentVariable("Path", "$UserPath;$BinDir", "User")\r\n'
        '  $env:Path += ";$BinDir"\r\n'
        '}\r\n'
        'if (-not (Get-Command py -ErrorAction SilentlyContinue) -and -not (Get-Command python -ErrorAction SilentlyContinue)) {\r\n'
        '  if (Get-Command winget -ErrorAction SilentlyContinue) {\r\n'
        '    Write-Host "Installing Python 3 via winget..."\r\n'
        '    winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements\r\n'
        '  }\r\n'
        '}\r\n'
        'Write-Host "LanX installed to $InstallDir. Launching now..."\r\n'
        '& $CmdPath\r\n'
    ).encode("utf-8")


def _linux_install_sh(portal_origin):
    return (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        f'PORTAL="{portal_origin}"\n'
        'INSTALL_DIR="${HOME}/.local/share/lanx"\n'
        'BIN_DIR="${HOME}/.local/bin"\n'
        'TMP_TGZ="$(mktemp)"\n'
        'trap \'rm -f "$TMP_TGZ"\' EXIT\n'
        'echo "Downloading LanX from $PORTAL ..."\n'
        'curl -fsSL "$PORTAL/download/lanx-linux.tar.gz" -o "$TMP_TGZ"\n'
        'rm -rf "$INSTALL_DIR"\n'
        'mkdir -p "$INSTALL_DIR" "$BIN_DIR"\n'
        'tar -xzf "$TMP_TGZ" -C "$INSTALL_DIR"\n'
        'cat > "$BIN_DIR/lanx" <<EOF\n'
        '#!/usr/bin/env bash\n'
        'exec python3 "$HOME/.local/share/lanx/lanx.py" "$@"\n'
        "EOF\n"
        'chmod +x "$BIN_DIR/lanx"\n'
        'echo "Installed LanX to $BIN_DIR/lanx"\n'
        'case ":$PATH:" in *":$BIN_DIR:"*) ;; *) echo "Add $BIN_DIR to PATH: export PATH=\\"$BIN_DIR:\\$PATH\\"" ;; esac\n'
        'exec "$BIN_DIR/lanx" "$@"\n'
    ).encode("utf-8")


def _mac_command():
    return (
        "#!/usr/bin/env bash\n"
        'cd "$(dirname "$0")"\n'
        'exec python3 "./lanx.py" "$@"\n'
    ).encode("utf-8")


def _mac_install_sh(portal_origin):
    return (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        f'PORTAL="{portal_origin}"\n'
        'INSTALL_DIR="${HOME}/Applications/LanX"\n'
        'BIN_DIR="${HOME}/.local/bin"\n'
        'TMP_ZIP="$(mktemp -t lanx.XXXXXX.zip)"\n'
        'trap \'rm -f "$TMP_ZIP"\' EXIT\n'
        'echo "Downloading LanX from $PORTAL ..."\n'
        'curl -fsSL "$PORTAL/download/lanx-macos.zip" -o "$TMP_ZIP"\n'
        'rm -rf "$INSTALL_DIR"\n'
        'mkdir -p "$INSTALL_DIR" "$BIN_DIR"\n'
        'unzip -q "$TMP_ZIP" -d "$INSTALL_DIR"\n'
        'chmod +x "$INSTALL_DIR/LanX.command"\n'
        'cat > "$BIN_DIR/lanx" <<EOF\n'
        '#!/usr/bin/env bash\n'
        'exec python3 "$HOME/Applications/LanX/lanx.py" "$@"\n'
        "EOF\n"
        'chmod +x "$BIN_DIR/lanx"\n'
        'echo "Installed LanX to $INSTALL_DIR (or run $BIN_DIR/lanx)"\n'
        'exec "$BIN_DIR/lanx" "$@"\n'
    ).encode("utf-8")


def _termux_install_sh(portal_origin):
    return (
        "#!/data/data/com.termux/files/usr/bin/bash\n"
        "set -euo pipefail\n"
        f'PORTAL="{portal_origin}"\n'
        'command -v python3 >/dev/null 2>&1 || pkg install -y python\n'
        'command -v curl >/dev/null 2>&1 || pkg install -y curl\n'
        'INSTALL_DIR="$HOME/.lanx-app"\n'
        'TMP_TGZ="$(mktemp)"\n'
        'trap \'rm -f "$TMP_TGZ"\' EXIT\n'
        'curl -fsSL "$PORTAL/download/lanx-linux.tar.gz" -o "$TMP_TGZ"\n'
        'rm -rf "$INSTALL_DIR"\n'
        'mkdir -p "$INSTALL_DIR"\n'
        'tar -xzf "$TMP_TGZ" -C "$INSTALL_DIR"\n'
        'cat > "$PREFIX/bin/lanx" <<EOF\n'
        '#!/data/data/com.termux/files/usr/bin/bash\n'
        'exec python3 "$HOME/.lanx-app/lanx.py" --no-browser "$@"\n'
        "EOF\n"
        'chmod +x "$PREFIX/bin/lanx"\n'
        'echo "Installed! Start LanX with: lanx --downloads $HOME/LanX"\n'
    ).encode("utf-8")


class PortalPackager:
    """Builds, caches, and serves OS-specific LanX installers & executables."""

    def __init__(self):
        self._caches = {}
        self._lock = threading.Lock()

    def _scan_native_files(self):
        found = {}
        roots = []
        for candidate in (REPO_ROOT, os.getcwd()):
            norm = os.path.abspath(candidate)
            if norm not in roots:
                roots.append(norm)
        for root in roots:
            for folder_name in ("releases", "dist"):
                folder = os.path.join(root, folder_name)
                if not os.path.isdir(folder) or os.path.islink(folder):
                    continue
                for fname in sorted(os.listdir(folder)):
                    if fname.startswith(".") or fname in found:
                        continue
                    fpath = os.path.join(folder, fname)
                    if not is_path_within(folder, fpath) or not os.path.isfile(fpath):
                        continue
                    ext = os.path.splitext(fname)[1].lower()
                    if ext in NATIVE_EXT_MAP:
                        os_id, desc = NATIVE_EXT_MAP[ext]
                        found[fname] = (fpath, os_id, desc, os.path.getsize(fpath))
                    elif fname == "lanx" and os.access(fpath, os.X_OK):
                        found[fname] = (fpath, "linux", "Linux Native Executable (standalone)", os.path.getsize(fpath))
        return found

    def _build_generated(self, portal_origin):
        with self._lock:
            cached = self._caches.get(portal_origin)
            if cached:
                return cached
            built = self._build_generated_unlocked(portal_origin)
            if len(self._caches) >= 8:
                oldest = next(iter(self._caches))
                self._caches.pop(oldest, None)
            self._caches[portal_origin] = built
            return built

    def _build_generated_unlocked(self, portal_origin):

        core = _collect_core_files()
        pyproject = _pyproject_bytes()
        base_entries = [("lanx.py", _LANX_PY_ENTRY, 0o755), ("pyproject.toml", pyproject, 0o644)] + core
        bundle_entries = base_entries + _release_apk_entry()

        win_ps1 = _win_ps1(portal_origin)
        linux_sh = _linux_install_sh(portal_origin)
        mac_sh = _mac_install_sh(portal_origin)
        termux_sh = _termux_install_sh(portal_origin)
        pyz_bytes = build_zipapp()

        artifacts = {
            f"lanx_{PACKAGE_VERSION}_all.deb": (
                build_deb(), "application/vnd.debian.binary-package",
                "linux", "Debian / Ubuntu (.deb)",
                f"sudo dpkg -i lanx_{PACKAGE_VERSION}_all.deb",
            ),
            "lanx.pyz": (
                pyz_bytes, "application/octet-stream",
                "linux", "Single-File Executable (lanx.pyz)",
                "chmod +x lanx.pyz && ./lanx.pyz",
            ),
            "lanx-linux.tar.gz": (
                _tar_gz_bytes(bundle_entries + [
                    ("lanx.sh", b"#!/usr/bin/env bash\nexec python3 \"$(dirname \"$0\")/lanx.py\" \"$@\"\n", 0o755),
                ]),
                "application/gzip",
                "linux", "Linux Portable (.tar.gz)",
                "tar -xzf lanx-linux.tar.gz && ./lanx.sh",
            ),
            "install-lanx.sh": (
                linux_sh, "text/x-shellscript; charset=utf-8",
                "linux", "Linux One-Line Installer (.sh)",
                f"curl -fsSL {portal_origin}/download/install-lanx.sh | bash",
            ),
            "lanx-windows.zip": (
                _zip_bytes(bundle_entries + [
                    ("Run-LanX.bat", _win_bat(), 0o755),
                    ("Install-LanX.ps1", win_ps1, 0o644),
                ]),
                "application/zip",
                "windows", "Windows Portable (.zip + Run-LanX.bat)",
                "Unzip and double-click Run-LanX.bat (uses Python 3)",
            ),
            "install-lanx.ps1": (
                win_ps1, "text/plain; charset=utf-8",
                "windows", "Windows PowerShell Installer (.ps1)",
                f"irm {portal_origin}/download/install-lanx.ps1 | iex",
            ),
            "lanx-macos.zip": (
                _zip_bytes(bundle_entries + [("LanX.command", _mac_command(), 0o755)]),
                "application/zip",
                "macos", "macOS Portable (.zip + LanX.command)",
                "Unzip and double-click LanX.command (or run python3 lanx.py)",
            ),
            "install-lanx-mac.sh": (
                mac_sh, "text/x-shellscript; charset=utf-8",
                "macos", "macOS Terminal Installer (.sh)",
                f"curl -fsSL {portal_origin}/download/install-lanx-mac.sh | bash",
            ),
            "install-lanx-termux.sh": (
                termux_sh, "text/x-shellscript; charset=utf-8",
                "android", "Android Termux Full Node (.sh)",
                f"curl -fsSL {portal_origin}/download/install-lanx-termux.sh | bash",
            ),
            f"lanx-{PACKAGE_VERSION}-py3-none-any.whl": (
                build_wheel(), "application/zip",
                "python", "Python Wheel (.whl)",
                f"pip install {portal_origin}/download/lanx-{PACKAGE_VERSION}-py3-none-any.whl",
            ),
            "lanx-executable.pyz": (
                pyz_bytes, "application/octet-stream",
                "python", "Universal Single-File Executable (.pyz)",
                "python3 lanx-executable.pyz (or double-click on Windows)",
            ),
            "lanx-source.zip": (
                _zip_bytes(base_entries), "application/zip",
                "python", "Universal Source Bundle (.zip)",
                f"pipx install {portal_origin}/download/lanx-source.zip",
            ),
        }

        return {
            fname: {
                "filename": fname,
                "data": data,
                "size": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "content_type": ctype,
                "os": os_id,
                "title": title,
                "note": note,
                "native": False,
            }
            for fname, (data, ctype, os_id, title, note) in artifacts.items()
        }

    def list_packages(self, portal_origin):
        generated = self._build_generated(portal_origin)
        items = [{
            "filename": meta["filename"],
            "size": meta["size"],
            "sha256": meta["sha256"],
            "os": meta["os"],
            "title": meta["title"],
            "note": meta["note"],
            "native": False,
            "url": f"/download/{meta['filename']}",
        } for meta in generated.values()]

        for fname, (fpath, os_id, desc, size) in self._scan_native_files().items():
            ext = os.path.splitext(fname)[1].lower()
            note = ("Open on Android to install LanX (Wi-Fi host discovery, upload & download)"
                    if ext == ".apk" else "Pre-built native standalone executable")
            with open(fpath, "rb") as handle:
                sha = hashlib.sha256(handle.read()).hexdigest()
            items.insert(0, {
                "filename": fname,
                "size": size,
                "sha256": sha,
                "os": os_id,
                "title": desc,
                "note": note,
                "native": True,
                "url": f"/download/{fname}",
            })
        return items

    def get_artifact(self, filename, portal_origin):
        generated = self._build_generated(portal_origin)
        if filename in generated:
            meta = generated[filename]
            return meta["data"], meta["content_type"], meta["filename"]
        native = self._scan_native_files()
        if filename in native:
            fpath, _, _, _ = native[filename]
            ext = os.path.splitext(filename)[1].lower()
            ctype = "application/vnd.android.package-archive" if ext == ".apk" else "application/octet-stream"
            with open(fpath, "rb") as handle:
                return handle.read(), ctype, filename
        return None, None, None
