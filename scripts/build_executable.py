#!/usr/bin/env python3
"""Optional builder for a standalone LanX executable in dist/.

Uses PyInstaller (when installed) to produce a fully self-contained native
executable with no Python requirement, or falls back to --zipapp to produce
a single-file Python zipapp executable (dist/lanx.pyz).
"""

import argparse
import os
import shutil
import subprocess
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

from lanx_core.packager import build_zipapp


def main():
    parser = argparse.ArgumentParser(description="Build an optional LanX executable in dist/.")
    parser.add_argument("--zipapp", action="store_true",
                        help="Build pure-Python single-file dist/lanx.pyz without PyInstaller")
    args = parser.parse_args()

    dist_dir = os.path.join(REPO_ROOT, "dist")
    os.makedirs(dist_dir, exist_ok=True)

    pyinstaller = shutil.which("pyinstaller")
    if not args.zipapp and pyinstaller:
        sep = ";" if os.name == "nt" else ":"
        ui_src = os.path.join(REPO_ROOT, "lanx_core", "ui")
        cmd = [
            pyinstaller,
            "--onefile",
            "--name", "lanx",
            "--distpath", dist_dir,
            "--add-data", f"{ui_src}{sep}lanx_core/ui",
            os.path.join(REPO_ROOT, "lanx.py"),
        ]
        print("Building native standalone executable:", " ".join(cmd))
        return subprocess.call(cmd, cwd=REPO_ROOT)

    if not args.zipapp:
        print("PyInstaller not found; building pure-Python single-file zipapp (dist/lanx.pyz)...")
    out_path = os.path.join(dist_dir, "lanx.pyz")
    with open(out_path, "wb") as handle:
        handle.write(build_zipapp())
    os.chmod(out_path, 0o755)
    print("Built:", out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
