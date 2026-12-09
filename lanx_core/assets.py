"""Static UI asset loader with mtime-based in-memory caching."""

import os
import threading

UI_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ui")

UI_ROUTES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
}

_CACHE = {}
_CACHE_LOCK = threading.Lock()


def get_ui_asset(path):
    """Return (bytes, content_type) for a whitelisted UI route, or (None, None)."""
    spec = UI_ROUTES.get(path)
    if not spec:
        return None, None
    filename, content_type = spec
    asset_path = os.path.join(UI_DIR, filename)
    mtime = os.path.getmtime(asset_path)
    with _CACHE_LOCK:
        cached = _CACHE.get(filename)
        if cached and cached[0] == mtime:
            return cached[1], content_type
    with open(asset_path, "rb") as handle:
        content = handle.read()
    with _CACHE_LOCK:
        _CACHE[filename] = (mtime, content)
    return content, content_type
