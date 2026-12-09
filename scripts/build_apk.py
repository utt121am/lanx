#!/usr/bin/env python3
"""Build and sign releases/lanx-android.apk using the installed Android SDK."""

import os
import shutil
import subprocess
import sys
import tempfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANDROID_DIR = os.path.join(REPO_ROOT, "android")
RELEASES_DIR = os.path.join(REPO_ROOT, "releases")


def find_sdk():
    for env in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        val = os.environ.get(env)
        if val and os.path.isdir(val):
            return val
    candidate = os.path.expanduser("~/Android/Sdk")
    if os.path.isdir(candidate):
        return candidate
    raise RuntimeError("Android SDK not found (set ANDROID_HOME)")


def latest_dir(parent):
    items = sorted(d for d in os.listdir(parent) if os.path.isdir(os.path.join(parent, d)))
    if not items:
        raise RuntimeError(f"No entries in {parent}")
    return os.path.join(parent, items[-1])


def main():
    sdk = find_sdk()
    platform_dir = os.path.join(sdk, "platforms", "android-34")
    if not os.path.isdir(platform_dir):
        platform_dir = latest_dir(os.path.join(sdk, "platforms"))
    android_jar = os.path.join(platform_dir, "android.jar")

    bt_dir = os.path.join(sdk, "build-tools", "35.0.0")
    if not os.path.isdir(bt_dir):
        bt_dir = latest_dir(os.path.join(sdk, "build-tools"))

    aapt2 = os.path.join(bt_dir, "aapt2")
    d8 = os.path.join(bt_dir, "d8")
    zipalign = os.path.join(bt_dir, "zipalign")
    apksigner = os.path.join(bt_dir, "apksigner")

    os.makedirs(RELEASES_DIR, exist_ok=True)
    out_apk = os.path.join(RELEASES_DIR, "lanx-android.apk")

    with tempfile.TemporaryDirectory() as work:
        res_zip = os.path.join(work, "res.zip")
        gen_dir = os.path.join(work, "gen")
        cls_dir = os.path.join(work, "cls")
        dex_dir = os.path.join(work, "dex")
        os.makedirs(gen_dir)
        os.makedirs(cls_dir)
        os.makedirs(dex_dir)

        subprocess.run(
            [aapt2, "compile", "--dir", os.path.join(ANDROID_DIR, "res"), "-o", res_zip],
            check=True,
        )

        unsigned_apk = os.path.join(work, "unsigned.apk")
        subprocess.run(
            [
                aapt2, "link",
                "-I", android_jar,
                "--manifest", os.path.join(ANDROID_DIR, "AndroidManifest.xml"),
                "--java", gen_dir,
                "-o", unsigned_apk,
                res_zip,
            ],
            check=True,
        )

        java_files = [os.path.join(ANDROID_DIR, "src", "com", "lanx", "app", "MainActivity.java")]
        for root_dir, _, files in os.walk(gen_dir):
            for fname in files:
                if fname.endswith(".java"):
                    java_files.append(os.path.join(root_dir, fname))

        subprocess.run(
            ["javac", "--release", "8", "-classpath", android_jar, "-d", cls_dir] + java_files,
            check=True,
        )

        class_files = []
        for root_dir, _, files in os.walk(cls_dir):
            for fname in files:
                if fname.endswith(".class"):
                    class_files.append(os.path.join(root_dir, fname))

        subprocess.run(
            [d8, "--min-api", "24", "--lib", android_jar, "--output", dex_dir] + class_files,
            check=True,
        )

        # Add classes.dex to unsigned_apk
        subprocess.run(["zip", "-j", unsigned_apk, os.path.join(dex_dir, "classes.dex")], check=True)

        aligned_apk = os.path.join(work, "aligned.apk")
        subprocess.run([zipalign, "-f", "-p", "4", unsigned_apk, aligned_apk], check=True)

        keystore = os.path.join(work, "debug.keystore")
        subprocess.run(
            [
                "keytool", "-genkeypair", "-v",
                "-keystore", keystore,
                "-storepass", "android",
                "-alias", "lanx",
                "-keypass", "android",
                "-keyalg", "RSA",
                "-keysize", "2048",
                "-validity", "10000",
                "-dname", "CN=LanX,O=LanX,C=US",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        subprocess.run(
            [
                apksigner, "sign",
                "--v4-signing-enabled", "false",
                "--ks", keystore,
                "--ks-pass", "pass:android",
                "--ks-key-alias", "lanx",
                "--key-pass", "pass:android",
                "--out", out_apk,
                aligned_apk,
            ],
            check=True,
        )
        subprocess.run([apksigner, "verify", out_apk], check=True)

    print("Built and verified:", out_apk, f"({os.path.getsize(out_apk)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
