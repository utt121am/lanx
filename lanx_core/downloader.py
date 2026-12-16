"""Optional link downloader: social-media / direct media URLs -> mp3, mp4 or mkv.

LanX itself stays dependency-free.  This module shells out to ``yt-dlp`` when
it is installed and uses ``ffmpeg`` for audio extraction / stream merging.
When either tool is missing the UI gets an actionable hint instead of a
silent failure.  Nothing from this module is needed for LAN P2P sharing.
"""

import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
from urllib.parse import urlparse

from .utils import safe_filename, unique_path

FORMATS = ("mp3", "mp4", "mkv")
ASSET_FORMATS = ("thumbnail", "title", "description")
# Video resolution caps (height in pixels) and MP3 bitrates (kbps).
VIDEO_QUALITIES = (144, 240, 360, 480, 720, 1080, 1440, 2160)
AUDIO_QUALITIES = (64, 128, 192, 320)
BEST_QUALITY = "best"
PROGRESS_PREFIX = "LANXPROG|"
PROGRESS_TEMPLATE = (
    PROGRESS_PREFIX
    + "%(progress._percent_str)s|%(progress.downloaded_bytes)s|"
      "%(progress.total_bytes)s|%(progress.speed_str)s|%(progress.eta_str)s"
)
DONE_STATES = ("done", "failed", "cancelled")
ACTIVE_STATES = ("queued", "downloading", "processing")
HISTORY_LIMIT = 60
MAX_DESCRIPTION = 2000
MAX_THUMB_BYTES = 4 * 1024 * 1024
THUMB_TTL = 3600.0
THUMB_CACHE_LIMIT = 24

_URL_RE = re.compile(r"^https?://", re.I)
_JOBS = {}
_LOCK = threading.Lock()
_CAP_CACHE = {}
_CAP_TTL = 30.0
_THUMB_CACHE = {}  # url -> (fetched_at, bytes, content_type)

_SOURCE_LABELS = (
    ("youtube", "YouTube"), ("facebook", "Facebook"), ("instagram", "Instagram"),
    ("tiktok", "TikTok"), ("twitter", "X / Twitter"), ("x", "X / Twitter"),
    ("reddit", "Reddit"), ("vimeo", "Vimeo"), ("dailymotion", "Dailymotion"),
    ("soundcloud", "SoundCloud"), ("spotify", "Spotify"), ("twitch", "Twitch"),
    ("pinterest", "Pinterest"), ("telegram", "Telegram"), ("whatsapp", "WhatsApp"),
    ("bilibili", "Bilibili"), ("linkedin", "LinkedIn"), ("mastodon", "Mastodon"),
)


# -- tool discovery ---------------------------------------------------------- #

def _tool_command():
    """Return an argv prefix that invokes yt-dlp, or None when unavailable."""
    exe = shutil.which("yt-dlp")
    if exe:
        return [exe]
    try:
        import importlib.util
        if importlib.util.find_spec("yt_dlp"):
            return [sys.executable, "-m", "yt_dlp"]
    except Exception:
        pass
    return None


def _tool_version(argv):
    try:
        proc = subprocess.run(argv + ["--version"], capture_output=True,
                              text=True, timeout=8)
        for line in (proc.stdout or proc.stderr or "").splitlines():
            if line.strip():
                return line.strip()[:80]
    except Exception:
        pass
    return ""


def capabilities():
    """Return cached availability information for yt-dlp and ffmpeg."""
    now = time.time()
    with _LOCK:
        cached = _CAP_CACHE.get("cap")
    if cached and now - cached[0] < _CAP_TTL:
        return dict(cached[1])

    yt = _tool_command()
    ffmpeg = shutil.which("ffmpeg")
    yt_version = _tool_version(yt) if yt else ""
    ffmpeg_version = ""
    if ffmpeg:
        try:
            proc = subprocess.run([ffmpeg, "-version"], capture_output=True,
                                  text=True, timeout=8)
            ffmpeg_version = (proc.stdout or "").splitlines()[0][:80] if proc.stdout else ""
        except Exception:
            pass
    info = {
        "yt_dlp": bool(yt),
        "ffmpeg": bool(ffmpeg),
        "yt_dlp_version": yt_version,
        "ffmpeg_version": ffmpeg_version,
        "ready": bool(yt and ffmpeg),
        "hint": ("Ready: yt-dlp + ffmpeg detected." if (yt and ffmpeg) else
                 "Install yt-dlp (pip install -U yt-dlp) and ffmpeg, then restart LanX."),
    }
    with _LOCK:
        _CAP_CACHE["cap"] = (now, info)
    return dict(info)


# -- URL validation ---------------------------------------------------------- #

def safe_url(raw):
    """Validate a download link and block local/private network targets (SSRF).

    yt-dlp is handed a single argv element (never a shell), and configuration
    files are ignored, so user input cannot turn into extra command options.
    """
    url = str(raw or "").strip()
    if not url or len(url) > 4096 or not _URL_RE.match(url):
        raise ValueError("Only http:// and https:// links are supported")
    parsed = urlparse(url)
    host = parsed.hostname
    if not host:
        raise ValueError("Link does not contain a host")
    try:
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    except ValueError as exc:
        raise ValueError("Link has an invalid port") from exc
    try:
        infos = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as exc:
        raise ValueError("Could not resolve that host") from exc
    if not infos:
        raise ValueError("Could not resolve that host")
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except ValueError:
            continue
        if (ip.is_loopback or ip.is_private or ip.is_link_local or
                ip.is_reserved or ip.is_multicast or ip.is_unspecified):
            raise ValueError("Private or local network links are not allowed")
    return url


def source_label(extractor="", url=""):
    """Turn an yt-dlp extractor key / URL host into a friendly source name."""
    key = str(extractor or "").strip().lower()
    for needle, label in _SOURCE_LABELS:
        if (key == needle if needle == "x" else needle in key):
            return label
    host = ""
    try:
        host = str(urlparse(str(url or "")).hostname or "").lower()
    except Exception:
        pass
    if host:
        parts = set(host.split("."))
        for needle, label in _SOURCE_LABELS:
            if needle in parts or (needle != "x" and needle in host):
                return label
        clean = host[4:] if host.startswith("www.") else host
        return clean[:40].title()
    return "Web link"


class _SafeThumbnailRedirect(urllib.request.HTTPRedirectHandler):
    """Re-validate every redirect target before following it."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        safe_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def thumbnail_bytes(url):
    """Fetch (and cache) a thumbnail image, with SSRF and size guards.

    Returns ``(data, content_type)``. The bytes are served from LanX's own
    origin so the UI can display and download them without weakening CSP.
    """
    clean = safe_url(url)
    now = time.time()
    with _LOCK:
        cached = _THUMB_CACHE.get(clean)
    if cached and now - cached[0] < THUMB_TTL:
        return cached[1], cached[2]

    request = urllib.request.Request(clean, headers={"User-Agent": "LanX/3.0"})
    opener = urllib.request.build_opener(_SafeThumbnailRedirect())
    with opener.open(request, timeout=12) as response:
        content_type = (response.headers.get("Content-Type") or "image/jpeg")
        content_type = content_type.split(";", 1)[0].strip().lower()
        if not content_type.startswith("image/"):
            raise ValueError("Thumbnail link did not return an image")
        data = response.read(MAX_THUMB_BYTES + 1)
    if not data:
        raise ValueError("Thumbnail is empty")
    if len(data) > MAX_THUMB_BYTES:
        raise ValueError("Thumbnail is too large")
    with _LOCK:
        if len(_THUMB_CACHE) >= THUMB_CACHE_LIMIT:
            oldest = min(_THUMB_CACHE, key=lambda key: _THUMB_CACHE[key][0])
            _THUMB_CACHE.pop(oldest, None)
        _THUMB_CACHE[clean] = (now, data, content_type)
    return data, content_type


# -- format selection -------------------------------------------------------- #

def _validate_format(fmt):
    """Normalize and validate an output container name against FORMATS."""
    value = str(fmt or "").strip().lower()
    if value not in FORMATS:
        raise ValueError("Format must be one of: %s" % ", ".join(FORMATS))
    return value


def quality_options(fmt):
    """Return the selectable quality values for a container."""
    fmt = _validate_format(fmt)
    values = AUDIO_QUALITIES if fmt == "mp3" else VIDEO_QUALITIES
    return [BEST_QUALITY] + [str(value) for value in values]


def normalize_quality(fmt, quality):
    """Validate a user-supplied quality against a fixed allowlist."""
    fmt = _validate_format(fmt)
    value = str(quality or BEST_QUALITY).strip().lower().replace("p", "")
    if value not in quality_options(fmt):
        raise ValueError("Unsupported quality for %s: %s" % (fmt.upper(), quality))
    return value


_APPROX_TOTAL_KBPS = (
    (144, 350), (240, 550), (360, 880), (480, 1330),
    (720, 2630), (1080, 4700), (1440, 9200), (2160, 18200),
)


def _positive_num(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        return float(value)
    return 0.0


def _entry_bytes(entry, duration):
    """Return exact, approximate, or bitrate-derived byte size for a format entry."""
    for key in ("filesize", "filesize_approx"):
        size = _positive_num(entry.get(key))
        if size > 0:
            return int(size)
    if duration > 0:
        kbps = _positive_num(entry.get("tbr"))
        if kbps <= 0:
            kbps = _positive_num(entry.get("vbr")) + _positive_num(entry.get("abr"))
        if kbps > 0:
            return int(kbps * 125.0 * duration)
    return 0


def _approx_video_bytes(height, duration):
    if duration <= 0 or not height:
        return 0
    for tier, kbps in _APPROX_TOTAL_KBPS:
        if height <= tier:
            return int(kbps * 125.0 * duration)
    return int(_APPROX_TOTAL_KBPS[-1][1] * 125.0 * duration)


def _best_audio_bytes(formats, duration, prefer_m4a=False):
    best_any = 0
    best_m4a = 0
    for entry in formats:
        vcodec = str(entry.get("vcodec") or "").lower()
        acodec = str(entry.get("acodec") or "").lower()
        is_audio = (vcodec == "none" and acodec != "none") or (
            entry.get("height") is None and _positive_num(entry.get("abr")) > 0
        )
        if not is_audio:
            continue
        size = _entry_bytes(entry, duration)
        if size <= 0:
            continue
        if size > best_any:
            best_any = size
        if prefer_m4a and str(entry.get("ext") or "").lower() == "m4a" and size > best_m4a:
            best_m4a = size
    if prefer_m4a and best_m4a > 0:
        return best_m4a
    if best_any > 0:
        return best_any
    return int(128 * 125.0 * duration) if duration > 0 else 0


def _video_sizes(formats, duration, heights, fmt, top_bytes):
    audio_bytes = _best_audio_bytes(formats, duration, prefer_m4a=(fmt == "mp4"))
    by_height = {}
    for entry in formats:
        height = entry.get("height")
        if not (isinstance(height, int) and not isinstance(height, bool) and 144 <= height <= 4320):
            continue
        if str(entry.get("vcodec") or "").lower() == "none":
            continue
        base = _entry_bytes(entry, duration)
        if base <= 0:
            continue
        video_only = str(entry.get("acodec") or "").lower() == "none"
        total = base + audio_bytes if video_only else base
        pref = 1 if (fmt == "mp4" and str(entry.get("ext") or "").lower() == "mp4") else 0
        prev = by_height.get(height)
        if prev is None or (pref, total) > prev:
            by_height[height] = (pref, total)

    resolved = {h: pair[1] for h, pair in by_height.items()}
    for h in heights:
        if h not in resolved:
            fallback = _approx_video_bytes(h, duration)
            if fallback > 0:
                resolved[h] = fallback

    sizes = {}
    for target in VIDEO_QUALITIES:
        eligible = [h for h in resolved if h <= target]
        if eligible:
            sizes[str(target)] = resolved[max(eligible)]
    if resolved:
        sizes[BEST_QUALITY] = resolved[max(resolved)]
    elif top_bytes > 0:
        sizes[BEST_QUALITY] = top_bytes
    return sizes


def _estimate_quality_sizes(data):
    """Return estimated output byte sizes keyed by format -> quality option."""
    duration = _positive_num(data.get("duration"))
    formats = [f for f in (data.get("formats") or []) if isinstance(f, dict)]
    heights = _qualities_from_formats(formats)
    top_bytes = _entry_bytes(data, duration)

    mp3_sizes = {}
    if duration > 0:
        # yt-dlp --audio-quality 0 targets LAME V0 (~245 kbps average).
        mp3_sizes[BEST_QUALITY] = int(245 * 125.0 * duration)
        for bitrate in AUDIO_QUALITIES:
            mp3_sizes[str(bitrate)] = int(bitrate * 125.0 * duration)

    return {
        "mp3": mp3_sizes,
        "mp4": _video_sizes(formats, duration, heights, "mp4", top_bytes),
        "mkv": _video_sizes(formats, duration, heights, "mkv", top_bytes),
    }


def _qualities_from_formats(formats):
    """Extract the distinct video heights advertised by yt-dlp metadata."""
    heights = set()
    for entry in formats or []:
        if not isinstance(entry, dict):
            continue
        height = entry.get("height")
        if isinstance(height, int) and not isinstance(height, bool) and 144 <= height <= 4320:
            heights.add(height)
    return sorted(heights)


def _format_args(fmt, quality=BEST_QUALITY):
    """Return the yt-dlp argv fragment for the container and quality."""
    fmt = _validate_format(fmt)
    quality = normalize_quality(fmt, quality)
    if fmt == "mp3":
        # yt-dlp treats 0 as "best available" rather than a fixed bitrate.
        bitrate = "0" if quality == BEST_QUALITY else quality.upper() + "K"
        return ["-f", "bestaudio/best", "--extract-audio", "--audio-format", "mp3",
                "--audio-quality", bitrate]
    if quality == BEST_QUALITY:
        selector = ("bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
                    if fmt == "mp4" else "bestvideo+bestaudio/best")
    else:
        # "up to <height>p" is more robust than demanding an exact height.
        selector = "bestvideo[height<=%s]+bestaudio/best[height<=%s]/best" % (quality, quality)
        if fmt == "mp4":
            selector = ("bestvideo[height<=%s][ext=mp4]+bestaudio[ext=m4a]/" % quality +
                        selector)
    if fmt == "mp4":
        return ["-f", selector, "--merge-output-format", "mp4", "--remux-video", "mp4"]
    return ["-f", selector, "--merge-output-format", "mkv", "--remux-video", "mkv"]


def _base_args():
    cmd = list(_tool_command() or [])
    # --ignore-config stops user config files from adding --exec or other hooks.
    cmd += ["--ignore-config", "--no-playlist", "--restrict-filenames",
            "--no-part", "--no-warnings", "--newline",
            "--socket-timeout", "20", "--retries", "2"]
    return cmd


def probe(raw_url):
    """Fetch title/description/thumbnail metadata without downloading media."""
    if not _tool_command():
        raise RuntimeError("yt-dlp is not installed on this computer")
    url = safe_url(raw_url)
    cmd = _base_args() + ["--dump-single-json", "--skip-download", url]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Reading link info timed out") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or "").strip().splitlines()
        raise RuntimeError(detail[-1][:300] if detail else "Could not read that link")
    try:
        data = json.loads(proc.stdout)
    except (ValueError, TypeError) as exc:
        raise RuntimeError("Link returned invalid metadata") from exc
    extractor = str(data.get("extractor_key") or data.get("extractor") or "")[:80]
    webpage_url = str(data.get("webpage_url") or url)[:1000]
    return {
        "title": str(data.get("title") or "")[:200],
        "description": str(data.get("description") or "")[:MAX_DESCRIPTION],
        "channel": str(data.get("channel") or data.get("uploader") or "")[:120],
        "duration": data.get("duration") if isinstance(data.get("duration"), (int, float)) else None,
        "thumbnail": str(data.get("thumbnail") or "")[:1000],
        "extractor": extractor,
        "source": source_label(extractor, webpage_url or url),
        "webpage_url": webpage_url,
        "formats": [str(f.get("format_note") or f.get("ext") or "")
                    for f in (data.get("formats") or [])[:12] if isinstance(f, dict)],
        "qualities": _qualities_from_formats(data.get("formats")),
        "sizes": _estimate_quality_sizes(data),
    }


# -- job helpers ------------------------------------------------------------- #

def _public(job):
    return {k: v for k, v in job.items() if not k.startswith("_")}


def jobs(limit=25):
    with _LOCK:
        ordered = sorted(_JOBS.values(), key=lambda j: j.get("started", 0), reverse=True)
        return [_public(j) for j in ordered[:limit]]


def status(state=None):
    """Snapshot used by /api/state and /api/downloader/status."""
    result = {
        "capabilities": capabilities(),
        "jobs": jobs(),
        "history": list(getattr(state, "downloader_history", [])[:HISTORY_LIMIT]) if state is not None else [],
        "downloads_dir": os.path.abspath(state.downloads_dir) if state is not None else "",
    }
    return result


def _set(job, **values):
    with _LOCK:
        job.update(values)


def _number(raw):
    try:
        return int(float(str(raw).strip()))
    except (TypeError, ValueError):
        return 0


def _consume_line(job, line):
    """Update a job from one line of yt-dlp output."""
    with _LOCK:
        if job.get("_cancel") or job.get("status") == "cancelled":
            return
    if line.startswith(PROGRESS_PREFIX):
        parts = line[len(PROGRESS_PREFIX):].split("|")
        if len(parts) >= 5:
            _set(job, percent=parts[0].strip(), downloaded=_number(parts[1]),
                 size=_number(parts[2]) or job.get("size", 0),
                 speed=parts[3].strip(), eta=parts[4].strip(),
                 status="downloading")
        return
    low = line.lower()
    if any(word in low for word in ("extracting audio", "post-processing",
                                    "merging formats", "converting")):
        _set(job, status="processing")
    if "error" in low or "unsupported url" in low or "sign in to confirm" in low:
        _set(job, error=line.strip()[:300])


def _output_file(tmpdir, fmt):
    skip = (".part", ".ytdl", ".jpg", ".png", ".webp", ".info.json", ".vtt", ".mhtml")
    candidates = []
    for name in os.listdir(tmpdir):
        if name.lower().endswith(skip):
            continue
        path = os.path.join(tmpdir, name)
        if os.path.isfile(path) and not os.path.islink(path):
            candidates.append(path)
    if not candidates:
        raise RuntimeError("yt-dlp produced no output file")
    return max(candidates, key=os.path.getsize)


def _ensure_format(source, fmt, tmpdir, quality=BEST_QUALITY):
    """Guarantee the output container matches the selected format."""
    if os.path.splitext(source)[1].lower().lstrip(".") == fmt:
        return source
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required to produce %s files" % fmt.upper())
    target = os.path.join(tmpdir, "converted." + fmt)
    common = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", source]
    if fmt == "mp3":
        audio_args = (["-q:a", "0"] if quality == BEST_QUALITY
                      else ["-b:a", quality.upper() + "K"])
        attempts = [common + ["-vn", "-c:a", "libmp3lame"] + audio_args + [target]]
    else:
        attempts = [common + ["-c", "copy", target],
                    common + ["-c:v", "libx264", "-preset", "veryfast",
                              "-c:a", "aac", "-b:a", "192K", target]]
    last_error = ""
    for args in attempts:
        try:
            proc = subprocess.run(args, capture_output=True, text=True, timeout=900)
            lines = (proc.stderr or "").strip().splitlines()
            last_error = lines[-1][:200] if lines else ("ffmpeg exited with code %s" % proc.returncode)
        except Exception as exc:
            last_error = str(exc)[:200]
        if os.path.isfile(target) and os.path.getsize(target) > 0:
            return target
    raise RuntimeError("Could not convert media to %s: %s" % (fmt.upper(), last_error))


def _record_history(state, job):
    """Persist one finished/cancelled job so history survives restarts."""
    with _LOCK:
        status = job.get("status", "failed")
        if status not in DONE_STATES:
            return
        entry = {key: job.get(key) for key in (
            "id", "title", "description", "thumbnail", "source", "channel",
            "duration", "webpage_url", "url", "format", "quality",
            "status", "name", "path", "size", "error", "started", "finished",
        )}
    with state.lock:
        history = list(getattr(state, "downloader_history", []))
        history = [item for item in history if item.get("id") != entry.get("id")]
        history.insert(0, entry)
        state.downloader_history = history[:HISTORY_LIMIT]
    state.save()


def clear_history(state):
    """Forget persisted link-download history (running jobs are unaffected)."""
    with state.lock:
        state.downloader_history = []
    state.save()
    return True


def record_asset(state, raw_url="", kind="thumbnail", title="", description="",
                 thumbnail="", source="", channel="", duration=None, webpage_url=""):
    """Record a thumbnail/title/description download into persisted history."""
    fmt = str(kind or "").strip().lower()
    if fmt not in ASSET_FORMATS:
        raise ValueError("Unsupported asset type: %s" % kind)
    clean_url = safe_url(raw_url) if raw_url else ""
    page_url = str(webpage_url or clean_url)[:1000]
    if page_url:
        safe_url(page_url)
    thumb = str(thumbnail or "")[:1000]
    if thumb:
        safe_url(thumb)
    title_str = str(title or "")[:200]
    desc_str = str(description or "")[:MAX_DESCRIPTION]
    if fmt == "thumbnail" and not thumb:
        raise ValueError("Thumbnail URL is required")
    if fmt == "title" and not title_str:
        raise ValueError("Title is required")
    if fmt == "description" and not desc_str:
        raise ValueError("Description is required")
    now = time.time()
    base_name = safe_filename(title_str or "download")
    if fmt == "thumbnail":
        name = "thumbnail-%s.jpg" % base_name
        size = 0
    else:
        text_val = title_str if fmt == "title" else desc_str
        name = "%s-%s.txt" % (base_name, fmt)
        size = len(text_val.encode("utf-8"))
    entry = {
        "id": "asset-" + uuid.uuid4().hex[:12],
        "title": title_str or name,
        "description": desc_str,
        "thumbnail": thumb,
        "source": str(source or "")[:80] or source_label("", page_url),
        "channel": str(channel or "")[:120],
        "duration": duration if isinstance(duration, (int, float)) else None,
        "webpage_url": page_url,
        "url": clean_url or page_url,
        "format": fmt,
        "quality": fmt,
        "status": "done",
        "name": name,
        "path": "",
        "size": size,
        "error": "",
        "started": now,
        "finished": now,
    }
    with state.lock:
        history = list(getattr(state, "downloader_history", []))
        history.insert(0, entry)
        state.downloader_history = history[:HISTORY_LIMIT]
    state.save()
    return entry


def downloaded_file(state, job_id):
    """Return ``(path, filename)`` for a completed download job or history entry."""
    jid = str(job_id or "").strip()
    if not jid:
        return None, ""
    item = None
    with _LOCK:
        job = _JOBS.get(jid)
        if job and job.get("status") == "done":
            item = dict(job)
    if item is None and state is not None:
        with state.lock:
            for entry in getattr(state, "downloader_history", []):
                if entry.get("id") == jid and entry.get("status") == "done":
                    item = dict(entry)
                    break
    if not item:
        return None, ""
    path = str(item.get("path") or "")
    if not path or os.path.islink(path) or not os.path.isfile(path):
        return None, ""
    name = safe_filename(item.get("name") or os.path.basename(path) or "download")
    return path, name


def _apply_info_json(job, tmpdir):
    """Fill missing job metadata from yt-dlp's *.info.json when probe was skipped."""
    try:
        info_files = [os.path.join(tmpdir, f) for f in os.listdir(tmpdir) if f.endswith(".info.json")]
    except OSError:
        return
    if not info_files:
        return
    try:
        with open(info_files[0], "r", encoding="utf-8", errors="replace") as handle:
            data = json.load(handle)
    except Exception:
        return
    if not isinstance(data, dict):
        return
    with _LOCK:
        if job.get("_auto_title") and data.get("title"):
            cleaned = safe_filename(str(data.get("title"))[:200])
            if cleaned:
                job["title"] = cleaned
                job["_auto_title"] = False
        if not job.get("description") and data.get("description"):
            job["description"] = str(data.get("description"))[:MAX_DESCRIPTION]
        if not job.get("thumbnail") and data.get("thumbnail"):
            job["thumbnail"] = str(data.get("thumbnail"))[:1000]
        if not job.get("channel") and (data.get("channel") or data.get("uploader")):
            job["channel"] = str(data.get("channel") or data.get("uploader"))[:120]
        if job.get("duration") is None and isinstance(data.get("duration"), (int, float)):
            job["duration"] = data.get("duration")
        if data.get("webpage_url"):
            job["webpage_url"] = str(data.get("webpage_url"))[:1000]
        extractor = str(data.get("extractor_key") or data.get("extractor") or job.get("extractor") or "")[:80]
        if extractor and not job.get("extractor"):
            job["extractor"] = extractor
        if not job.get("source") or job.get("source") == "Web link":
            job["source"] = source_label(extractor, job.get("webpage_url") or job.get("url") or "")


def _run(job, state, url, fmt, title, quality):
    tmpdir = tempfile.mkdtemp(prefix="lanx-dl-")
    proc = None
    try:
        cmd = _base_args() + ["--progress", "--progress-template", PROGRESS_TEMPLATE,
                              "--write-info-json",
                              "-o", os.path.join(tmpdir, "video.%(ext)s")]
        cmd += _format_args(fmt, quality)
        cmd.append(url)
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True,
                                bufsize=1, cwd=tmpdir)
        with _LOCK:
            job["_proc"] = proc
            job["status"] = "downloading"
        for line in proc.stdout:
            _consume_line(job, line.rstrip())
            with _LOCK:
                if job.get("_cancel"):
                    break
        if proc.poll() is None:
            proc.terminate()
        rc = proc.wait(timeout=30)
        with _LOCK:
            cancelled = bool(job.get("_cancel"))
            if cancelled:
                job.update(status="cancelled", finished=time.time(),
                           error="Cancelled by user")
        if cancelled:
            return
        if rc != 0:
            raise RuntimeError(job.get("error") or ("yt-dlp exited with code %s" % rc))

        _apply_info_json(job, tmpdir)
        source = _ensure_format(_output_file(tmpdir, fmt), fmt, tmpdir, quality)
        ext = os.path.splitext(source)[1].lower().lstrip(".") or fmt
        dest_dir = os.path.abspath(state.downloads_dir)
        os.makedirs(dest_dir, exist_ok=True)
        with _LOCK:
            resolved_title = job.get("title") or title
        final_name = safe_filename(resolved_title or "download")
        dest = unique_path(dest_dir, "%s.%s" % (final_name, ext))
        shutil.move(source, dest)
        size = os.path.getsize(dest)
        with _LOCK:
            if job.get("_cancel"):
                job.update(status="cancelled", finished=time.time(),
                           error="Cancelled by user")
                return
        _set(job, status="done", name=os.path.basename(dest), path=dest,
             size=size, downloaded=size, percent="100%", finished=time.time())

        with state.lock:
            state.downloads.append({
                "name": os.path.basename(dest), "path": dest, "size": size,
                "from": "link:" + (job.get("extractor") or "download"),
                "time": time.time(),
            })
        state.save()
    except Exception as exc:
        _set(job, status="failed", error=str(exc)[:300], finished=time.time())
    finally:
        try:
            _record_history(state, job)
        except Exception:
            pass
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=10)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        with _LOCK:
            job["_proc"] = None
        shutil.rmtree(tmpdir, ignore_errors=True)


def start(state, raw_url, fmt, name="", extractor="", quality=BEST_QUALITY, meta=None):
    """Start a background download and return its public job dict.

    *meta* carries optional probe details (description, thumbnail, source,
    duration, webpage_url) so the history/details view can show them later.
    """
    fmt = _validate_format(fmt)
    quality = normalize_quality(fmt, quality)
    url = safe_url(raw_url)
    cap = capabilities()
    if not cap["yt_dlp"]:
        raise RuntimeError("yt-dlp is not installed on this computer")
    if not cap["ffmpeg"]:
        raise RuntimeError("ffmpeg is not installed on this computer")
    explicit_title = safe_filename(str(name or "") or "")
    auto_title = not explicit_title
    title = explicit_title
    if not title:
        parsed = urlparse(url)
        title = safe_filename(os.path.basename(parsed.path) or parsed.hostname or "download")
    meta = meta if isinstance(meta, dict) else {}
    description = str(meta.get("description") or "")[:MAX_DESCRIPTION]
    thumbnail = str(meta.get("thumbnail") or "")[:1000]
    webpage_url = str(meta.get("webpage_url") or url)[:1000]
    duration = meta.get("duration") if isinstance(meta.get("duration"), (int, float)) else None
    source = str(meta.get("source") or "")[:80] or source_label(extractor, webpage_url)
    channel = str(meta.get("channel") or "")[:120]
    job_id = uuid.uuid4().hex[:14]
    job = {
        "id": job_id, "url": url, "format": fmt, "title": title,
        "description": description, "thumbnail": thumbnail, "source": source,
        "channel": channel, "duration": duration, "webpage_url": webpage_url,
        "quality": quality,
        "status": "queued", "name": "", "path": "", "size": 0,
        "downloaded": 0, "percent": "0%", "speed": "", "eta": "",
        "error": "", "started": time.time(), "finished": 0,
        "extractor": str(extractor or "")[:80], "_auto_title": auto_title,
        "_cancel": False, "_proc": None,
    }
    with _LOCK:
        if len(_JOBS) >= 50:
            finished = sorted(
                (j for j in _JOBS.values() if j["status"] in DONE_STATES),
                key=lambda j: j.get("finished") or j.get("started", 0),
            )
            for old in finished[: max(0, len(_JOBS) - 49)]:
                _JOBS.pop(old["id"], None)
        _JOBS[job_id] = job
    threading.Thread(target=_run, args=(job, state, url, fmt, title, quality),
                     daemon=True, name="lanx-downloader-" + job_id).start()
    return _public(job)


def cancel(job_id):
    job_id = str(job_id or "")
    with _LOCK:
        job = _JOBS.get(job_id)
        if not job or job["status"] in DONE_STATES:
            return False
        job["_cancel"] = True
        job["status"] = "cancelled"
        proc = job.get("_proc")
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
        except Exception:
            pass
    return True


def clear():
    with _LOCK:
        for job_id in [key for key, job in _JOBS.items() if job["status"] in DONE_STATES]:
            _JOBS.pop(job_id, None)
    return True
