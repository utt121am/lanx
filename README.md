# LanX

Fast, zero-dependency peer-to-peer file sharing and chat over your local network (LAN / Wi-Fi). No internet, no cloud, no account, no `pip install` — just Python 3.

Run LanX on your computers, connect devices over the LAN (or pair a phone by scanning a QR code), share files with fine-grained visibility, and download files straight to any folder you choose.

---

## Features

- **Zero external dependencies** — built entirely with the Python 3 standard library (`lanx.py`, `lanx_core/`, `ui/`).
- **Automatic LAN discovery** — devices on the same network discover each other automatically via UDP broadcast and multicast (`239.255.42.99:45231`).
- **Connected mesh & visibility control** — upload files into **My library** as `private`, `public`, or shared with `selected` users.
- **Custom download path & folder browser** — choose a custom destination folder and filename before saving any file, browse/create folders directly from the web UI, set a default download folder in **Settings**, or stream directly in the browser (ideal for phones).
- **Parallel chunked transfers & SHA-256 verification** — files larger than 1 MB are transferred in up to 6 parallel 256 KB chunks and checksum-verified with SHA-256 before being finalized.
- **Built-in QR code phone pairing** — generate an SVG QR code (Versions 1–15, ECC Level L) so phones on the same Wi-Fi can join from their browser with one scan.
- **Network chat** — real-time messaging across connected peers.
- **Passcode isolation** — devices using a different passcode cannot see your device or access your shared files.
- **Persistent state** — device ID, connections, library metadata, download history, and settings are saved atomically in `.lanx_state.json`.
- **Light / Dark theme** — toggleable in the web UI.

---

## Requirements

- **Python 3.7+** (tested on Python 3.12)
- Devices on the same LAN / Wi-Fi subnet with **client / AP isolation disabled**
- Firewall allowing:
  - **UDP `45231`** (device discovery)
  - **TCP `8321`** (web UI & file transfers; auto-increments if busy)

---

## Quick Start

Clone or download this repository (keep `lanx.py`, `lanx_core/`, and `ui/` in the same folder) and run:

```bash
python3 lanx.py
```

You will see output similar to:

```text
  ==========================================================
  LanX v3.0 is running
  Open this address: http://127.0.0.1:8321
  Device: my-laptop   LAN IP: 192.168.1.12   Passcode: (none)
  Library folder: /path/to/LanX/received/library
  Downloads folder: /path/to/LanX/received
  Press Ctrl+C to stop
  ==========================================================
```

A browser tab opens automatically. Start LanX on a second device on the same network, or click **QR connect** in the header to pair a phone.

---

## How to Use

### 1. Connect devices
- **Computer to computer**: Nearby devices appear under **Connections**. Click **Connect**, then click **Accept** on the other device.
- **Phone via QR code**: Click **QR connect** in the header and scan the QR code with your phone camera. The phone joins the network directly in its mobile browser.

### 2. Share files
1. Drag and drop files onto **My library** (or click **Choose files** / **Choose folder**).
2. Uploaded files start as `private`.
3. Switch any file to **Public** (visible to all connected members) or **Selected users** (pick specific devices or paired phones).
4. Downloaded files can also be re-shared into your library with the **Share** button under **Downloads**.

### 3. Download to a chosen path
1. Click **Download** on any file in **Network files**.
2. In the **Save file** dialog:
   - Edit **Save to folder** or click **Browse** to navigate directories, jump to `Default`, `Home`, `Downloads`, `Desktop`, or `Documents`, or create a new folder.
   - Optionally customize the **File name**.
   - Click **Save to path** to download in parallel chunks to that exact location, or **Download in browser** to save directly through your browser/phone.
3. You can also set your persistent **Default save folder** in **Settings** or from the **Network files** toolbar.

### 4. Lock down with a passcode
Run all devices in your group with the same passcode:

```bash
python3 lanx.py --passcode my-secret-code
```

You can also change the device name, passcode, and default download folder at any time in **Settings**.

---

## Command-Line Options

| Option | Default | Description |
| --- | --- | --- |
| `--name NAME` | Hostname | Display name visible to other devices |
| `--port PORT` | `8321` | HTTP web UI & transfer port (auto-increments up to +29 if busy) |
| `--discovery-port PORT` | `45231` | UDP discovery port (must match across all devices) |
| `--downloads DIR` | `./received` | Base folder for `library/`, `.lanx_state.json`, and default downloads |
| `--passcode CODE` | `""` | Shared network passcode |
| `--no-browser` | `false` | Do not open a browser tab automatically on startup |
| `--verbose` | `false` | Log HTTP requests to stderr |

---

## Architecture & How It Works

1. **Discovery (`discovery_sender` / `discovery_receiver`)**: Every 2 seconds, each node broadcasts its `id`, `name`, `port`, timestamp, nonce, and an HMAC-SHA256 signature derived from the PBKDF2 passcode key over UDP broadcast (`255.255.255.255` + subnet broadcast) and multicast (`239.255.42.99`). The passcode key itself is never sent on the wire, and peers expire from the nearby list after 7 seconds without a beacon.
2. **Authenticated Handshake & Mesh Gossip (`gossip_loop`)**: Connecting peers perform an authenticated 2048-bit Diffie-Hellman key exchange (`/connection/request` and `/connection/accepted`) to derive a unique pairwise HMAC-SHA256 key. Every 3 seconds, connected peers exchange signed gossip with known members, neighbor adjacency, deleted-file tombstones, and catalog entries visible to each peer.
3. **Chunked Parallel Transfer (`download_file`)**:
   - Requests `/api/file-manifest` from the host peer using pairwise HMAC-SHA256 request signing and replay protection.
   - Files `<= 1 MB` are fetched as a single chunk; larger files are split into up to 6 concurrent `/api/file-chunk` downloads.
   - Once all chunks finish, the full file SHA-256 is verified before moving it to the user-selected destination path.
4. **QR Pairing & Admin Access**: `/api/qr` generates a single-use token (valid for 10 minutes) and renders a pure-Python SVG QR code (`lanx_core/qr.py`), pairing mobile browsers via `/api/qr-connect` and an `HttpOnly; SameSite=Strict` signed `lanx_sess` cookie. Remote admin access uses the printed `?unlock=` secret with brute-force rate limiting.

---

## Project Layout

```text
LanX/
├── lanx.py              CLI entrypoint
├── lanx_core/
│   ├── __init__.py      Package exports
│   ├── config.py        Constants, validation patterns, DH parameters
│   ├── crypto.py        PBKDF2 key derivation, DH key exchange, HMAC signing
│   ├── utils.py         Network, filesystem, chunking, and atomic JSON helpers
│   ├── state.py         AppState persistence, sessions, visibility, nonces
│   ├── net.py           HTTP client helpers, discovery, gossip, janitor threads
│   ├── transfer.py      Parallel chunked downloader and chat broadcaster
│   ├── server.py        HTTP/1.1 server and route-dispatched API handlers
│   ├── assets.py        Cached static UI asset loader
│   ├── qr.py            Dependency-free QR SVG generator (Byte, ECC L, v1–v15)
│   └── cli.py           Argument parsing and startup
├── ui/
│   ├── index.html       Web UI markup
│   ├── style.css        Web UI dark/light theme styles
│   └── app.js           Web UI client logic, polling, uploads, and modals
├── tests/
│   └── test_lanx.py     Unit, security, and integration tests (stdlib unittest)
├── README.md            Project documentation
└── .gitignore           Excludes __pycache__, received/, library/, and .lanx_state.json
```

---

## Troubleshooting

- **No devices appear**: Ensure all devices are on the same Wi-Fi/LAN subnet, client/AP isolation is disabled on your router, passcodes match, and firewall rules allow UDP `45231` and TCP `8321`.
- **Port already in use**: LanX automatically picks the next free port starting from `8321` — check the URL printed in the terminal.
- **Checksum mismatch**: Indicates transfer corruption; temporary partial files are cleaned up automatically so you can retry cleanly.

---

## Security Note

LanX is intended for **trusted local networks**. A shared passcode derives a PBKDF2-HMAC-SHA256 group key that is never transmitted over the wire; discovery beacons are HMAC-authenticated with nonces, connected peers establish unique 2048-bit Diffie-Hellman pairwise keys to sign peer requests, and the web UI enforces strict `Host` header validation, CSRF checks, `script-src 'self'` CSP, and rate-limited unlock/QR endpoints. However, HTTP file payloads and UDP discovery metadata on the LAN are unencrypted, so avoid using LanX on untrusted public networks.

---

## Tests

Run the built-in test suite (no external packages required):

```bash
python3 -m unittest discover -s tests -v
```
