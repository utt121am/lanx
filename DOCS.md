# LanX v3 — Technical & User Documentation

LanX is a zero-dependency, peer-to-peer LAN file-sharing and chat application built entirely with the Python 3 standard library (`lanx_core/`), a modular HTML/CSS/JS web interface (`lanx_core/ui/`), a dedicated multi-OS download portal on port `4444`, and a native Android APK (`releases/lanx-android.apk`).

---

## Table of Contents

1. [Repository Structure](#repository-structure)
2. [Ports & Network Architecture](#ports--network-architecture)
3. [Web UI Sections & Controls](#web-ui-sections--controls)
4. [Dedicated OS Download Portal (Port `4444`)](#dedicated-os-download-portal-port-4444)
5. [Android App (`lanx-android.apk`)](#android-app-lanx-androidapk)
6. [Link Downloader Mode](#link-downloader-mode)
7. [Security Architecture](#security-architecture)
8. [HTTP API Reference](#http-api-reference)
9. [CLI Options & Installation](#cli-options--installation)
10. [Persistence & State Format](#persistence--state-format)
11. [Building & Testing](#building--testing)

---

## Recent Changes (UI)

- Moved **Upload files** panel to the right column; left column is focused on **Uploaded files** (Private/Public/Received).
- Added multi-file selection with **Select all / Unselect all** and bulk **Make public / Make private / Download / Delete / Remove**.
- Added bulk download choices: **individual downloads (default)** and **ZIP folder** download.
- Improved previews for photos/videos/text (thumbnail + modal preview; audio/text rendering in modal).
- Improved video/audio/text icons and added filename hover tooltip.
- Text notes added from the UI are stored as text items (label shown in UI), copy action copies text content, and downloads/ZIP export use `.txt` filenames for extension-less text notes.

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
│   ├── downloader.py            # Optional link downloader (yt-dlp + ffmpeg) → mp3/mp4/mkv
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
| **UDP `45231`** | `DEFAULT_DISCOVERY_PORT` | **LAN mode only.** Peer discovery beacons every `2.0s` via broadcast (`255.255.255.255` + `/24` subnet) and multicast (`239.255.42.99`) |
| **TCP `8321`** | `DEFAULT_HTTP_PORT` | Main LanX web UI, peer gossip, chat, and file transfers (auto-increments up to +29 if busy, skipping the portal port) |
| **TCP `4444`** | `DEFAULT_PORTAL_PORT` | Dedicated public **OS Download Portal** (fixed port; falls back to `4445..4473` or ephemeral `0` if already taken) |

### Network Model (target UX)

```text
LanX
                    |
          +---------+---------+
          |                   |
         LAN                 WAN
          |                   |
    UDP Discovery       +-----+------+
          |             |            |
     Direct P2P      Public URL    Private P2P
                        |            |
                  Cloudflare     Tailscale
                    Tunnel           (VPN)
                        |
                   HTTPS
                        |
                  File Download
```

### Network Modes (implemented)
- **LAN (default, Direct P2P):** UDP discovery is active (`discovery_sender`/`discovery_receiver`). Nearby devices auto-appear and connect via existing DH handshake.
- **WAN / Private P2P (Tailscale/VPN):** UDP discovery is disabled at startup. User adds peer by reachable address (`POST /api/peer/add`, UI “Add device address”), then connects normally. File transfer stays direct P2P through LanX peer connection.
- **WAN / Public URL (Cloudflare Tunnel/HTTPS):** UDP discovery also off (WAN mode). File stays local in host library. Owner makes file Public/Selected and copies a token-gated public link (`POST /api/file/share-link` -> `GET /public/file?...`). Recipient downloads via browser/HTTPS through tunnel/reverse proxy. Recipient does **not** need LanX installed.
- **Public host:** Optional `--public-host` / Settings value used for Host-header allowlisting and for generating share/QR URLs. For Cloudflare Tunnel, set this to tunnel domain (e.g. `xxx.trycloudflare.com`).

### Important implementation notes
- `network_mode` is persisted (`lan`/`wan`). `wan_profile` is persisted (`private_p2p`/`public_url`) for UI/flow guidance.
- Changing LAN/WAN mode is saved immediately but **restart is recommended** because discovery threads are started/stopped only at process startup (`lanx_core/cli.py`).
- Public URL download is independent of LanX peer installation; Private P2P requires LanX on both peers (or compatible peer API).


### Background Threads (`lanx_core/net.py`)
1. **`discovery_sender` / `discovery_receiver`** (LAN mode): Broadcasts signed discovery beacons (`id`, `name`, `port`, `ts`, `nonce`, `sig`) and records valid nearby peers. Nearby peers expire after `PEER_TIMEOUT = 7.0s`.
2. **`gossip_loop`**: Every `GOSSIP_INTERVAL = 3.0s`, sends signed `POST /gossip` updates to connected peers with known members, neighbor adjacency, deletion tombstones (`TOMBSTONE_TTL = 3600s`), and catalog entries visible to each peer.
3. **`janitor`**: Runs every `5.0s` to prune expired nearby peers, stale remote catalog/member entries (`INFO_TTL = 90s`), expired QR tokens, pending DH handshakes, seen replay nonces, rate-limit history, and finished download jobs.

---

## Web UI Sections & Controls

### 1. My files (Left Side — `#panel-library`)
- **Tabs (order):** **Private** (default) → **Public** → **Received**.
- **Upload Area**: Drag-and-drop or click **Choose files** / **Choose folder**.
- **Live Upload Queue (`#uploads`)**:
  - Uploads run in a bounded pool of up to **3 concurrent transfers** (`XMLHttpRequest` to `POST /api/upload`).
  - Displays uploaded/total bytes, percentage, transfer speed (`MB/s`), **`Finalizing & verifying…`** during server SHA-256 hashing, **Cancel** (`xhr.abort()`), server error reporting, and **Dismiss**.
- **Private Section (`#privfiles`)**:
  - Displays your `private` files (all newly uploaded files start here).
  - Controls: Visibility selector (to move a file to `Public` or `Selected` when ready) and **`Remove`** only (no public share link / download actions for private files).
- **Public Section (`#pubfiles`)**:
  - Displays your `public` and `selected` files.
  - Controls: Visibility selector (`Private` / `Public` / `Selected` + per-device checkboxes), **`Copy link`** (creates/copies a token-gated public download link via `POST /api/file/share-link`), **`Download`** (Save to path or Download in browser), and **`Remove`** (`POST /api/file/delete`).
  - Public share links download via `GET /public/file?id=...&token=...&name=...` (no LanX session). The file must not be private.
- **Received (`#tab-received`)**:
  - Shows files shared by connected peers (with copy/download/hide actions as before).

### 2. Received (Right Side — `#panel-shared` / `#netfiles`)
- Displays files shared with you by connected devices on the network.
- Displays the host's **Save folder** bar (`#net-pathbar`) with a **Change** folder browser.
- Controls on every received file: **`Copy`**, **`Download`** (with live progress bar during parallel chunk downloads), and **`Remove`** (`POST /api/file/hide`).

### 3. Devices, Chat, Saved Downloads & Settings
- **Devices (`#panel-connections`)**: Shows mode chip (`LAN`/`WAN`) and context hint.
  - **LAN mode:** lists nearby auto-discovered devices (`Connect` / `Accept` / `Reject`).
  - **WAN mode:** shows manual address box (`Add device by address` -> `POST /api/peer/add`) because UDP discovery is not used.
  - Connected members list supports `Disconnect` (revokes peer/QR-paired phone session mapping as applicable).
- **Chat**: Real-time broadcast messaging across connected peers (`maxlength=500`). UI aligns your own messages to the right (`You`) and peer messages to the left; message ownership is based on sender device id (`from_id`).
- **Saved downloads (`#panel-downloads`, host only)**: Lists files saved locally with **`Copy`** (local path), **`Share`** (copies into `My files` as private), and **`Remove`** (`POST /api/download/delete`).
- **Settings (`#panel-settings`, host only)**: Edit device display name, set/clear shared network passcode, browse/save default download folder, set **Network mode** (`lan`/`wan`), and set **Public host/domain** (used for share/QR URLs and Host-header allowlist).

### Clipboard Copy Behavior (`copyText`)
- Uses `navigator.clipboard.writeText()` in secure contexts (`localhost` / HTTPS) and automatically falls back to an offscreen `<textarea>` + `document.execCommand('copy')` on plain HTTP LAN URLs (`http://<lan-ip>:8321` and `:4444`).
- Displays **`✓ Copied!`** in green on the clicked button for `1.8s` and shows a confirmation toast above modals (`z-index: 40`).

---

## Dedicated OS Download Portal (Port `4444`)

When LanX starts (unless `--no-portal` is passed), `PortalServer` binds `0.0.0.0:4444` so anyone on the same Wi-Fi/LAN can open `http://<lan-ip>:4444` and download packages.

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
- **Direct Connection**: Connect to discovered hosts (`Open` on `:8321` or `Portal` on `:4444`), or open a QR pairing URL.
- **Uploads & Downloads**: Wires `WebChromeClient.onShowFileChooser` (multi-file selection) and `DownloadManager` with `CookieManager` cookie forwarding (`lanx_sess`) so files download straight to Android `Downloads/`.

---

## Link Downloader Mode

The header has a two-way **LAN P2P / Downloader** switch (`#modeswitch`). It swaps the entire main view between the P2P dashboard (`#mode-p2p`) and the link downloader (`#mode-downloader`); the choice is persisted in `localStorage` (`lanx-mode`). No P2P state is changed by switching modes — discovery, gossip and connections keep running in the background.

### Optional tools
LanX core remains dependency-free. `lanx_core/downloader.py` only shells out when the two optional tools are present:

| Tool | Purpose | Detection |
| --- | --- | --- |
| `yt-dlp` | Site extraction and media fetch | `yt-dlp` on PATH, else importable `yt_dlp` module (`python -m yt_dlp`) |
| `ffmpeg` | MP3 extraction, stream merge/remux, container fallback | `ffmpeg` on PATH |

`capabilities()` caches detection for 30 seconds and reports versions plus an install hint to the UI. Missing tools produce an explicit error instead of a silent failure; LAN P2P is completely unaffected.

### Flow
1. `POST /api/downloader/probe` → `downloader.probe()` runs yt-dlp with `--dump-single-json --skip-download` (60 s timeout) and returns title, duration, thumbnail, extractor and a short format list.
2. `POST /api/downloader/start` → `downloader.start()` validates the URL and format, creates a job and starts a background thread.
3. The thread runs yt-dlp with `--ignore-config --no-playlist --restrict-filenames --no-part` and a custom `--progress-template`, updating the job (`downloading` → `processing` → `done`/`failed`/`cancelled`). Output goes to a private `tempfile.mkdtemp()` directory.
4. `--remux-video`/`--merge-output-format` request the container directly; `_ensure_format()` uses ffmpeg as a fallback so the final extension always matches MP3/MP4/MKV. The file is moved to `state.downloads_dir` via `unique_path()` and appended to `state.downloads` (so it appears under Saved downloads in LAN mode).
5. `GET /api/state` includes `downloader: {capabilities, jobs, downloads_dir}`; `POST /api/downloader/cancel` terminates the subprocess; `POST /api/downloader/clear` drops finished jobs.

### Hardening
- Only `http://`/`https://` URLs are accepted. `safe_url()` resolves the host and rejects loopback, private, link-local, reserved, multicast and unspecified IPs (basic SSRF protection). The URL is passed as a single argv element — never through a shell — and `--ignore-config` prevents user config files from adding `--exec` hooks.
- Input is bounded (URL ≤ 4096 chars, title via `safe_filename()`, output via `unique_path()`); jobs are capped to the 25 most recent in snapshots; temporary directories are always removed in `finally`.
- Limitation: yt-dlp may follow redirects after the initial check, so this is not a complete SSRF sandbox. Only use the downloader on a trusted network/account. Respect source-site terms; on some sites yt-dlp may need a JS runtime or login cookies.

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
   - `HttpOnly; SameSite=Strict` HMAC-signed `lanx_sess` cookies may be issued (QR pairing compatibility), but local/network UI access is open by default (no unlock/login).
   - Path confinement (`is_path_within`) on `/api/download/delete` and `/api/library/add`, symlink rejection, `Content-Length` + disk space guards (`MIN_FREE_DISK = 64 MB`, `MAX_FILE_SIZE = 100 GB`) on uploads/downloads, and strict field sanitization on `/gossip`.
   - **Portal Isolation**: Port `4444` runs a separate `PortalServer` with zero access to `AppState`, files, or downloads.

*Note*: HTTP file payloads and UDP metadata on the LAN are unencrypted; use LanX on trusted local networks.

---

## HTTP API Reference

### Main Server (`8321`)
- **UI & Session**:
  - `GET /`, `/index.html`, `/style.css`, `/app.js`
  - `GET /api/state` (user/host) — current UI snapshot (includes mode/public host)
  - `GET /api/peer-info` (public-safe, minimal) — identity bootstrap for manual peer add (`name`, `device_id`, `port`)
  - (No auth unlock endpoint required in no-login mode)
  - `POST /api/qr` (host) & `POST /api/qr-connect` (public, rate-limited) — single-use phone pairing
- **Files & Filesystem**:
  - `POST /api/upload?name=...` (user/host) — streamed file upload into `library/` (stores per-file `share_token`)
  - `POST /api/file/visibility` (user/host) — update `private` / `public` / `selected`
  - `POST /api/file/share-link` (user/host, owner) — returns token-gated public download URL (file must not be private)
  - `GET /public/file?id=...&token=...&name=...` (public, token-gated) — direct download for shared public/selected file
  - `POST /api/file/delete` (user/host) — delete owned file and emit tombstone
  - `POST /api/file/hide` (user/host) — remove a shared file from the user's Received list
  - `GET /api/file/stream?id=...` (user/host) — authenticated in-app/browser stream (session required)
  - `GET /api/files/archive?ids=<id,id,...>&name=<name>.zip` (user/host) — downloads selected visible files as a ZIP (local or remote peer files; unauthenticated in no-passcode local mode, subject to normal session/visibility rules)
  - `POST /api/download` (host) — parallel chunked download (`<= 1 MB` single chunk, `> 1 MB` up to 6 parallel 256 KB+ chunks + SHA-256 verification)
  - `GET /api/fs/list`, `POST /api/fs/mkdir`, `POST /api/library/add`, `POST /api/download/delete` (host)
- **Peers, Chat & Settings**:
  - `POST /api/peer/add` (host) — manual WAN/LAN bootstrap by address (`host[:port]`/URL), resolves and stores peer, then use `/connect`
  - `POST /connect`, `/connection/accept`, `/connection/reject`, `/connection/remove` (host)
  - `POST /connection/request`, `/connection/accepted`, `/connection/rejected` (`peer_auth` signed)
  - `POST /connection/removed`, `/gossip`, `/chat`, `GET /api/file-manifest`, `GET /api/file-chunk` (`peer_pair` signed)
  - `POST /api/chat` (user/host), `POST /api/settings` (host; includes `network_mode`, `public_host`, downloads dir, name, passcode)

 - **Link Downloader** (host; optional tools):
   - `GET /api/downloader/status` — tool availability, versions, recent jobs, downloads dir
   - `POST /api/downloader/probe` — `{"url": ...}` → title/duration/thumbnail/extractor/formats
   - `POST /api/downloader/start` — `{"url": ..., "format": "mp3|mp4|mkv", "name"?: ...}` → job
   - `POST /api/downloader/cancel` — `{"id": ...}`; `POST /api/downloader/clear` — forget finished jobs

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
| `--discovery-port PORT` | `45231` | UDP discovery port (LAN mode) |
| `--downloads DIR` | `./received` or `~/LanX` | Base directory for `library/`, `.lanx_state.json`, and downloads |
| `--passcode CODE` | `""` | Shared group passcode |
| `--mode lan\|wan` | `lan` | `lan` = UDP auto-discovery; `wan` = manual peer address connect (no UDP discovery) |
| `--public-host HOST` | `""` | Public host/domain/IP allowed by Host check and used for share/QR URLs |
| `--no-browser` | `false` | Do not open a browser tab on startup |
| `--verbose` | `false` | Log HTTP requests to stderr |

### Firewall Rules (LAN)
On Ubuntu/Debian (`ufw`), allow the discovery and HTTP ports so other LAN devices can reach the portal (`4444`) and peer transfers (`8321`):
```bash
sudo ufw allow 8321,4444/tcp
sudo ufw allow 45231/udp
```

### WAN setup (manual / public link)
1. Start with a strong passcode on all peers:
   ```bash
   python3 lanx.py --mode wan --public-host your-domain-or-ip --passcode "strong-shared-secret"
   ```
2. Open TCP `8321` (and `4444` only if needed). UDP `45231` is not required in WAN mode.
3. In UI Settings, set **Network mode = WAN** and **Public host/domain**.
4. Add remote peer by `host:port` in Devices panel, then click Connect (existing DH handshake/auth still applies).
5. For file sharing by link: upload file locally, set visibility to **Public** (or Selected), click copy-link; share the generated `/public/file?...token=...` URL.

**Important:** For real internet exposure use HTTPS/TLS reverse proxy or VPN. LanX signs/authenticates control requests, but file/chat payload transport is plain HTTP unless wrapped by TLS/VPN.

---

## Persistence & State Format

State is serialized inside `AppState.lock` via `json.dumps()` and written atomically (`<path>.tmp` -> `os.chmod(..., 0o600)` -> `os.replace`) to `.lanx_state.json` inside the data directory:
- `device_id`, `session_key`, `admin_secret` (legacy/internal), `name`, `auth` (PBKDF2/SHA-256 digest, never plaintext passcode), `downloads_dir`
- `network_mode` (`lan`/`wan`), `public_host`
- `connections`, `peer_keys` (hex pairwise DH keys), `known`, `adj`
- `files` (includes per-file `share_token` for public download links), `catalog` (no `share_token`), `deleted`, `hidden`, `clients`, `downloads`, `chat` (last 100 messages)

### Current status / next implementation notes (for next dev/AI)
- **Implemented now:** LAN/WAN mode toggle, manual peer add (`/api/peer/add` + `/api/peer-info`), public-host-aware URL/Host handling, token-gated public file download link (`/api/file/share-link` -> `/public/file`), and the swappable Link Downloader mode (optional yt-dlp/ffmpeg).
- Downloader jobs live in memory only (not in `.lanx_state.json`); completed files are appended to `state.downloads` so they survive restarts as Saved downloads.
- **WAN behavior:** discovery is off in WAN mode by design; use manual address + Connect. Existing DH+HMAC peer auth remains.
- **Not implemented yet (recommended next):**
  - Native HTTPS/TLS option (currently rely on reverse proxy/VPN).
  - Optional link expiry/revocation/one-time download limits for `/public/file` tokens.
  - Optional UI indicator to copy/regenerate/revoke per-file share link.
  - Optional explicit bind address/behind-proxy trust settings.
  - Better WAN reachability checks (NAT/port-forward diagnostics) and docs/screenshots.
- **Security caution:** `/public/file` token is a bearer secret; HTTP payloads are not encrypted without TLS/VPN. UI is intentionally no-login for ease of use; use trusted network/VPN/TLS and passcode for peer protection.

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
