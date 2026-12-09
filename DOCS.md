# LanX v3 — Technical & User Documentation

LanX is a zero-dependency, peer-to-peer LAN file-sharing and chat application built entirely with the Python 3 standard library (`lanx_core/`), a modular HTML/CSS/JS web interface (`lanx_core/ui/`), a dedicated multi-OS download portal on port `4444`, and a native Android APK (`releases/lanx-android.apk`).

---

## Table of Contents

1. [Repository Structure](#repository-structure)
2. [Ports & Network Architecture](#ports--network-architecture)
3. [Web UI Sections & Controls](#web-ui-sections--controls)
4. [Dedicated OS Download Portal (Port `4444`)](#dedicated-os-download-portal-port-4444)
5. [Android App (`lanx-android.apk`)](#android-app-lanx-androidapk)
6. [Security Architecture](#security-architecture)
7. [HTTP API Reference](#http-api-reference)
8. [CLI Options & Installation](#cli-options--installation)
9. [Persistence & State Format](#persistence--state-format)
10. [Building & Testing](#building--testing)

---

## Repository Structure

```text
LanX/
├── lanx.py                      # CLI entrypoint (calls lanx_core.cli.main)
├── pyproject.toml               # PEP 621 package metadata for pip / pipx install
├── README.md                    # Quick-start guide and overview
├── DOCS.md                      # Detailed architecture, UI, API, and packaging guide
├── .gitignore                   # Excludes __pycache__, received/, dist/, build/, etc.
├── lanx_core/
│   ├── __init__.py              # Package metadata exports (APP_NAME, VERSION)
│   ├── config.py                # Ports, timeouts, limits, regexes, RFC 3526 DH prime
│   ├── crypto.py                # PBKDF2 key derivation, DH validation, HMAC signing
│   ├── utils.py                 # LAN IP probe, filename/path sanitization, Host check, atomic JSON I/O
│   ├── state.py                 # AppState persistence, sessions, visibility, replay cache, rate limiter
│   ├── net.py                   # Signed HTTP client helpers, discovery, gossip, janitor threads
│   ├── transfer.py              # Parallel chunked downloader & network chat broadcaster
│   ├── server.py                # Main HTTP/1.1 server & route-dispatched API handlers
│   ├── packager.py              # Pure-Python builder (.deb, .pyz, .whl, .zip, .tar.gz, .ps1, .sh)
│   ├── portal.py                # Dedicated LAN OS download portal server (default port 4444)
│   ├── assets.py                # Static UI asset loader (filesystem cache + pkgutil zipapp fallback)
│   ├── qr.py                    # Dependency-free SVG QR code encoder (Byte mode, ECC Level L, v1–v15)
│   ├── cli.py                   # CLI argument parsing and server lifecycle
│   └── ui/
│       ├── index.html           # Main web UI markup
│       ├── style.css            # Shared dark/light theme styles (main UI + download portal)
│       ├── app.js               # Main web UI client logic, upload queue, copy helpers, modals
│       ├── portal.html          # OS Download Portal markup
│       └── portal.js            # OS detection, package grid, and copy helpers
├── android/
│   ├── AndroidManifest.xml      # Android permissions (Internet, Wi-Fi multicast, cleartext LAN HTTP)
│   ├── res/drawable/ic_lanx.xml # App vector launcher icon
│   └── src/com/lanx/app/
│       └── MainActivity.java    # Wi-Fi beacon listener, WebView, multi-file upload, DownloadManager
├── releases/
│   └── lanx-android.apk         # Signed Android APK (~21 KB)
├── scripts/
│   ├── build_apk.py             # Compiles & signs releases/lanx-android.apk with Android SDK
│   └── build_executable.py      # Builds dist/lanx.pyz (zipapp) or native PyInstaller binary
└── tests/
    └── test_lanx.py             # Unit, security, packaging, and portal integration tests
```

---

## Ports & Network Architecture

| Protocol / Port | Constant | Purpose |
| --- | --- | --- |
| **UDP `45231`** | `DEFAULT_DISCOVERY_PORT` | Peer discovery beacons every `2.0s` via broadcast (`255.255.255.255` + `/24` subnet) and multicast (`239.255.42.99`) |
| **TCP `8321`** | `DEFAULT_HTTP_PORT` | Main LanX web UI, peer gossip, chat, and file transfers (auto-increments up to +29 if busy, skipping the portal port) |
| **TCP `4444`** | `DEFAULT_PORTAL_PORT` | Dedicated public LAN **OS Download Portal** (fixed port; falls back to `4445..4473` or ephemeral `0` if already taken) |

### Background Threads (`lanx_core/net.py`)
1. **`discovery_sender` / `discovery_receiver`**: Broadcasts signed discovery beacons (`id`, `name`, `port`, `ts`, `nonce`, `sig`) and records valid nearby peers. Nearby peers expire after `PEER_TIMEOUT = 7.0s`.
2. **`gossip_loop`**: Every `GOSSIP_INTERVAL = 3.0s`, sends signed `POST /gossip` updates to connected peers with known members, neighbor adjacency, deletion tombstones (`TOMBSTONE_TTL = 3600s`), and catalog entries visible to each peer.
3. **`janitor`**: Runs every `5.0s` to prune expired nearby peers, stale remote catalog/member entries (`INFO_TTL = 90s`), expired QR tokens, pending DH handshakes, seen replay nonces, rate-limit history, and finished download jobs.

---

## Web UI Sections & Controls

### 1. My files (Left Side — `#panel-library`)
- **Upload Area**: Drag-and-drop or click **Choose files** / **Choose folder**.
- **Live Upload Queue (`#uploads`)**:
  - Uploads run in a bounded pool of up to **3 concurrent transfers** (`XMLHttpRequest` to `POST /api/upload`).
  - Displays uploaded/total bytes, percentage, transfer speed (`MB/s`), **`Finalizing & verifying…`** during server SHA-256 hashing, **Cancel** (`xhr.abort()`), server error reporting, and **Dismiss**.
- **Public Section (`#pubfiles`)**:
  - Displays your `public` and `selected` files.
  - Controls: Visibility selector (`Private` / `Public` / `Selected` + per-device checkboxes), **`Copy`** (copies `/api/file/stream?id=...`), **`Download`** (Save to path or Download in browser), and **`Remove`** (`POST /api/file/delete`).
- **Private Section (`#privfiles`)**:
  - Displays your `private` files (all newly uploaded files start here).
  - Controls: Visibility selector (to move a file to `Public` or `Selected` when ready) and **`Remove`** only (**Copy** and **Download** are disabled/hidden for Private files).

### 2. Received (Right Side — `#panel-shared` / `#netfiles`)
- Displays files shared with you by connected devices on the network.
- Displays the host's **Save folder** bar (`#net-pathbar`) with a **Change** folder browser.
- Controls on every received file: **`Copy`**, **`Download`** (with live progress bar during parallel chunk downloads), and **`Remove`** (`POST /api/file/hide`).

### 3. Devices, Chat, Saved Downloads & Settings
- **Devices (`#panel-connections`)**: Lists nearby discovered devices (`Connect` / `Accept` / `Reject`) and currently connected members (`Disconnect` revokes both peers and QR-paired phones).
- **Chat**: Real-time broadcast messaging across connected peers (`maxlength=500`).
- **Saved downloads (`#panel-downloads`, host only)**: Lists files saved locally with **`Copy`** (local path), **`Share`** (copies into `My files` as private), and **`Remove`** (`POST /api/download/delete`).
- **Settings (`#panel-settings`, host only)**: Edit device display name, set/clear the shared network passcode, and browse/save the default download folder.

### Clipboard Copy Behavior (`copyText`)
- Uses `navigator.clipboard.writeText()` in secure contexts (`localhost` / HTTPS) and automatically falls back to an offscreen `<textarea>` + `document.execCommand('copy')` on plain HTTP LAN URLs (`http://<lan-ip>:8321` and `:4444`).
- Displays **`✓ Copied!`** in green on the clicked button for `1.8s` and shows a confirmation toast above modals (`z-index: 40`).

---

## Dedicated OS Download Portal (Port `4444`)

When LanX starts (unless `--no-portal` is passed), `PortalServer` binds `0.0.0.0:4444` so anyone on the same Wi-Fi/LAN can open `http://<lan-ip>:4444` without needing an admin unlock secret or QR token.

### Available Downloads by OS (`lanx_core/packager.py`)

| Platform | Artifact | Details |
| --- | --- | --- |
| **Windows** | `lanx-windows.zip` | Portable bundle with `Run-LanX.bat` and `Install-LanX.ps1` |
| **Windows** | `install-lanx.ps1` | One-line PowerShell installer (`irm http://<ip>:4444/download/install-lanx.ps1 \| iex`) |
| **Linux** | `lanx_3.0.0_all.deb` | Pure-Python Debian 2.0 package (`USTAR` tar, directory entries, `md5sums`, `/usr/bin/lanx`, desktop entry) |
| **Linux** | `lanx.pyz` | Single-file executable Python zipapp (`chmod +x lanx.pyz && ./lanx.pyz`) |
| **Linux** | `lanx-linux.tar.gz` | Portable tarball with `lanx.sh` launcher |
| **Linux** | `install-lanx.sh` | One-line Bash installer (`curl -fsSL http://<ip>:4444/download/install-lanx.sh \| bash`) |
| **macOS** | `lanx-macos.zip` | Portable bundle with double-clickable `LanX.command` |
| **macOS** | `install-lanx-mac.sh` | One-line macOS Terminal installer |
| **Android** | `lanx-android.apk` | Signed Android APK from `releases/lanx-android.apk` |
| **Android** | `install-lanx-termux.sh` | Termux full-node installer (`curl -fsSL .../install-lanx-termux.sh \| bash`) |
| **Python** | `lanx-3.0.0-py3-none-any.whl` | Standard PEP 427 wheel (`pip install http://<ip>:4444/download/...whl`) |
| **Python** | `lanx-executable.pyz` | Universal single-file zipapp executable |
| **Python** | `lanx-source.zip` | Source bundle with `pyproject.toml` (`pipx install http://<ip>:4444/download/lanx-source.zip`) |

Any pre-built native binaries (`.exe`, `.msi`, `.AppImage`, `.rpm`, `.deb`, `.dmg`, `.pkg`, `.apk`, or executable `lanx`) placed in `releases/` or `dist/` are automatically detected and served on the portal with SHA-256 checksums.

---

## Android App (`lanx-android.apk`)

Implemented in [MainActivity.java](file:///home/uttamnayek/Work_uttam/LanX/android/src/com/lanx/app/MainActivity.java) and [AndroidManifest.xml](file:///home/uttamnayek/Work_uttam/LanX/android/AndroidManifest.xml) (`minSdkVersion 24`, `targetSdkVersion 34`):
- **Wi-Fi Host Discovery**: Acquires `WifiManager.MulticastLock`, listens on UDP `45231`, derives the PBKDF2/SHA-256 group key, and verifies `HmacSHA256` discovery signatures.
- **Direct Connection**: Connect to discovered hosts (`Open` on `:8321` or `Portal` on `:4444`), or paste/open a QR pairing or admin unlock URL.
- **Uploads & Downloads**: Wires `WebChromeClient.onShowFileChooser` (multi-file selection) and `DownloadManager` with `CookieManager` cookie forwarding (`lanx_sess`) so files download straight to Android `Downloads/`.

---

## Security Architecture

1. **Zero Wire Credential Exposure**:
   - `auth_hash(passcode)` uses `PBKDF2-HMAC-SHA256` (100,000 iterations) when a passcode is set (or `SHA-256(SALT)` when empty).
   - The derived group key is **never** sent in UDP beacons, HTTP query parameters, or JSON bodies.
2. **Authenticated 2048-bit Diffie-Hellman Handshake**:
   - `/connection/request` and `/connection/accepted` perform an RFC 3526 Group 14 Diffie-Hellman exchange (`DH_P`, `DH_G = 2`, safe-prime subgroup check `pow(pub, DH_Q, DH_P) == 1`), authenticated with the group key.
   - Both peers derive a unique 32-byte pairwise key (`peer_keys[peer_id]`).
3. **Signed Peer Requests & Anti-Replay**:
   - `/gossip`, `/chat`, `/connection/removed`, `/api/file-manifest`, and `/api/file-chunk` are signed using `HMAC-SHA256(pair_key, METHOD\nPATH\nFROM\nTS\nNONCE\nSHA256(BODY))` in `X-LanX-*` headers.
   - `check_nonce()` enforces a `±300s` timestamp window and bounded nonce replay cache (`MAX_NONCES = 20000`).
4. **Web & Filesystem Hardening**:
   - Strict `Host` header validation (`valid_host_header`) allowing loopback, LAN/socket IPs, and `<hostname>.local` while blocking DNS rebinding.
   - `Sec-Fetch-Site: cross-site` and `Origin`/`Referer` checks on state-changing browser routes.
   - `Content-Security-Policy` with `script-src 'self'`, `base-uri 'none'`, `object-src 'none'`, `frame-ancestors 'none'`, plus `X-Frame-Options: DENY` and `X-Content-Type-Options: nosniff`.
   - `HttpOnly; SameSite=Strict` HMAC-signed `lanx_sess` cookies; rate-limited `/api/unlock` and `/api/qr-connect` (`429` after 10 failures per 60s).
   - Path confinement (`is_path_within`) on `/api/download/delete` and `/api/library/add`, symlink rejection, `Content-Length` + disk space guards (`MIN_FREE_DISK = 64 MB`, `MAX_FILE_SIZE = 100 GB`) on uploads/downloads, and strict field sanitization on `/gossip`.
   - **Portal Isolation**: Port `4444` runs a separate `PortalServer` with zero access to `AppState`, `admin_secret`, `files`, or `downloads`.

*Note*: HTTP file payloads and UDP metadata on the LAN are unencrypted; use LanX on trusted local networks.

---

## HTTP API Reference

### Main Server (`8321`)
- **UI & Session**:
  - `GET /`, `/index.html`, `/style.css`, `/app.js`
  - `GET /api/state` (user/host) — current UI snapshot
  - `POST /api/unlock` (public, rate-limited) — remote admin authentication via `admin_secret`
  - `POST /api/qr` (host) & `POST /api/qr-connect` (public, rate-limited) — single-use phone pairing
- **Files & Filesystem**:
  - `POST /api/upload?name=...` (user/host) — streamed file upload into `library/`
  - `POST /api/file/visibility` (user/host) — update `private` / `public` / `selected`
  - `POST /api/file/delete` (user/host) — delete owned file and emit tombstone
  - `POST /api/file/hide` (user/host) — remove a shared file from the user's Received list
  - `GET /api/file/stream?id=...` (user/host) — stream file directly in browser
  - `POST /api/download` (host) — parallel chunked download (`<= 1 MB` single chunk, `> 1 MB` up to 6 parallel 256 KB+ chunks + SHA-256 verification)
  - `GET /api/fs/list`, `POST /api/fs/mkdir`, `POST /api/library/add`, `POST /api/download/delete` (host)
- **Peers, Chat & Settings**:
  - `POST /connect`, `/connection/accept`, `/connection/reject`, `/connection/remove` (host)
  - `POST /connection/request`, `/connection/accepted`, `/connection/rejected` (`peer_auth` signed)
  - `POST /connection/removed`, `/gossip`, `/chat`, `GET /api/file-manifest`, `GET /api/file-chunk` (`peer_pair` signed)
  - `POST /api/chat` (user/host), `POST /api/settings` (host)

### Download Portal (`4444`)
- `GET /`, `/index.html`, `/style.css`, `/portal.js`
- `GET /api/packages` — JSON metadata of available OS artifacts
- `GET /download/<filename>` — download whitelisted OS artifact

---

## CLI Options & Installation

### Install Globally
```bash
pipx install .
# or
pip install .
```

### Run & CLI Flags
```text
python3 lanx.py [options]   # or: lanx [options]
```

| Flag | Default | Description |
| --- | --- | --- |
| `--name NAME` | Hostname | Display name visible to other devices |
| `--port PORT` | `8321` | Web UI & transfer port |
| `--portal-port PORT` | `4444` | Fixed public LAN OS download portal port |
| `--no-portal` | `false` | Disable the OS download portal |
| `--discovery-port PORT` | `45231` | UDP discovery port |
| `--downloads DIR` | `./received` or `~/LanX` | Base directory for `library/`, `.lanx_state.json`, and downloads |
| `--passcode CODE` | `""` | Shared group passcode |
| `--no-browser` | `false` | Do not open a browser tab on startup |
| `--verbose` | `false` | Log HTTP requests to stderr |

### Firewall Rules for LAN Access
On Ubuntu/Debian (`ufw`), allow the discovery and HTTP ports so other LAN devices can reach the portal (`4444`) and peer transfers (`8321`):
```bash
sudo ufw allow 8321,4444/tcp
sudo ufw allow 45231/udp
```

---

## Persistence & State Format

State is serialized inside `AppState.lock` via `json.dumps()` and written atomically (`<path>.tmp` -> `os.chmod(..., 0o600)` -> `os.replace`) to `.lanx_state.json` inside the data directory:
- `device_id`, `session_key`, `admin_secret`, `name`, `auth` (PBKDF2/SHA-256 digest, never plaintext passcode), `downloads_dir`
- `connections`, `peer_keys` (hex pairwise DH keys), `known`, `adj`
- `files`, `catalog`, `deleted`, `hidden`, `clients`, `downloads`, `chat` (last 100 messages)

---

## Building & Testing

```bash
# Run unit, security, packaging, and portal tests
python3 -m unittest discover -s tests -v

# Syntax checks
python3 -m py_compile lanx.py lanx_core/*.py scripts/*.py tests/*.py
node --check lanx_core/ui/app.js && node --check lanx_core/ui/portal.js

# Rebuild Android APK (requires Android SDK)
python3 scripts/build_apk.py

# Build standalone executable in dist/
python3 scripts/build_executable.py --zipapp   # pure-Python dist/lanx.pyz
python3 scripts/build_executable.py            # native binary via PyInstaller (if installed)
```
