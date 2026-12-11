"""Dedicated unauthenticated LAN HTTP server for OS-specific LanX downloads."""

import json
import os
import socket
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

from .assets import get_portal_asset
from .config import PACKAGE_VERSION
from .packager import PortalPackager
from .qr import qr_svg
from .utils import valid_host_header


class PortalServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, req, client_address):
        _, exc, _ = sys.exc_info()
        if isinstance(exc, (ConnectionResetError, BrokenPipeError, ConnectionAbortedError,
                            TimeoutError, socket.timeout)):
            return
        super().handle_error(req, client_address)


class PortalHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "LanX-Portal/3.0"
    timeout = 30
    portal_info = None
    packager = None
    verbose = False

    def handle_one_request(self):
        try:
            super().handle_one_request()
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError,
                TimeoutError, socket.timeout, OSError):
            self.close_connection = True

    def log_message(self, fmt, *args):
        if self.verbose:
            super().log_message(fmt, *args)

    def _valid_host_header(self):
        return valid_host_header(
            self.headers.get("Host"),
            self.portal_info["portal_port"],
            self.portal_info["ip"],
            self.connection,
        )

    def _portal_origin(self):
        host_hdr = (self.headers.get("Host") or "").strip()
        if host_hdr:
            return f"http://{host_hdr}"
        return f"http://{self.portal_info['ip']}:{self.portal_info['portal_port']}"

    def _respond(self, status, body, content_type="application/json; charset=utf-8",
                 extra_headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            for key, value in (extra_headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            self.close_connection = True

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self._valid_host_header():
            self._respond(403, {"error": "invalid host header"})
            return
        if (self.headers.get("Sec-Fetch-Site") or "").strip().lower() == "cross-site":
            self._respond(403, {"error": "cross-site request blocked"})
            return

        path = urlparse(self.path).path
        if path in ("/", "/index.html", "/style.css", "/portal.js"):
            try:
                body, content_type = get_portal_asset(path)
            except OSError as exc:
                self._respond(500, {"error": str(exc)})
                return
            headers = {}
            if path in ("/", "/index.html"):
                headers["Content-Security-Policy"] = (
                    "default-src 'self'; script-src 'self'; "
                    "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                    "form-action 'self'; frame-ancestors 'none'; "
                    "base-uri 'none'; object-src 'none'"
                )
            self._respond(200, body, content_type, headers)
            return

        if path == "/api/qr.svg":
            query = urlparse(self.path).query
            # query parsing without extra import; minimal support for text=...
            text = ""
            if query:
                for part in query.split("&"):
                    if part.startswith("text="):
                        text = unquote(part[5:].replace("+", " "))
                        break
            if not text:
                text = self._portal_origin() + "/"
            try:
                svg = qr_svg(text)
            except Exception as exc:
                self._respond(400, {"error": str(exc)})
                return
            self._respond(200, svg, "image/svg+xml", {"Content-Security-Policy": "sandbox"})
            return

        if path == "/favicon.ico":
            self._respond(204, b"", "image/x-icon")
            return

        origin = self._portal_origin()
        if path == "/api/packages":
            self._respond(200, {
                "version": PACKAGE_VERSION,
                "host_name": self.portal_info["name"],
                "portal_url": origin,
                "main_port": self.portal_info["main_port"],
                "packages": self.packager.list_packages(origin),
            })
            return

        if path.startswith("/download/"):
            filename = os.path.basename(unquote(path[len("/download/"):]))
            data, content_type, safe_name = self.packager.get_artifact(filename, origin)
            if data is None:
                self._respond(404, {"error": "package not found"})
                return
            self._respond(200, data, content_type, {
                "Content-Disposition": f'attachment; filename="{safe_name}"',
                "Accept-Ranges": "none",
            })
            return

        self._respond(404, {"error": "not found"})


def start_portal_server(lan_ip, host_name, main_port, fixed_portal_port, verbose=False):
    """Bind the static portal port, or fall back to a free port if taken.

    Returns (PortalServer, actual_port, used_fallback) or (None, None, False).
    """
    packager = PortalPackager()
    candidates = [p for p in range(fixed_portal_port, fixed_portal_port + 30) if p != main_port]
    candidates.append(0)  # Final fallback: OS-assigned ephemeral port

    server = None
    actual_port = None
    for port in candidates:
        try:
            server = PortalServer(("0.0.0.0", port), PortalHandler)
            actual_port = server.server_address[1]
            break
        except OSError:
            continue

    if server is None:
        return None, None, False

    used_fallback = actual_port != fixed_portal_port
    info = {
        "ip": lan_ip,
        "name": host_name,
        "main_port": main_port,
        "portal_port": actual_port,
        "fixed_port": fixed_portal_port,
        "fallback": used_fallback,
    }
    handler_cls = type(
        f"PortalHandler_{actual_port}",
        (PortalHandler,),
        {"portal_info": info, "packager": packager, "verbose": verbose},
    )
    server.RequestHandlerClass = handler_cls
    server.daemon_threads = True
    return server, actual_port, used_fallback
