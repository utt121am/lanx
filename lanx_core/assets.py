"""Static UI asset loader with mtime-based caching and zipapp/package support."""

import os
import pkgutil
import sys
import threading


def _resolve_ui_dir():
    base = getattr(sys, "_MEIPASS", None)
    if base:
        for rel in (("lanx_core", "ui"), ("ui",)):
            candidate = os.path.join(base, *rel)
            if os.path.isdir(candidate):
                return candidate
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui")


UI_DIR = _resolve_ui_dir()

UI_ROUTES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
}

PORTAL_ROUTES = {
    "/": ("portal.html", "text/html; charset=utf-8"),
    "/index.html": ("portal.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/portal.js": ("portal.js", "application/javascript; charset=utf-8"),
}

_CACHE = {}
_CACHE_LOCK = threading.Lock()


def get_asset(path, routes=UI_ROUTES):
    """Return (bytes, content_type) for a whitelisted asset route, or (None, None)."""
    spec = routes.get(path)
    if not spec:
        return None, None
    filename, content_type = spec
    asset_path = os.path.join(UI_DIR, filename)
    if os.path.isfile(asset_path):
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

    with _CACHE_LOCK:
        cached = _CACHE.get(filename)
        if cached and cached[0] is None:
            return cached[1], content_type
    content = pkgutil.get_data("lanx_core", f"ui/{filename}")
    if content is None:
        raise FileNotFoundError(f"UI asset not found: {filename}")
    with _CACHE_LOCK:
        _CACHE[filename] = (None, content)
    return content, content_type


def get_ui_asset(path):
    return get_asset(path, UI_ROUTES)


def get_portal_asset(path):
    return get_asset(path, PORTAL_ROUTES)
