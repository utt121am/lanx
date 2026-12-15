# LanX

Fast, zero-dependency peer-to-peer file sharing and chat over your local network (LAN / Wi-Fi). No internet, no cloud, no account, no `pip install` — just Python 3.

Run LanX on your computers, connect devices over the LAN (or pair a phone by scanning a QR code), share files with fine-grained visibility, and download files straight to any folder you choose.

---

## Features

- **Zero external dependencies** — built entirely with the Python 3 standard library (`lanx.py`, `lanx_core/`).
- **Dedicated OS Download Portal (Port `4444`)** — open `http://<lan-ip>:4444` from any device on the network to auto-detect its OS and download ready-to-use installers/bundles for **Windows**, **Linux** (`.deb`, `lanx.pyz` executable, `.tar.gz`, `.sh`), **macOS** (`.zip`, `.sh`), **Android** (`lanx-android.apk` + Termux), and **Python** (`.whl`, `.pyz`, `.zip`) without exposing your private host UI.
- **Public, Private & Received File Sections** — uploaded files start in **Private**; switch files to **Public** or **Selected** to share. Includes multi-select with **Select all / Unselect all**, bulk **Make public / Make private / Delete / Remove**, and bulk download options.
- **Better file previews** — photo/video thumbnails in lists, click-to-preview modal for images/videos/audio/text, and clearer video/audio/text icons with filename hover tooltip.
- **Text notes that feel like text** — pasted/attached text is saved as a text item (not a `.txt` filename in the UI), copy copies the actual text content, and downloads export as `.txt` (ZIP export also normalizes text notes to `.txt`).
- **Automatic LAN discovery** — devices on the same network discover each other automatically via UDP broadcast and multicast (`239.255.42.99:45231`).
- **Connected mesh & visibility control** — upload files into **My library** as `private`, `public`, or shared with `selected` users.
- **Custom download path & folder browser** — choose a custom destination folder and filename before saving any file, browse/create folders directly from the web UI, set a default download folder in **Settings**, or stream directly in the browser (ideal for phones). Bulk downloads support **individual downloads (default)** or **Download as ZIP folder**.
- **Parallel chunked transfers & SHA-256 verification** — files larger than 1 MB are transferred in up to 6 parallel 256 KB chunks and checksum-verified with SHA-256 before being finalized.
- **Built-in QR code phone pairing** — generate an SVG QR code (Versions 1–15, ECC Level L) so phones on the same Wi-Fi can join from their browser with one scan.
- **Network chat** — real-time messaging across connected peers.
- **Swappable UI: LAN P2P ↔ Link Downloader** — switch modes from the header, paste a social-media or direct media link, and save it as **MP3 / MP4 / MKV** into your Downloads folder. Uses optional `yt-dlp` + `ffmpeg`; the core stays zero-dependency.
- **LAN/WAN modes** — LAN auto-discovery (UDP), WAN Private P2P (manual/Tailscale/VPN), or WAN Public URL (token link via Cloudflare Tunnel/reverse proxy).
- **No login required** — download, run, and use the UI directly (no admin unlock step).
- **Optional passcode isolation** — devices using a different passcode cannot complete peer handshake/access passcode-protected peer sharing.
- **Persistent state** — device ID, connections, library metadata, download history, and settings are saved atomically in `.lanx_state.json`.
- **Light / Dark theme** — toggleable in the web UI.

---

## Requirements

- **Python 3.7+** (tested on Python 3.12)
- **Optional, only for Link Downloader mode:** `yt-dlp` and `ffmpeg` on your PATH (`pip install -U yt-dlp`; install ffmpeg via your OS package manager). LAN P2P sharing works without them.
- Devices on the same LAN / Wi-Fi subnet with **client / AP isolation disabled**
- Firewall allowing:
  - **UDP `45231`** (device discovery)
  - **TCP `8321`** (web UI & file transfers; auto-increments if busy)
  - **TCP `4444`** (optional dedicated LAN OS download portal; disable with `--no-portal`)

---

## Quick Start

### Run directly from source

Clone or download this repository and run:

```bash
python3 lanx.py
```

### Or install globally (`pip` / `pipx`)

```bash
pipx install .
# or: pip install .
lanx
```

You will see output similar to:

```text
  ==========================================================
  LanX v3.0 is running
  Local UI:          http://127.0.0.1:8321
  Network URL:       http://192.168.1.12:8321/
  OS Download Portal: http://192.168.1.12:4444  (fixed LAN download port)
  Device: my-laptop   Mode: LAN   IP: 192.168.1.12   Passcode: (none)
  Library folder:    /path/to/LanX/received/library
  Downloads folder:  /path/to/LanX/received
  Press Ctrl+C to stop
  ==========================================================
```

Share the **OS Download Portal** URL (`http://<lan-ip>:4444`) with other computers on your network so they can pick their OS and download LanX directly. Start LanX on a second device, or click **QR connect** in the header to pair a phone.

---

## How to Use

### 1. Connect devices
- **LAN (same Wi-Fi)**: Start LanX (`--mode lan`, default). Nearby devices appear under **Devices**. Click **Connect**, then **Accept** on the other device.
- **WAN Private P2P (Tailscale/VPN)**: Start with `--mode wan --wan-profile private_p2p` on both devices, add the other device's VPN IP/host (`ip:port`), then **Connect**.
- **Phone on same network**: Click **QR connect** and scan the QR code (or open the shown Network URL).

### 2. Share files
1. Drag and drop files onto **Upload files** (or click **Choose files** / **Choose folder**); live upload progress, speed, and cancel controls appear while uploading.
2. Use **Add text** / paste to save a text note as a text item (copy copies the text content; download exports as `.txt`).
3. File tabs are ordered **Private → Public → Received** (Private opens first). Uploaded files start in **Private**.
4. Select files with checkboxes (or **Select all**) to bulk **Make public / Make private / Download / Delete or Remove**.
5. Files shared by other devices appear under **Received**. Chat shows your messages on the right and others on the left.

### 3. Download to a chosen path
1. Click **Download** on any file (or select multiple files and use **Download** in the bulk bar).
2. In the **Save file** dialog choose folder/name.
3. For multiple files: use **Download individually (default)**, **Download as ZIP folder**, or (host) **Save individually to path**.
4. For a single file: use **Save to path** or **Download in browser**. Set default download folder in **Settings**.

### 4. WAN Public URL (no LanX install needed for recipient)
1. Run:
   ```bash
   python3 lanx.py --mode wan --wan-profile public_url --public-host your-domain.trycloudflare.com --passcode "strong-secret"
   ```
2. Point Cloudflare Tunnel/reverse proxy to `http://127.0.0.1:8321` (HTTPS recommended).
3. In UI set file to **Public** and click **Copy link**. Share the generated `/public/file?...token=...` link.

### 5. Optional passcode
Set the same passcode on devices that should connect as peers:
```bash
python3 lanx.py --passcode my-secret-code
```
No login/unlock is required to use the local UI.

### 6. Link Downloader mode (social-media link → MP3 / MP4 / MKV)
1. In the header, click **Downloader** to swap the whole UI from LAN P2P to the downloader (click **LAN P2P** to swap back). The choice is remembered in your browser.
2. Install `yt-dlp` and `ffmpeg` once on the computer running LanX, then restart LanX. The banner at the top of the downloader tells you whether the tools were detected.
3. Paste a link from a video/photo site (or a direct `http(s)` media URL). Optionally click the search button to read the title/duration/available formats.
4. Pick **MP3** (audio), **MP4**, or **MKV**, then click **Download**. Progress, speed and ETA update live; a running job can be cancelled.
5. Files are saved into the configured **Downloads folder** (change it with the folder button) and also appear under **Saved downloads** in LAN P2P mode. Use **Copy path** on a finished job to get the exact location.

Notes: only public `http(s)` links are accepted — private/loopback/LAN addresses are rejected to prevent local-network probing. LanX passes the URL to `yt-dlp` as a single argument with config files ignored. Downloading content may be subject to the source site's terms of use; only download material you are allowed to save. Site support and available qualities depend on the installed `yt-dlp` version (some sites may require additional JS runtime or login cookies).

---

## Command-Line Options

| Option | Default | Description |
| --- | --- | --- |
| `--name NAME` | Hostname | Display name visible to other devices |
| `--port PORT` | `8321` | HTTP web UI & transfer port (auto-increments up to +29 if busy) |
| `--portal-port PORT` | `4444` | Dedicated public LAN OS download portal port |
| `--no-portal` | `false` | Disable the dedicated LAN OS download portal |
| `--discovery-port PORT` | `45231` | UDP discovery port (must match across all devices) |
| `--downloads DIR` | `./received` or `~/LanX` | Base folder for `library/`, `.lanx_state.json`, and default downloads |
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
4. **QR Pairing (optional)**: `/api/qr` generates a single-use token (valid for 10 minutes) and renders a pure-Python SVG QR code (`lanx_core/qr.py`) so a phone can open the UI quickly. The UI is no-login by default.

---

## Project Layout

```text
LanX/
├── lanx.py              CLI entrypoint
├── pyproject.toml       PEP 621 package metadata for pip / pipx installation
├── lanx_core/
│   ├── __init__.py      Package exports
│   ├── config.py        Constants, validation patterns, DH parameters
│   ├── crypto.py        PBKDF2 key derivation, DH key exchange, HMAC signing
│   ├── downloader.py    Optional yt-dlp/ffmpeg link downloader (mp3/mp4/mkv)
│   ├── utils.py         Network, filesystem, chunking, and atomic JSON helpers
│   ├── state.py         AppState persistence, sessions, visibility, nonces
│   ├── net.py           HTTP client helpers, discovery, gossip, janitor threads
│   ├── transfer.py      Parallel chunked downloader and chat broadcaster
│   ├── server.py        HTTP/1.1 server and route-dispatched API handlers
│   ├── packager.py      Pure-Python OS bundle/installer builder (.deb, .whl, .zip, .sh, .ps1)
│   ├── portal.py        Dedicated LAN OS download portal HTTP server (port 4444)
│   ├── assets.py        Cached static UI asset loader
│   ├── qr.py            Dependency-free QR SVG generator (Byte, ECC L, v1–v15)
│   ├── cli.py           Argument parsing and startup
│   └── ui/
│       ├── index.html   Main web UI markup
│       ├── style.css    Dark/light theme styles (shared by main UI and portal)
│       ├── app.js       Main web UI client logic
│       ├── portal.html  OS Download Portal markup
│       └── portal.js    OS detection & package download UI logic
├── DOCS.md              Detailed architecture, UI, API, and packaging documentation
├── releases/
│   └── lanx-android.apk Signed Android APK (Wi-Fi discovery, upload & download)
├── android/             Android Java app source & manifest
├── scripts/
│   ├── build_apk.py     Rebuilds & signs releases/lanx-android.apk via Android SDK
│   └── build_executable.py Optional single-file zipapp / PyInstaller binary builder
├── tests/
│   └── test_lanx.py     Unit, security, portal, and integration tests (stdlib unittest)
├── README.md            Project documentation
└── .gitignore           Excludes __pycache__, received/, library/, and .lanx_state.json
```

---

### Optional Standalone Executable

Build a single-file executable in `dist/` (which the OS Download Portal automatically picks up and serves):

```bash
# Pure-Python single-file executable (dist/lanx.pyz, no extra tools)
python3 scripts/build_executable.py --zipapp

# Or native standalone binary (no Python needed on target machine, requires pyinstaller)
pip install pyinstaller && python3 scripts/build_executable.py
```

---

## Troubleshooting

- **Other devices on LAN cannot reach port `8321` / `4444`**: Allow the ports in your OS firewall (for example on Ubuntu/Debian: `sudo ufw allow 8321,4444/tcp && sudo ufw allow 45231/udp`) and ensure router client/AP isolation is disabled.
- **`.deb` install**: Use `sudo dpkg -i lanx_3.0.0_all.deb` (or `sudo apt install ./lanx_3.0.0_all.deb`).

- **No devices appear**: Ensure all devices are on the same Wi-Fi/LAN subnet, client/AP isolation is disabled on your router, passcodes match, and firewall rules allow UDP `45231` and TCP `8321`.
- **Port already in use**: LanX automatically picks the next free port starting from `8321` — check the URL printed in the terminal.
- **Checksum mismatch**: Indicates transfer corruption; temporary partial files are cleaned up automatically so you can retry cleanly.

---

## Security Note

LanX is intended for **trusted local networks**. The UI is intentionally no-login for quick use. A shared passcode derives a PBKDF2-HMAC-SHA256 group key that is never transmitted over the wire; discovery beacons are HMAC-authenticated with nonces, connected peers establish unique 2048-bit Diffie-Hellman pairwise keys to sign peer requests, and the web UI enforces strict `Host` header validation, CSRF checks, and `script-src 'self'` CSP. However, HTTP file payloads and UDP discovery metadata on the LAN are unencrypted, so avoid using LanX on untrusted public networks (use VPN/TLS for WAN).

---

## Tests

Run the built-in test suite (no external packages required):

```bash
python3 -m unittest discover -s tests -v
```
