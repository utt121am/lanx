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

## Recent Changes (UI & Backend)

- **Compound Interest Calculator mode**: Added a third **Calculator** tab to `#modeswitch` (`#mode-calculator`) accepting **Amount (Principal)** (color-coded Principal input with live comma formatting and clickable milestone cards for **30 days**, **365 days**, **1.5 years**, **2 years**, **5 years**, and **Final**), **Rate (% per year)**, and **Duration** in **Days / Months / Years**. Displays **Summary & Analysis** (maturity hero card, KPI grid, and Principal vs. Interest split) on top, followed by the **Period Breakdown** table (with milestone & **Final** row highlights), and an interactive smooth-curve / stacked-bars SVG **Growth Projection** chart (with milestone pins, `Final` callout, and hover/touch readout) at the bottom, plus **Copy result** and **CSV** export.
- **Downloader workspace, tabs & full history**: Separated the main Link Downloader form into **Details** (first) and **Output format** tabs (disabled while loading), added per-quality estimated file sizes (`~…`), a large **Download thumbnail** button beneath thumbnails, automatic `--write-info-json` metadata enrichment, and persistent history for all downloads (video, audio, thumbnail, title, and description). Clicking a history record opens an inline preview/download popup (`#previewmodal`) instead of re-downloading immediately, while a separate **Details** toggle opens its metadata card.
- **Richer link metadata**: `probe()` returns description, channel, source, available heights, and per-format/quality byte size estimates (`sizes`); thumbnails are served through a same-origin, SSRF-checked proxy endpoint so CSP remains strict.
- **Downloader fixes**: `probe()` reports a missing yt-dlp clearly, MP3 "Best" uses yt-dlp's best-quality selector, and cancelled jobs can no longer be flipped back to downloading/done by late progress lines.

- **Compact aligned layout**: Reduced outer side padding on header/main/panels and standardized row, toolbar, and control heights across desktop and mobile.
- **Search & file-type filtering**: Added live search (by filename, sender, or `#tag`) and type filter (**Photos, Videos, Documents, Text, Audio, Archives, Other**) across Private, Public, and Received tabs.
- **File pinning & searchable tags**: Added pin toggle (`POST /api/file/meta`, pinned files sort first) and tag manager modal (`#tagmodal`, single **Save** action, live search across existing tags, up to 8 tags per file) plus clickable `#tag` suggestions under the search bar.
- **Streamlined Download modal & bulk save fixes**:
  - Added `POST /api/download/bulk` (`Save N files to folder` and `Save as ZIP to folder`) with serialized atomic state writes and target-path locking.
  - Fixed `download_file()` so saved downloads are no longer duplicated back into the **Private** tab.
  - Remote browsers/phones get immediate 1-click single-file downloads; chosen save folders persist across downloads and restarts.
- **Login autostart**: Added `lanx_core/autostart.py`, `--autostart {on,off}` CLI flag, `GET /api/autostart/status`, `POST /api/autostart`, and the **Start with machine** toggle in Settings.
- **Previews & text notes**: Thumbnails and preview modal (image/video/audio/text); text notes display cleanly without `.txt` suffix in the UI and export as `.txt` on download/ZIP.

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
│   ├── assets.py                # Static UI asset loader (filesystem cache + pkgutil zipapp fallback)
│   ├── autostart.py             # Cross-platform login autostart helpers (Linux/macOS/Windows)
│   ├── cli.py                   # CLI argument parsing and server lifecycle
│   ├── config.py                # Ports, timeouts, limits, regexes, RFC 3526 DH prime
│   ├── crypto.py                # PBKDF2 key derivation, DH validation, HMAC signing
│   ├── downloader.py            # Optional link downloader (yt-dlp + ffmpeg) → mp3/mp4/mkv
│   ├── net.py                   # Signed HTTP client helpers, discovery, gossip, janitor threads
│   ├── packager.py              # Pure-Python builder (.deb, .pyz, .whl, .zip, .tar.gz, .ps1, .sh)
│   ├── portal.py                # Dedicated LAN OS download portal server (default port 4444)
│   ├── qr.py                    # Dependency-free SVG QR code encoder (Byte mode, ECC Level L, v1–v15)
│   ├── server.py                # Main HTTP/1.1 server & route-dispatched API handlers
│   ├── state.py                 # AppState persistence, sessions, visibility, replay cache, rate limiter
│   ├── transfer.py              # Parallel chunked downloader, bulk save/ZIP, & chat broadcaster
│   ├── utils.py                 # LAN IP probe, filename/path/tag sanitization, Host check, atomic JSON I/O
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

### Network Model (implemented & extension hooks)
- **LAN (active runtime default, Direct P2P):** UDP discovery is active (`discovery_sender`/`discovery_receiver`). Nearby devices auto-appear and connect via the DH handshake.
- **Manual Peer Bootstrap:** `POST /api/peer/add` + `GET /api/peer-info` allow adding a reachable peer by `host[:port]` or URL, then connecting with the standard DH handshake.
- **Public Share Links:** Owners can switch a file to `Public` or `Selected` and copy a token-gated link (`POST /api/file/share-link` → `GET /public/file?id=...&token=...`), optionally served behind HTTPS/reverse proxy or VPN.

*Note:* `AppState` currently initializes runtime mode to `lan` at startup (`lanx_core/state.py`), while `network_mode`/`public_host`/`wan_profile` fields remain in `.lanx_state.json` and `/api/settings` for compatibility.


### Background Threads (`lanx_core/net.py`)
1. **`discovery_sender` / `discovery_receiver`** (LAN mode): Broadcasts signed discovery beacons (`id`, `name`, `port`, `ts`, `nonce`, `sig`) and records valid nearby peers. Nearby peers expire after `PEER_TIMEOUT = 7.0s`.
2. **`gossip_loop`**: Every `GOSSIP_INTERVAL = 3.0s`, sends signed `POST /gossip` updates to connected peers with known members, neighbor adjacency, deletion tombstones (`TOMBSTONE_TTL = 3600s`), and catalog entries visible to each peer.
3. **`janitor`**: Runs every `5.0s` to prune expired nearby peers, stale remote catalog/member entries (`INFO_TTL = 90s`), expired QR tokens, pending DH handshakes, seen replay nonces, rate-limit history, and finished download jobs.

---

## Web UI Sections & Controls

### 1. Uploaded Files (Left Side — `#panel-library`)
- **Tabs (order):** **Private** (default) → **Public** → **Received**.
- **Search, Filter & Tag Suggestions (`#filetoolbar`, `#tagsuggestions`)**:
  - Search by filename, sender, or `#tag`.
  - Filter by file type (`All types`, `Photos`, `Videos`, `Documents`, `Text`, `Audio`, `Archives`, `Other`).
  - Clickable `#tag` suggestion chips filter live as you type (including matching tags from other tabs).
- **Bulk Bar (`#bulkbar`)**: Select visible files with **Select all / Unselect all**, then bulk **Make public**, **Make private**, **Download**, or **Delete / Remove**.
- **Row Controls**:
  - **Pin (`data-pin`)**: Pin/unpin files to keep them sorted at the top.
  - **Tag (`data-tag`)**: Open `#tagmodal` to manage up to 8 tags with live search across existing tags and a single **Save** action.
  - **Private / Public / Selected**: Visibility selector, per-device checkboxes (for `Selected`), **Copy** (text content for text notes, `/public/file` share link for public/selected files, stream URL for received files), **Download**, and **Delete / Remove**.
- **Download Modal (`#dlmodal`)**:
  - **Host**: **Save to folder on this computer** (**Save to folder**, **Save N files to folder**, or **Save as ZIP to folder**) or **Download in browser** (**Download in browser**, **Download as ZIP**, or **Download separately**). Chosen folders are saved automatically across downloads and restarts.
  - **Remote browser / phone**: 1-click immediate download for single files, or **Download as ZIP** / **Download separately** for multiple files.

### 2. Upload, Devices, Chat, Saved Downloads & Settings (Right Side)
- **Upload Area (`#panel-upload`)**: Drag-and-drop, **Choose files**, **Choose folder**, **Add text** / paste note, and **Auto-attach copied text** toggle, backed by a 3-concurrent XHR queue (`#uploads`) with live speed and cancel controls.
- **Devices (`#panel-connections`)**: Lists nearby UDP-discovered devices (`Connect` / `Accept` / `Reject`) and connected members (`Disconnect`).
- **Chat**: Real-time broadcast messaging across connected peers (`maxlength=500`). Your messages align right (`You`) and peer messages align left based on `from_id`.
- **Saved downloads (`#panel-downloads`, host only)**: Lists files saved locally (from LAN peers, bulk saves, and Link Downloader) with **Copy** (path), **Share** (copies into `My files` as private), and **Remove** (`POST /api/download/delete`).
- **Settings (`#panel-settings`, host only)**: Edit device display name, set/clear shared network passcode, browse/save default download folder (auto-saved when chosen via folder browser), and toggle **Start with machine** (`GET /api/autostart/status`, `POST /api/autostart`).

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

The header has a three-way **LAN P2P / Downloader / Calculator** switch (`#modeswitch`). It swaps the main view between the P2P dashboard (`#mode-p2p`), the link downloader (`#mode-downloader`), and the compound interest calculator (`#mode-calculator`); the choice is persisted in `localStorage` (`lanx-mode`). No P2P state is changed by switching modes — discovery, gossip and connections keep running in the background.

### Compound Interest Calculator (`#mode-calculator`)
- **Inputs:** **Amount (Principal)** (`#ciamount`, color-coded Principal input with live comma grouping and clickable `#cimilestones` preview cards for **30 days**, **365 days**, **1.5 years**, **2 years**, **5 years**, and **Final**), **Rate (% per year)** (`#cirate`), and **Duration** (`#ciduration`) with **Days / Months / Years** unit tabs (`#ciunits`).
- **Formula:** Annual compounding `A = P × (1 + r / 100)^t` with `1 year = 12 months = 365 days`.
- **Layout, Visualizations & Export:** Ordered top-to-bottom as **Summary & Analysis** (Total Maturity Amount hero card, growth multiple, Principal/Interest/Rate/Duration KPI cards, and Principal vs. Interest composition bar) → **Period Breakdown** table (with color-coded milestone & **Final** row badges) → interactive pure-SVG **Growth Projection** chart (**Curve** smooth Bezier area chart with milestone pins, `Final` callout, and hover/touch crosshair, plus **Bars** stacked view), alongside **Copy result** and **CSV** schedule export (`ciExportCsv()`). Available to both host and phone sessions with zero external dependencies.

### Optional tools
LanX core remains dependency-free. `lanx_core/downloader.py` only shells out when the two optional tools are present:

| Tool | Purpose | Detection |
| --- | --- | --- |
| `yt-dlp` | Site extraction and media fetch | `yt-dlp` on PATH, else importable `yt_dlp` module (`python -m yt_dlp`) |
| `ffmpeg` | MP3 extraction, stream merge/remux, container fallback | `ffmpeg` on PATH |

`capabilities()` caches detection for 30 seconds and reports versions plus an install hint to the UI. Missing tools produce an explicit error instead of a silent failure; LAN P2P is completely unaffected.

### Flow
1. `POST /api/downloader/probe` → `downloader.probe()` runs yt-dlp with `--dump-single-json --skip-download` (60 s timeout) and returns title, description, channel, duration, thumbnail, source, extractor, webpage URL, available qualities, and per-format/quality byte size estimates (`sizes`).
2. `POST /api/downloader/start` → `downloader.start()` validates the URL, format, and quality, creates a job and starts a background thread.
3. The thread runs yt-dlp with `--ignore-config --no-playlist --restrict-filenames --no-part --write-info-json` and a custom `--progress-template`, updating the job (`downloading` → `processing` → `done`/`failed`/`cancelled`). Output goes to a private `tempfile.mkdtemp()` directory; `_apply_info_json()` fills missing title/description/thumbnail/channel/duration/source if the link was not probed beforehand.
4. `--remux-video`/`--merge-output-format` request the container directly; `_ensure_format()` uses ffmpeg as a fallback so the final extension always matches MP3/MP4/MKV. The file is moved to `state.downloads_dir` via `unique_path()` and appended to `state.downloads` (so it appears under Saved downloads in LAN mode). MP3 "Best" uses yt-dlp's `0` (best available) rather than a fixed bitrate.
5. `GET /api/state` includes `downloader: {capabilities, jobs, history, downloads_dir}`. Finished jobs and asset downloads (`POST /api/downloader/history/record` for thumbnail, title `.txt`, or description `.txt`) are saved to `state.downloader_history` so history survives restarts. `GET /api/downloader/file?id=...` serves completed downloaded files (`?inline=1` for in-popup playback, default `attachment` for downloading); `POST /api/downloader/cancel` terminates the subprocess; `POST /api/downloader/clear` drops finished jobs; `POST /api/downloader/history/clear` clears persisted history.
6. The main downloader panel separates **Details** (first) and **Output format** tabs (both disabled during initial boot, probing, and download start), displays estimated file sizes in each quality box, and shows a large thumbnail preview with a **Download thumbnail** button plus copy/save-as-`.txt` actions for title and description. The right-hand **Downloads** rail lists active jobs and saved history with search and **All / Active / Done** filters; clicking a record opens a popup (`#previewmodal`) to play video/audio inline, view the thumbnail, or copy/download the asset, while clicking **Details** toggles its metadata card. Thumbnails are proxied through `GET /api/downloader/thumbnail?url=...&download=1` (same-origin, SSRF-checked, redirect-revalidated, 4 MB cap and 1-hour cache) so the existing `img-src 'self'` CSP stays intact.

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
  - `POST /api/file/meta` (user/host) — update `pinned` and `tags` (updates owner catalog/gossip or local per-user override on received files)
  - `POST /api/file/share-link` (user/host, owner) — returns token-gated public download URL (file must not be private)
  - `GET /public/file?id=...&token=...&name=...` (public, token-gated) — direct download for shared public/selected file
  - `POST /api/file/delete` (user/host) — delete owned file and emit tombstone
  - `POST /api/file/hide` (user/host) — remove a shared file from the user's Received list
  - `GET /api/file/stream?id=...` (user/host) — authenticated in-app/browser stream
  - `GET /api/files/archive?ids=<id,id,...>&name=<name>.zip` (user/host) — streams selected visible files as a ZIP archive
  - `POST /api/download` (host) — parallel chunked download (`<= 1 MB` single chunk, `> 1 MB` up to 6 parallel 256 KB+ chunks + SHA-256 verification) and persists chosen `dir`
  - `POST /api/download/bulk` (host) — saves multiple selected files (individually or `as_zip: true`) directly into `dir`, persists `dir`, and returns exact `saved`/`failed` results
  - `GET /api/fs/list`, `POST /api/fs/mkdir`, `POST /api/library/add`, `POST /api/download/delete` (host)
- **Peers, Chat, Settings & Autostart**:
  - `POST /api/peer/add` (host) — manual peer bootstrap by address (`host[:port]`/URL), resolves and stores peer, then use `/connect`
  - `POST /connect`, `/connection/accept`, `/connection/reject`, `/connection/remove` (host)
  - `POST /connection/request`, `/connection/accepted`, `/connection/rejected` (`peer_auth` signed)
  - `POST /connection/removed`, `/gossip`, `/chat`, `GET /api/file-manifest`, `GET /api/file-chunk` (`peer_pair` signed)
  - `POST /api/chat` (user/host), `POST /api/settings` (host; `downloads_dir`, `name`, `passcode`, etc.)
  - `GET /api/autostart/status`, `POST /api/autostart` (host) — query or toggle login autostart (`lanx_core/autostart.py`)

 - **Link Downloader** (host; optional tools):
   - `GET /api/downloader/status` — tool availability, versions, recent jobs, history, downloads dir
   - `GET /api/downloader/thumbnail?url=...&download=1` — proxied thumbnail (same-origin image / attachment)
   - `GET /api/downloader/file?id=...&inline=1` — serve completed downloaded video/audio file (`inline=1` for modal playback, attachment by default)
   - `POST /api/downloader/probe` — `{"url": ...}` → title/description/channel/duration/thumbnail/source/extractor/webpage_url/formats/qualities/sizes
   - `POST /api/downloader/start` — `{"url": ..., "format": "mp3|mp4|mkv", "quality"?: ..., "name"?: ..., "meta"?: {...}}` → job
   - `POST /api/downloader/cancel` — `{"id": ...}`; `POST /api/downloader/clear` — forget finished jobs
   - `POST /api/downloader/history/record` — record thumbnail/title/description downloads into persisted history; `POST /api/downloader/history/clear` — clear saved history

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
| `--downloads DIR` | `./received` or `~/LanX` | Base directory for `library/`, `.lanx_state.json`, and initial default downloads |
| `--passcode CODE` | `""` | Shared group passcode |
| `--no-browser` | `false` | Do not open a browser tab on startup |
| `--autostart {on,off}` | `none` | Enable or disable starting LanX automatically at login |
| `--verbose` | `false` | Log HTTP requests to stderr |

### Firewall Rules (LAN)
On Ubuntu/Debian (`ufw`), allow the discovery and HTTP ports so other LAN devices can reach the portal (`4444`) and peer transfers (`8321`):
```bash
sudo ufw allow 8321,4444/tcp
sudo ufw allow 45231/udp
```

### Public Link & Reverse Proxy / VPN Note
For internet exposure, wrap LanX with an HTTPS/TLS reverse proxy or VPN (such as Tailscale or Cloudflare Tunnel). LanX signs and authenticates peer control requests, while HTTP file/chat payloads are unencrypted without TLS/VPN.

---

## Persistence & State Format

State is serialized inside `AppState._save_lock` / `AppState.lock` via `json.dumps()` and written atomically (`<path>.<rand>.tmp` -> `os.chmod(..., 0o600)` -> `os.replace`) to `.lanx_state.json` inside the data directory:
- `device_id`, `session_key`, `admin_secret` (legacy/internal), `name`, `auth` (PBKDF2/SHA-256 digest, never plaintext passcode), `downloads_dir` (preserved across restarts once saved)
- `network_mode`, `public_host`, `wan_profile` (persisted state fields)
- `connections`, `peer_keys` (hex pairwise DH keys), `known`, `adj`
- `files` (includes `share_token`, `pinned`, `tags`), `catalog` (no `share_token`), `deleted`, `hidden`, `local_meta` (per-user pin/tag overrides for received files), `clients`, `downloads`, `downloader_history` (last 60 finished link/asset downloads), `chat` (last 100 messages)

### Implementation notes
- Active downloader jobs (`yt-dlp`) live in memory only, while finished link and asset downloads are persisted in `state.downloader_history` (up to 60 entries) and completed media files are also appended to `state.downloads` under **Saved downloads**.
- **Not implemented yet (recommended next):**
  - Native HTTPS/TLS option (currently rely on reverse proxy/VPN).
  - Optional link expiry/revocation/one-time download limits for `/public/file` tokens.
  - Optional UI indicator to regenerate/revoke per-file share links.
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
