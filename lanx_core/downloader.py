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
import uuid
from urllib.parse import urlparse

from .utils import safe_filename, unique_path

FORMATS = ("mp3", "mp4", "mkv")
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

_URL_RE = re.compile(r"^https?://", re.I)
_JOBS = {}
_LOCK = threading.Lock()
_CAP_CACHE = {}
_CAP_TTL = 30.0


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
        bitrate = "192K" if quality == BEST_QUALITY else quality.upper() + "K"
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
    """Fetch title/duration/thumbnail metadata without downloading media."""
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
    return {
        "title": str(data.get("title") or "")[:200],
        "duration": data.get("duration") if isinstance(data.get("duration"), (int, float)) else None,
        "thumbnail": str(data.get("thumbnail") or "")[:1000],
        "extractor": str(data.get("extractor_key") or data.get("extractor") or "")[:80],
        "webpage_url": str(data.get("webpage_url") or url)[:1000],
        "formats": [str(f.get("format_note") or f.get("ext") or "")
                    for f in (data.get("formats") or [])[:12] if isinstance(f, dict)],
        "qualities": _qualities_from_formats(data.get("formats")),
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
        bitrate = "192K" if quality == BEST_QUALITY else quality.upper() + "K"
        attempts = [common + ["-vn", "-c:a", "libmp3lame", "-b:a", bitrate, target]]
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


def _run(job, state, url, fmt, title, quality):
    tmpdir = tempfile.mkdtemp(prefix="lanx-dl-")
    proc = None
    try:
        cmd = _base_args() + ["--progress", "--progress-template", PROGRESS_TEMPLATE,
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
        if job.get("_cancel"):
            _set(job, status="cancelled", finished=time.time(),
                 error="Cancelled by user")
            return
        if rc != 0:
            raise RuntimeError(job.get("error") or ("yt-dlp exited with code %s" % rc))

        source = _ensure_format(_output_file(tmpdir, fmt), fmt, tmpdir, quality)
        ext = os.path.splitext(source)[1].lower().lstrip(".") or fmt
        dest_dir = os.path.abspath(state.downloads_dir)
        os.makedirs(dest_dir, exist_ok=True)
        final_name = safe_filename(title or job.get("title") or "download")
        dest = unique_path(dest_dir, "%s.%s" % (final_name, ext))
        shutil.move(source, dest)
        size = os.path.getsize(dest)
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


def start(state, raw_url, fmt, name="", extractor="", quality=BEST_QUALITY):
    """Start a background download and return its public job dict."""
    fmt = _validate_format(fmt)
    quality = normalize_quality(fmt, quality)
    url = safe_url(raw_url)
    cap = capabilities()
    if not cap["yt_dlp"]:
        raise RuntimeError("yt-dlp is not installed on this computer")
    if not cap["ffmpeg"]:
        raise RuntimeError("ffmpeg is not installed on this computer")
    title = safe_filename(str(name or "") or "")
    if not title:
        parsed = urlparse(url)
        title = safe_filename(os.path.basename(parsed.path) or parsed.hostname or "download")
    job_id = uuid.uuid4().hex[:14]
    job = {
        "id": job_id, "url": url, "format": fmt, "title": title,
        "quality": quality,
        "status": "queued", "name": "", "path": "", "size": 0,
        "downloaded": 0, "percent": "0%", "speed": "", "eta": "",
        "error": "", "started": time.time(), "finished": 0,
        "extractor": str(extractor or "")[:80], "_cancel": False, "_proc": None,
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
