"""HTTP/1.1 server and route-dispatched API handler for LanX."""

import hmac
import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import sys
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

from . import autostart, downloader
from .assets import get_ui_asset
from .config import (
    CHUNK_SIZE,
    DEFAULT_HTTP_PORT,
    DH_G,
    DH_P,
    MAX_FILE_SIZE,
    MAX_JSON_BODY,
    MAX_QR_TOKENS,
    MIN_FREE_DISK,
    QR_TTL,
    SHA256_RE,
)
from .crypto import auth_hash, derive_pair_key, sign_http_request, valid_dh_pub
from .net import fetch_bytes, fetch_json, request
from .qr import qr_svg
from .transfer import broadcast_chat, build_zip_archive, bulk_download_to_dir, download_file
from .utils import (
    chunk_plan,
    chunk_slice,
    file_sha256,
    is_loopback,
    is_path_within,
    normalize_tags,
    resolve_download_target,
    safe_filename,
    valid_host_header,
    valid_id,
    valid_peer_addr,
)


class LanXServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, req, client_address):
        _, exc, _ = sys.exc_info()
        if isinstance(exc, (ConnectionResetError, BrokenPipeError, ConnectionAbortedError,
                            TimeoutError, socket.timeout)):
            return
        super().handle_error(req, client_address)


class LanXHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "LanX/3.0"
    timeout = 30
    state = None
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

    # -- request security & framing helpers --------------------------------- #

    def _session(self):
        cookie = self.headers.get("Cookie", "")
        match = re.search(r"(?:^|;)\s*lanx_sess=([a-zA-Z0-9]+\.[a-f0-9]+)", cookie)
        if match:
            uid, role = self.state.verify_session(match.group(1))
            if uid:
                return uid, role
        # No-auth mode: any reachable client gets the local host session.
        # (Use passcode + trusted network/VPN/TLS for protection when exposed.)
        return self.state.device_id, "host"

    def _session_cookie(self, uid):
        return "lanx_sess=%s; Path=/; HttpOnly; SameSite=Strict; Max-Age=31536000" % (
            self.state.sign_session(uid)
        )

    def _valid_host_header(self):
        extra = [self.state.public_host] if self.state.public_host else []
        return valid_host_header(
            self.headers.get("Host"), self.state.port, self.state.ip, self.connection, extra_hosts=extra
        )

    def _same_origin(self):
        sec_fetch = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if sec_fetch == "cross-site":
            return False
        origin = self.headers.get("Origin")
        host = self.headers.get("Host")
        if origin:
            return bool(host) and urlparse(origin).netloc.lower() == host.lower()
        referer = self.headers.get("Referer")
        if referer:
            return bool(host) and urlparse(referer).netloc.lower() == host.lower()
        return True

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

    def _send_download_headers(self, size, filename, content_type="application/octet-stream", disposition="attachment"):
        safe = filename.replace('"', "").replace("\n", "").replace("\r", "")
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(size))
        self.send_header("Content-Disposition", '%s; filename="%s"' % (disposition, safe))
        self.send_header("Accept-Ranges", "none")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _read_body(self, max_bytes=None, require_length=False):
        raw_len = self.headers.get("Content-Length")
        if require_length and raw_len is None:
            raise ValueError("missing Content-Length")
        try:
            remaining = int(raw_len) if raw_len is not None else 0
        except ValueError:
            raise ValueError("invalid Content-Length")
        if remaining < 0:
            raise ValueError("invalid Content-Length")
        if max_bytes is not None and remaining > max_bytes:
            raise ValueError("request body too large")
        while remaining:
            chunk = self.rfile.read(min(256 * 1024, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk

    def _read_raw_json(self):
        return b"".join(self._read_body(max_bytes=MAX_JSON_BODY))

    @staticmethod
    def _parse_json_dict(raw):
        if not raw:
            return {}
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        return data

    def _json_body(self):
        try:
            return self._parse_json_dict(self._read_raw_json())
        except (ValueError, UnicodeDecodeError):
            return {}

    def _verify_peer_sig(self, raw_body=b"", use_pair_key=True):
        sender = (self.headers.get("X-LanX-From") or "").strip()
        ts = (self.headers.get("X-LanX-Ts") or "").strip()
        nonce = (self.headers.get("X-LanX-Nonce") or "").strip()
        sig = (self.headers.get("X-LanX-Sig") or "").strip()
        if not valid_id(sender) or sender == self.state.device_id:
            return None
        with self.state.lock:
            if use_pair_key:
                if sender not in self.state.connections:
                    return None
                key_bytes = self.state.pair_key_bytes(sender)
            else:
                key_bytes = self.state.auth_bytes()
        if not key_bytes:
            return None
        expected = sign_http_request(
            key_bytes, self.command, self.path, sender, ts, nonce, raw_body
        )
        if not hmac.compare_digest(sig, expected):
            return None
        scope = "http:" + urlparse(self.path).path
        if not self.state.check_nonce(scope, sender, nonce, ts):
            return None
        return sender

    # -- GET / HEAD dispatch & handlers ------------------------------------- #

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self._valid_host_header():
            self._respond(403, {"error": "invalid host header"})
            return
        parsed = urlparse(self.path)
        handler = _GET_ROUTES.get(parsed.path)
        if not handler:
            self._respond(404, {"error": "not found"})
            return
        handler(self, parsed)

    def _get_ui(self, parsed):
        if (self.headers.get("Sec-Fetch-Site") or "").strip().lower() == "cross-site":
            self._respond(403, {"error": "cross-site request blocked"})
            return
        try:
            body, content_type = get_ui_asset(parsed.path)
        except OSError as exc:
            self._respond(500, {"error": str(exc)})
            return
        headers = {}
        if parsed.path in ("/", "/index.html"):
            uid, _ = self._session()
            headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self'; "
                "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                "form-action 'self'; frame-ancestors 'none'; "
                "base-uri 'none'; object-src 'none'"
            )
            if uid and "lanx_sess=" not in self.headers.get("Cookie", ""):
                headers["Set-Cookie"] = self._session_cookie(uid)
        self._respond(200, body, content_type, headers)

    def _get_state(self, parsed):
        uid, role = self._session()
        self._respond(200, self.state.snapshot(uid, role))

    def _get_autostart_status(self, parsed):
        _, role = self._session()
        if role != "host":
            self._respond(403, {"error": "host access required"})
            return
        self._respond(200, autostart.get_status())

    def _get_qr_svg(self, parsed):
        text = parse_qs(parsed.query).get("text", [""])[0]
        try:
            svg = qr_svg(text)
        except Exception as exc:
            self._respond(400, {"error": str(exc)})
            return
        self._respond(200, svg, "image/svg+xml", {"Content-Security-Policy": "sandbox"})

    def _get_favicon(self, parsed):
        self._respond(204, b"", "image/x-icon")

    def _get_peer_info(self, parsed):
        # Minimal public-safe identity endpoint used for manual WAN/LAN peer bootstrap.
        self._respond(200, {
            "ok": True,
            "name": self.state.name,
            "device_id": self.state.device_id,
            "port": self.state.port,
            "version": "3.0",
        })

    def _get_fs_list(self, parsed):
        _, role = self._session()
        raw_path = parse_qs(parsed.query).get("path", [""])[0].strip()
        candidate = os.path.abspath(os.path.expanduser(raw_path)) if raw_path else self.state.downloads_dir
        while candidate and not os.path.isdir(candidate):
            parent = os.path.dirname(candidate)
            if parent == candidate:
                candidate = os.path.expanduser("~")
                break
            candidate = parent
        dirs = []
        try:
            with os.scandir(candidate) as entries:
                for entry in entries:
                    if entry.name.startswith("."):
                        continue
                    try:
                        if entry.is_dir():
                            dirs.append({"name": entry.name, "path": entry.path})
                    except OSError:
                        continue
        except OSError as exc:
            self._respond(400, {"error": str(exc)})
            return
        dirs.sort(key=lambda d: d["name"].lower())
        parent = os.path.dirname(candidate)
        home = os.path.expanduser("~")
        shortcuts = [{"label": "Default", "path": self.state.data_dir}]
        for label, spath in (("Home", home), ("Downloads", os.path.join(home, "Downloads")),
                             ("Desktop", os.path.join(home, "Desktop")),
                             ("Documents", os.path.join(home, "Documents"))):
            if os.path.isdir(spath) and not any(s["path"] == spath for s in shortcuts):
                shortcuts.append({"label": label, "path": spath})
        self._respond(200, {
            "path": candidate,
            "parent": parent if parent != candidate else None,
            "dirs": dirs,
            "shortcuts": shortcuts,
        })

    def _get_file_stream(self, parsed):
        uid, _ = self._session()
        fid = parse_qs(parsed.query).get("id", [""])[0]
        state = self.state
        with state.lock:
            rec = dict(state.catalog.get(fid, {}))
            allowed = bool(rec) and state.visible(rec, uid)
        if not allowed:
            self._respond(403, {"error": "not available"})
            return
        host_id = rec["host"]
        filename = safe_filename(rec.get("name", "file"))
        size = rec.get("size", 0)
        if host_id == state.device_id:
            with state.lock:
                local = dict(state.files.get(fid, {}))
            src_path = local.get("path", "")
            if not src_path or not os.path.isfile(src_path):
                self._respond(404, {"error": "file missing"})
                return
            self._send_download_headers(os.path.getsize(src_path), filename)
            if self.command == "HEAD":
                return
            try:
                with open(src_path, "rb") as handle:
                    for block in iter(lambda: handle.read(CHUNK_SIZE), b""):
                        self.wfile.write(block)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                self.close_connection = True
            return

        with state.lock:
            peer = dict(state.known.get(host_id, {}))
            pair_key = state.pair_key_bytes(host_id)
        if not peer or not pair_key:
            self._respond(404, {"error": "file owner is offline"})
            return
        try:
            status, plan = fetch_json(peer["ip"], peer["port"], "/api/file-manifest", {
                "file_id": fid, "from": state.device_id, "user_id": uid,
            }, auth_key=pair_key, sender_id=state.device_id)
        except Exception as exc:
            self._respond(502, {"error": str(exc)})
            return
        if status != 200:
            self._respond(403, {"error": "owner denied access"})
            return
        total = int(plan["total"])
        self._send_download_headers(plan.get("size", size), filename)
        if self.command == "HEAD":
            return
        try:
            for index in range(total):
                chunk_status, body = fetch_bytes(
                    peer["ip"], peer["port"], "/api/file-chunk",
                    {"file_id": fid, "index": index, "from": state.device_id, "user_id": uid},
                    timeout=20, auth_key=pair_key, sender_id=state.device_id,
                )
                if chunk_status != 200:
                    self.close_connection = True
                    break
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            self.close_connection = True

    def _get_public_file(self, parsed):
        # Public WAN/LAN share link: token-gated, no session required.
        query = parse_qs(parsed.query)
        fid = str(query.get("id", [""])[0])
        token = str(query.get("token", [""])[0])
        if not valid_id(fid) or not token:
            self._respond(403, {"error": "invalid link"})
            return
        with self.state.lock:
            rec = dict(self.state.files.get(fid, {}))
        share_token = str(rec.get("share_token", ""))
        if not rec or not share_token or not hmac.compare_digest(share_token, token):
            self._respond(403, {"error": "invalid or expired link"})
            return
        if rec.get("visibility") == "private":
            self._respond(403, {"error": "file is private"})
            return
        src_path = rec.get("path", "")
        if not src_path or not os.path.isfile(src_path):
            self._respond(404, {"error": "file missing"})
            return
        filename = safe_filename(rec.get("name", "file"))
        self._send_download_headers(os.path.getsize(src_path), filename)
        if self.command == "HEAD":
            return
        try:
            with open(src_path, "rb") as handle:
                for block in iter(lambda: handle.read(CHUNK_SIZE), b""):
                    self.wfile.write(block)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            self.close_connection = True

    def _get_peer_file(self, parsed):
        caller = self._verify_peer_sig(b"", use_pair_key=True)
        if not caller:
            self._respond(403, {"error": "unauthorized"})
            return
        query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        if query.get("from", "") != caller:
            self._respond(403, {"error": "caller mismatch"})
            return
        fid = query.get("file_id", "")
        viewer = query.get("user_id", "") or caller
        state = self.state
        with state.lock:
            connected = caller in state.connections
            valid_viewer = viewer in state.viewer_ids(caller)
            record = dict(state.files.get(fid, {}))
            allowed = connected and valid_viewer and bool(record) and state.visible(record, viewer)
        if not allowed:
            self._respond(403, {"error": "not available"})
            return
        size, sha = record["size"], record["sha"]
        total, length = chunk_plan(size)
        if parsed.path == "/api/file-manifest":
            self._respond(200, {"id": fid, "name": record["name"], "size": size,
                                "sha": sha, "total": total, "length": length})
            return
        try:
            index = int(query.get("index", "-1"))
        except ValueError:
            index = -1
        offset, expected = chunk_slice(size, length, index)
        if not (0 <= index < total):
            self._respond(400, {"error": "invalid chunk"})
            return
        try:
            with open(record["path"], "rb") as handle:
                handle.seek(offset)
                body = handle.read(expected)
        except OSError as exc:
            self._respond(500, {"error": str(exc)})
            return
        self._respond(200, body, "application/octet-stream")
    def _get_files_archive(self, parsed):
        uid, _ = self._session()
        query = parse_qs(parsed.query)
        ids = [x for x in str(query.get("ids", [""])[0]).split(",") if valid_id(x)]
        if not ids:
            self._respond(400, {"error": "no files selected"})
            return
        ids = list(dict.fromkeys(ids))[:500]
        archive_name = safe_filename(str(query.get("name", ["LanX-files.zip"])[0]) or "LanX-files.zip")
        if not archive_name.lower().endswith(".zip"):
            archive_name += ".zip"
        temp_path = os.path.join(tempfile.gettempdir(), "lanx-zip-" + uuid.uuid4().hex[:12] + ".zip")
        try:
            added = build_zip_archive(self.state, ids, uid, temp_path)
            if added == 0:
                self._respond(404, {"error": "no downloadable files found"})
                return
            size = os.path.getsize(temp_path)
            self._send_download_headers(size, archive_name, "application/zip", "attachment")
            if self.command == "HEAD":
                return
            with open(temp_path, "rb") as handle:
                for block in iter(lambda: handle.read(CHUNK_SIZE), b""):
                    try:
                        self.wfile.write(block)
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                        self.close_connection = True
                        break
        finally:
            try:
                os.remove(temp_path)
            except OSError:
                pass



    # -- POST dispatch & handlers ------------------------------------------- #

    def do_POST(self):
        if not self._valid_host_header():
            self._respond(403, {"error": "invalid host header"})
            return
        parsed = urlparse(self.path)
        route = _POST_ROUTES.get(parsed.path)
        if not route:
            self._respond(404, {"error": "not found"})
            return
        auth_mode, handler = route

        if auth_mode not in ("peer_auth", "peer_pair") and not self._same_origin():
            self._respond(403, {"error": "cross-origin request blocked"})
            return

        if auth_mode in ("peer_auth", "peer_pair"):
            try:
                raw_body = self._read_raw_json()
            except ValueError as exc:
                self._respond(413, {"error": str(exc)})
                return
            sender = self._verify_peer_sig(raw_body, use_pair_key=(auth_mode == "peer_pair"))
            if not sender:
                self._respond(403, {"error": "unauthorized"})
                return
            try:
                body = self._parse_json_dict(raw_body)
            except (ValueError, UnicodeDecodeError):
                self._respond(400, {"error": "invalid JSON"})
                return
            handler(self, parsed, body, sender)
            return

        uid, role = None, None
        if auth_mode in ("user", "host"):
            uid, role = self._session()
            if not uid:
                self._respond(401, {"error": "unauthorized"})
                return
            if auth_mode == "host" and role != "host":
                self._respond(403, {"error": "host access required"})
                return

        if parsed.path == "/api/upload":
            handler(self, parsed, uid, role)
            return

        handler(self, parsed, self._json_body(), uid, role)

    def _post_qr_connect(self, parsed, body, uid, role):
        client_ip = self.client_address[0]
        state = self.state
        if state.is_rate_limited(client_ip):
            self._respond(429, {"error": "too many failed attempts, try again later"})
            return
        device_id = str(body.get("device", ""))
        token = str(body.get("token", ""))
        now = time.time()
        matched = None
        client_id = None
        with state.lock:
            if device_id == state.device_id and token:
                for key, exp in list(state.qr_tokens.items()):
                    if hmac.compare_digest(key, token) and exp > now:
                        matched = key
                        break
            if matched:
                del state.qr_tokens[matched]
                client_id = secrets.token_hex(6)
                client_name = str(body.get("name", "Phone"))[:60]
                state.clients[client_id] = {"name": client_name, "ts": now}
                state.known[client_id] = {
                    "name": client_name, "ip": state.ip, "port": state.port,
                    "kind": "phone", "ts": now, "host": state.device_id,
                }
        if not matched:
            state.record_auth_failure(client_ip)
            self._respond(400, {"error": "invalid or expired QR code"})
            return
        state.save()
        self._respond(200, {"ok": True}, extra_headers={
            "Set-Cookie": self._session_cookie(client_id),
        })

    def _post_upload(self, parsed, uid, role):
        state = self.state
        name = safe_filename(parse_qs(parsed.query).get("name", ["file"])[0])
        try:
            content_len = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self._respond(411, {"error": "Content-Length required"})
            return
        if content_len < 0 or content_len > MAX_FILE_SIZE:
            self._respond(413, {"error": "file size out of allowed range"})
            return
        free = shutil.disk_usage(state.library_dir).free
        if content_len + MIN_FREE_DISK > free:
            self._respond(507, {"error": "not enough disk space"})
            return
        fid = uuid.uuid4().hex[:14]
        target = os.path.join(state.library_dir, fid)
        written = 0
        try:
            with open(target, "wb") as handle:
                for chunk in self._read_body(max_bytes=MAX_FILE_SIZE, require_length=True):
                    handle.write(chunk)
                    written += len(chunk)
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError, OSError, ValueError):
            self.close_connection = True
            try:
                os.remove(target)
            except OSError:
                pass
            return
        if written != content_len:
            try:
                os.remove(target)
            except OSError:
                pass
            self._respond(400, {"error": "incomplete upload"})
            return
        record = {
            "name": name, "size": written, "sha": file_sha256(target),
            "path": target, "owner": uid,
            "owner_name": state.name if uid == state.device_id
            else state.clients.get(uid, {}).get("name", "Phone"),
            "visibility": "private", "selected": [], "created": time.time(),
            "share_token": secrets.token_hex(16),
            "pinned": False,
            "tags": [],
        }
        with state.lock:
            state.files[fid] = record
            state.catalog[fid] = state.public_record(fid, record)
        state.save()
        self._respond(200, {"id": fid, "name": name, "size": written})

    def _post_file_visibility(self, parsed, body, uid, role):
        fid = str(body.get("id", ""))
        visibility = str(body.get("visibility", "private"))
        raw_selected = body.get("selected", [])
        if not isinstance(raw_selected, list):
            self._respond(400, {"error": "invalid selected list"})
            return
        selected = [str(x) for x in raw_selected[:200] if valid_id(str(x))]
        if visibility not in ("private", "public", "selected"):
            self._respond(400, {"error": "invalid visibility"})
            return
        with self.state.lock:
            record = self.state.files.get(fid)
            if not record or record.get("owner") != uid:
                self._respond(403, {"error": "not your file"})
                return
            record["visibility"] = visibility
            record["selected"] = selected if visibility == "selected" else []
            if not record.get("share_token"):
                record["share_token"] = secrets.token_hex(16)
            self.state.catalog[fid] = self.state.public_record(fid, record)
        self.state.save()
        self._respond(200, {"ok": True})

    def _post_file_delete(self, parsed, body, uid, role):
        fid = str(body.get("id", ""))
        with self.state.lock:
            record = self.state.files.get(fid)
            if not record or record.get("owner") != uid:
                self._respond(403, {"error": "not your file"})
                return
            path_to_remove = record.get("path")
            del self.state.files[fid]
            self.state.catalog.pop(fid, None)
            self.state.deleted[fid] = time.time()
            for hidden_ids in self.state.hidden.values():
                hidden_ids.discard(fid)
            for per_user in self.state.local_meta.values():
                per_user.pop(fid, None)
        if path_to_remove and os.path.exists(path_to_remove):
            try:
                os.remove(path_to_remove)
            except OSError:
                pass
        self.state.save()
        self._respond(200, {"ok": True})

    def _post_file_hide(self, parsed, body, uid, role):
        fid = str(body.get("id", ""))
        with self.state.lock:
            if valid_id(fid) and fid in self.state.catalog:
                self.state.hidden.setdefault(uid, set()).add(fid)
                if uid in self.state.local_meta:
                    self.state.local_meta[uid].pop(fid, None)
        self.state.save()
        self._respond(200, {"ok": True})

    def _post_file_meta(self, parsed, body, uid, role):
        fid = str(body.get("id", ""))
        if not valid_id(fid):
            self._respond(400, {"error": "invalid file id"})
            return
        has_pinned = "pinned" in body
        has_tags = "tags" in body
        if not has_pinned and not has_tags:
            self._respond(400, {"error": "nothing to update"})
            return
        pinned_val = bool(body.get("pinned")) if has_pinned else None
        tags_val = normalize_tags(body.get("tags")) if has_tags else None
        with self.state.lock:
            own_rec = self.state.files.get(fid)
            if own_rec and own_rec.get("owner") == uid:
                if has_pinned:
                    own_rec["pinned"] = pinned_val
                if has_tags:
                    own_rec["tags"] = tags_val
                self.state.catalog[fid] = self.state.public_record(fid, own_rec)
                res_pinned = bool(own_rec.get("pinned"))
                res_tags = list(own_rec.get("tags", []))
            else:
                cat_rec = self.state.catalog.get(fid)
                if not cat_rec or not self.state.visible(cat_rec, uid):
                    self._respond(403, {"error": "not available"})
                    return
                override = self.state.local_meta.setdefault(uid, {}).setdefault(fid, {})
                if has_pinned:
                    override["pinned"] = pinned_val
                if has_tags:
                    override["tags"] = tags_val
                res_pinned = bool(override.get("pinned", cat_rec.get("pinned")))
                res_tags = list(override.get("tags", cat_rec.get("tags", [])))
        self.state.save()
        self._respond(200, {"ok": True, "id": fid, "pinned": res_pinned, "tags": res_tags})

    def _post_file_share_link(self, parsed, body, uid, role):
        fid = str(body.get("id", ""))
        with self.state.lock:
            rec = self.state.files.get(fid)
            if not rec or rec.get("owner") != uid:
                self._respond(403, {"error": "not your file"})
                return
            if rec.get("visibility") == "private":
                self._respond(400, {"error": "make file public or selected before generating a WAN link"})
                return
            token = rec.get("share_token")
            if not token:
                token = secrets.token_hex(16)
                rec["share_token"] = token
            base_host = self.state.public_host or self.state.ip
            url = "http://%s:%d/public/file?id=%s&token=%s&name=%s" % (
                base_host, self.state.port, quote(fid, safe=""), quote(token, safe=""), quote(safe_filename(rec.get("name", "file")), safe="")
            )
        self.state.save()
        self._respond(200, {"ok": True, "url": url, "name": rec.get("name", "file")})

    def _post_fs_mkdir(self, parsed, body, uid, role):
        parent = os.path.abspath(os.path.expanduser(str(body.get("parent", "") or self.state.downloads_dir)))
        if not os.path.isdir(parent) or os.path.islink(parent):
            self._respond(400, {"error": "invalid parent directory"})
            return
        folder_name = safe_filename(body.get("name", ""))
        if not folder_name or folder_name in (".", "..", "unnamed"):
            self._respond(400, {"error": "invalid folder name"})
            return
        new_dir = os.path.join(parent, folder_name)
        try:
            os.makedirs(new_dir, exist_ok=True)
        except OSError as exc:
            self._respond(400, {"error": str(exc)})
            return
        self._respond(200, {"ok": True, "path": new_dir})

    def _post_download(self, parsed, body, uid, role):
        fid = str(body.get("id", ""))
        with self.state.lock:
            rec = dict(self.state.catalog.get(fid, {}))
            allowed = bool(rec) and self.state.visible(rec, uid)
            default_dir = self.state.downloads_dir
        if not allowed:
            self._respond(403, {"error": "not available"})
            return
        dest_dir, dest_name = resolve_download_target(
            default_dir,
            rec.get("name", "file"),
            target_path=str(body.get("path", "") or ""),
            target_dir=str(body.get("dir", "") or ""),
        )
        if body.get("name"):
            dest_name = safe_filename(str(body["name"]))
        try:
            os.makedirs(dest_dir, exist_ok=True)
        except OSError as exc:
            self._respond(400, {"error": str(exc)})
            return
        if str(body.get("dir", "") or "").strip() and body.get("remember_dir", True):
            with self.state.lock:
                self.state.downloads_dir = dest_dir
            self.state.save()
        threading.Thread(
            target=download_file, args=(self.state, fid, uid, dest_dir, dest_name), daemon=True
        ).start()
        self._respond(200, {"ok": True, "dir": dest_dir, "name": dest_name})

    def _post_download_bulk(self, parsed, body, uid, role):
        raw_ids = body.get("ids", [])
        if not isinstance(raw_ids, list):
            self._respond(400, {"error": "ids must be a list"})
            return
        ids = [str(x) for x in raw_ids if valid_id(str(x))]
        if not ids:
            self._respond(400, {"error": "no files selected"})
            return
        with self.state.lock:
            default_dir = self.state.downloads_dir
        dest_dir, _ = resolve_download_target(
            default_dir,
            "bulk",
            target_dir=str(body.get("dir", "") or ""),
        )
        as_zip = bool(body.get("as_zip"))
        zip_name = str(body.get("zip_name", "") or "")
        names_map = body.get("names") if isinstance(body.get("names"), dict) else {}
        try:
            result = bulk_download_to_dir(
                self.state, ids, uid, dest_dir,
                as_zip=as_zip, zip_name=zip_name, names_map=names_map,
            )
        except OSError as exc:
            self._respond(400, {"ok": False, "error": str(exc)})
            return
        if str(body.get("dir", "") or "").strip() and body.get("remember_dir", True):
            with self.state.lock:
                self.state.downloads_dir = dest_dir
            self.state.save()
        if not result.get("ok"):
            err = (result.get("failed") or [{}])[0].get("error") or "could not save files"
            self._respond(400, {**result, "error": err})
            return
        self._respond(200, result)

    def _post_library_add(self, parsed, body, uid, role):
        raw_path = str(body.get("path", "") or "")
        name = safe_filename(body.get("name", ""))
        state = self.state
        source = ""
        with state.lock:
            for entry in reversed(state.downloads):
                if (raw_path and entry.get("path") == raw_path) or (
                        not raw_path and entry.get("name") == name):
                    epath = entry.get("path", "")
                    if epath and not os.path.islink(epath) and os.path.isfile(epath):
                        source = epath
                        name = os.path.basename(source)
                        break
            if not source:
                candidate = os.path.join(state.downloads_dir, name)
                if is_path_within(state.downloads_dir, candidate) and os.path.isfile(candidate):
                    source = candidate
        if not source or os.path.islink(source) or not os.path.isfile(source):
            self._respond(400, {"error": "download not found"})
            return
        fid = uuid.uuid4().hex[:14]
        target = os.path.join(state.library_dir, fid)
        shutil.copyfile(source, target)
        record = {
            "name": name, "size": os.path.getsize(target),
            "sha": file_sha256(target), "path": target, "owner": uid,
            "owner_name": state.name if uid == state.device_id
            else state.clients.get(uid, {}).get("name", "Phone"),
            "visibility": "private", "selected": [], "created": time.time(),
            "share_token": secrets.token_hex(16),
            "pinned": False,
            "tags": [],
        }
        with state.lock:
            state.files[fid] = record
            state.catalog[fid] = state.public_record(fid, record)
        state.save()
        self._respond(200, {"ok": True})

    def _post_download_delete(self, parsed, body, uid, role):
        raw_path = str(body.get("path", "") or "")
        name = safe_filename(body.get("name", ""))
        state = self.state
        target = ""
        with state.lock:
            for entry in reversed(state.downloads):
                if (raw_path and entry.get("path") == raw_path) or (
                        not raw_path and entry.get("name") == name):
                    target = entry.get("path") or os.path.join(state.downloads_dir, name)
                    break
            if not target and not raw_path:
                candidate = os.path.join(state.downloads_dir, name)
                if is_path_within(state.downloads_dir, candidate):
                    target = candidate
            elif not target and raw_path and is_path_within(state.downloads_dir, raw_path):
                target = raw_path
        if not target or os.path.islink(target) or not os.path.isfile(target):
            self._respond(400, {"error": "not found"})
            return
        try:
            os.remove(target)
        except OSError as exc:
            self._respond(500, {"error": str(exc)})
            return
        with state.lock:
            if raw_path:
                state.downloads = [d for d in state.downloads if d.get("path") != raw_path]
            else:
                state.downloads = [d for d in state.downloads if d.get("name") != name]
        state.save()
        self._respond(200, {"ok": True})

    # -- connection handshake handlers -------------------------------------- #

    def _post_connect(self, parsed, body, uid, role):
        target_id = str(body.get("id", ""))
        state = self.state
        with state.lock:
            if target_id in state.connections or target_id in state.pending_out:
                self._respond(200, {"ok": True})
                return
            peer = dict(state.known.get(target_id) or state.nearby.get(target_id) or {})
            priv = secrets.randbits(256)
            pub = pow(DH_G, priv, DH_P)
            state.pending_dh[target_id] = {"priv": priv, "pub": pub, "ts": time.time()}
            auth_bytes = state.auth_bytes()
            my_id, my_name, my_port = state.device_id, state.name, state.port
        if not peer or not peer.get("ip") or not peer.get("port"):
            with state.lock:
                state.pending_dh.pop(target_id, None)
            self._respond(400, {"error": "device not found"})
            return
        try:
            status, _ = request(peer["ip"], peer["port"], "/connection/request", {
                "from": my_id, "name": my_name, "port": my_port,
                "dh_pub": format(pub, "x"),
            }, timeout=8, auth_key=auth_bytes, sender_id=my_id)
            if status >= 400:
                raise RuntimeError("peer rejected request (HTTP %d)" % status)
        except Exception as exc:
            with state.lock:
                state.pending_dh.pop(target_id, None)
            self._respond(400, {"error": str(exc)})
            return
        with state.lock:
            state.pending_out.add(target_id)
        self._respond(200, {"ok": True})

    def _post_conn_request(self, parsed, body, sender):
        if str(body.get("from", "")) != sender:
            self._respond(403, {"error": "sender mismatch"})
            return
        peer_ip = self.client_address[0]
        try:
            peer_port = int(body.get("port", 0))
            dh_pub = int(str(body.get("dh_pub", "")), 16)
        except (ValueError, TypeError):
            peer_port = 0
            dh_pub = 0
        if not valid_peer_addr(peer_ip, peer_port) or not valid_dh_pub(dh_pub):
            self._respond(400, {"error": "invalid request"})
            return
        with self.state.lock:
            self.state.known[sender] = {
                "name": str(body.get("name", "Device"))[:60],
                "ip": peer_ip, "port": peer_port,
                "kind": "device", "ts": time.time(),
            }
            self.state.connections.discard(sender)
            self.state.peer_keys.pop(sender, None)
            pending_entry = dict(self.state.known[sender])
            pending_entry["dh_pub"] = dh_pub
            self.state.pending_in[sender] = pending_entry
        self.state.save()
        self._respond(200, {"ok": True})

    def _post_conn_accept(self, parsed, body, uid, role):
        peer_id = str(body.get("id", ""))
        state = self.state
        with state.lock:
            pending = state.pending_in.pop(peer_id, None)
            if not pending or not valid_dh_pub(pending.get("dh_pub", 0)):
                self._respond(400, {"error": "no pending request"})
                return
            priv = secrets.randbits(256)
            pub = pow(DH_G, priv, DH_P)
            shared = pow(pending["dh_pub"], priv, DH_P)
            pair_key = derive_pair_key(shared, state.device_id, peer_id, state.auth)
            auth_bytes = state.auth_bytes()
            my_id, my_name, my_port = state.device_id, state.name, state.port
        try:
            status, _ = request(pending["ip"], pending["port"], "/connection/accepted", {
                "from": my_id, "name": my_name, "port": my_port,
                "dh_pub": format(pub, "x"),
                "req_pub": format(pending["dh_pub"], "x"),
            }, timeout=8, auth_key=auth_bytes, sender_id=my_id)
            if status >= 400:
                raise RuntimeError("peer did not accept handshake (HTTP %d)" % status)
        except Exception as exc:
            with state.lock:
                state.pending_in[peer_id] = pending
            self._respond(502, {"error": str(exc)})
            return
        with state.lock:
            state.connections.add(peer_id)
            state.peer_keys[peer_id] = pair_key.hex()
            state.pending_out.discard(peer_id)
            state.pending_dh.pop(peer_id, None)
        state.save()
        self._respond(200, {"ok": True})

    def _post_conn_accepted(self, parsed, body, peer_id):
        if str(body.get("from", "")) != peer_id:
            self._respond(403, {"error": "sender mismatch"})
            return
        peer_ip = self.client_address[0]
        try:
            peer_port = int(body.get("port", 0))
            dh_pub = int(str(body.get("dh_pub", "")), 16)
            req_pub = int(str(body.get("req_pub", "")), 16)
        except (ValueError, TypeError):
            peer_port, dh_pub, req_pub = 0, 0, 0
        if not valid_peer_addr(peer_ip, peer_port) or not valid_dh_pub(dh_pub):
            self._respond(400, {"error": "invalid peer"})
            return
        state = self.state
        with state.lock:
            dh_entry = state.pending_dh.get(peer_id)
            if peer_id not in state.pending_out or not dh_entry or dh_entry["pub"] != req_pub:
                self._respond(403, {"error": "no matching outgoing request"})
                return
            shared = pow(dh_pub, dh_entry["priv"], DH_P)
            pair_key = derive_pair_key(shared, state.device_id, peer_id, state.auth)
            state.connections.add(peer_id)
            state.peer_keys[peer_id] = pair_key.hex()
            state.pending_out.discard(peer_id)
            state.pending_dh.pop(peer_id, None)
            state.known[peer_id] = {
                "name": str(body.get("name", "Device"))[:60],
                "ip": peer_ip, "port": peer_port,
                "kind": "device", "ts": time.time(),
            }
        state.save()
        self._respond(200, {"ok": True})

    def _post_conn_reject(self, parsed, body, uid, role):
        peer_id = str(body.get("id", ""))
        with self.state.lock:
            pending = self.state.pending_in.pop(peer_id, None)
            auth_bytes = self.state.auth_bytes()
            my_id = self.state.device_id
        if pending:
            try:
                request(pending["ip"], pending["port"], "/connection/rejected",
                        {"from": my_id}, timeout=5, auth_key=auth_bytes, sender_id=my_id)
            except Exception:
                pass
        self.state.save()
        self._respond(200, {"ok": True})

    def _post_conn_rejected(self, parsed, body, peer_id):
        if str(body.get("from", "")) != peer_id:
            self._respond(403, {"error": "sender mismatch"})
            return
        with self.state.lock:
            if peer_id not in self.state.pending_out:
                self._respond(403, {"error": "no matching outgoing request"})
                return
            self.state.pending_out.discard(peer_id)
            self.state.pending_dh.pop(peer_id, None)
        self._respond(200, {"ok": True})

    def _post_conn_remove(self, parsed, body, uid, role):
        peer_id = str(body.get("id", ""))
        state = self.state
        with state.lock:
            if peer_id in state.clients:
                state.clients.pop(peer_id, None)
                state.known.pop(peer_id, None)
                peer = {}
                pair_key = None
            else:
                state.connections.discard(peer_id)
                pair_key_hex = state.peer_keys.pop(peer_id, None)
                pair_key = bytes.fromhex(pair_key_hex) if pair_key_hex else None
                peer = dict(state.known.get(peer_id, {}))
            my_id = state.device_id
        if peer.get("ip") and peer.get("port") and pair_key:
            try:
                request(peer["ip"], peer["port"], "/connection/removed",
                        {"from": my_id}, timeout=5, auth_key=pair_key, sender_id=my_id)
            except Exception:
                pass
        state.save()
        self._respond(200, {"ok": True})

    def _post_conn_removed(self, parsed, body, sender):
        if str(body.get("from", "")) != sender:
            self._respond(403, {"error": "sender mismatch"})
            return
        with self.state.lock:
            if sender not in self.state.connections:
                self._respond(403, {"error": "not connected"})
                return
            self.state.connections.discard(sender)
            self.state.peer_keys.pop(sender, None)
        self.state.save()
        self._respond(200, {"ok": True})

    # -- mesh gossip, chat, settings, QR ------------------------------------ #

    def _post_gossip(self, parsed, body, sender):
        if str(body.get("from", "")) != sender:
            self._respond(403, {"error": "sender mismatch"})
            return
        peer_ip = self.client_address[0]
        try:
            peer_port = int(body.get("port", 0))
        except (ValueError, TypeError):
            peer_port = 0
        if not valid_peer_addr(peer_ip, peer_port):
            self._respond(400, {"error": "invalid gossip"})
            return
        now = time.time()
        state = self.state
        with state.lock:
            if sender not in state.connections:
                self._respond(403, {"error": "not connected"})
                return
            state.known[sender] = {
                "name": str(body.get("name", "Device"))[:60],
                "ip": peer_ip, "port": peer_port, "kind": "device", "ts": now,
            }
            neighbors = body.get("neighbors", [])
            if isinstance(neighbors, list):
                state.adj[sender] = {
                    "neighbors": [str(x) for x in neighbors[:200] if valid_id(str(x))],
                    "ts": now,
                }
            self._merge_gossip_members(body.get("members"), sender, now)
            self._merge_gossip_files(body.get("files"), sender, now)
            self._merge_gossip_deleted(body.get("deleted"), sender, now)
        self._respond(200, {"ok": True})

    def _merge_gossip_members(self, members_obj, sender, now):
        if not isinstance(members_obj, dict):
            return
        state = self.state
        for m_uid, user in list(members_obj.items())[:200]:
            if (not valid_id(str(m_uid)) or m_uid == state.device_id
                    or m_uid in state.clients or m_uid in state.connections):
                continue
            if not isinstance(user, dict) or not valid_peer_addr(user.get("ip", ""), user.get("port", 0)):
                continue
            kind = "phone" if user.get("kind") == "phone" else "device"
            host_ref = str(user.get("host", "")) if kind == "phone" else ""
            if kind == "phone":
                if not valid_id(host_ref) or host_ref == state.device_id:
                    continue
                if host_ref in state.connections and sender != host_ref:
                    continue
            existing = state.known.get(m_uid, {})
            if kind == "phone" and existing.get("host") and existing.get("host") != host_ref:
                continue
            try:
                u_ts = min(float(user.get("ts", now)), now + 5.0)
            except (TypeError, ValueError):
                continue
            if u_ts >= existing.get("ts", 0):
                rec_member = {
                    "name": str(user.get("name", "Device"))[:60],
                    "ip": str(user["ip"]), "port": int(user["port"]),
                    "kind": kind, "ts": u_ts,
                }
                if host_ref:
                    rec_member["host"] = host_ref
                state.known[m_uid] = rec_member

    def _merge_gossip_files(self, files_obj, sender, now):
        if not isinstance(files_obj, dict):
            return
        state = self.state
        for fid, record in list(files_obj.items())[:2000]:
            if not valid_id(str(fid)) or not isinstance(record, dict):
                continue
            if fid in state.deleted or fid in state.files:
                continue
            host_val = str(record.get("host") or sender)
            if not valid_id(host_val) or host_val == state.device_id:
                continue
            if host_val in state.connections and sender != host_val:
                continue
            size_val = record.get("size", 0)
            sha_val = str(record.get("sha", ""))
            vis_val = str(record.get("visibility", ""))
            owner_val = str(record.get("owner", ""))
            if (not isinstance(size_val, int) or isinstance(size_val, bool)
                    or size_val < 0 or size_val > MAX_FILE_SIZE):
                continue
            if not SHA256_RE.fullmatch(sha_val) or vis_val not in ("private", "public", "selected"):
                continue
            if not valid_id(owner_val):
                continue
            raw_sel = record.get("selected", [])
            sel_list = ([str(x) for x in raw_sel[:200] if valid_id(str(x))]
                        if isinstance(raw_sel, list) and vis_val == "selected" else [])
            try:
                created_val = min(float(record.get("created", now)), now + 5.0)
            except (TypeError, ValueError):
                created_val = now
            state.catalog[fid] = {
                "id": fid,
                "name": safe_filename(record.get("name", "file")),
                "size": size_val,
                "sha": sha_val,
                "owner": owner_val,
                "owner_name": str(record.get("owner_name", "Device"))[:60],
                "visibility": vis_val,
                "selected": sel_list,
                "created": created_val,
                "host": host_val,
                "seen": now,
                "pinned": bool(record.get("pinned")),
                "tags": normalize_tags(record.get("tags", [])),
            }

    def _merge_gossip_deleted(self, deleted_obj, sender, now):
        if not isinstance(deleted_obj, dict):
            return
        state = self.state
        for fid, ts in list(deleted_obj.items())[:2000]:
            if not valid_id(str(fid)) or fid in state.files:
                continue
            cat_host = state.catalog.get(fid, {}).get("host")
            if cat_host == state.device_id:
                continue
            if cat_host in state.connections and sender != cat_host:
                continue
            if isinstance(ts, (int, float)) and not isinstance(ts, bool):
                ts_clamped = min(float(ts), now + 5.0)
                if ts_clamped > state.deleted.get(fid, 0):
                    state.deleted[fid] = ts_clamped
                    state.catalog.pop(fid, None)
                    for hidden_ids in state.hidden.values():
                        hidden_ids.discard(fid)
                    for per_user in state.local_meta.values():
                        per_user.pop(fid, None)

    def _post_peer_chat(self, parsed, body, sender_id):
        if str(body.get("from_id", "")) != sender_id:
            self._respond(403, {"error": "sender mismatch"})
            return
        text = str(body.get("text", "")).strip()[:500]
        sender = str(body.get("from", "Device"))[:60]
        if text:
            with self.state.lock:
                self.state.chat.append({
                    "from": sender,
                    "from_id": sender_id,
                    "text": text,
                    "time": time.time(),
                    "mine": False,
                })
                self.state.chat = self.state.chat[-100:]
        self._respond(200, {"ok": True})

    def _post_api_chat(self, parsed, body, uid, role):
        text = str(body.get("text", "")).strip()[:500]
        if text:
            with self.state.lock:
                label = "me" if role == "host" else self.state.clients.get(uid, {}).get("name", "Phone")
            broadcast_chat(self.state, text, sender_label=label)
        self._respond(200, {"ok": True})

    def _post_peer_add(self, parsed, body, uid, role):
        raw = str(body.get("address", "") or body.get("host", "")).strip()
        if not raw:
            self._respond(400, {"error": "address is required"})
            return
        # Accept host, host:port, http(s)://host:port/...
        if "://" in raw:
            parsed_addr = urlparse(raw)
            host = (parsed_addr.hostname or "").strip()
            port = parsed_addr.port or int(body.get("port") or DEFAULT_HTTP_PORT)
        else:
            host = raw
            port = int(body.get("port") or DEFAULT_HTTP_PORT)
            if host.startswith("[") and "]" in host:
                h, rest = host[1:].split("]", 1)
                host = h
                if rest.startswith(":"):
                    port = int(rest[1:])
            elif ":" in host and host.count(":") == 1:
                h, p = host.rsplit(":", 1)
                if p.isdigit():
                    host, port = h, int(p)
        host = host.strip().lower()
        if not host:
            self._respond(400, {"error": "invalid address"})
            return
        if not (1 <= int(port) <= 65535):
            self._respond(400, {"error": "invalid port"})
            return
        port = int(port)
        # Resolve to a concrete IP for transport; keep hostname in name fallback only.
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except Exception as exc:
            self._respond(400, {"error": "could not resolve host: %s" % exc})
            return
        ip = None
        for family, _, _, _, sockaddr in infos:
            if family == socket.AF_INET:
                ip = sockaddr[0]
                break
        if not ip:
            # fallback to first
            ip = infos[0][4][0]
        if not valid_peer_addr(ip, port):
            self._respond(400, {"error": "address is not a valid reachable peer"})
            return
        try:
            status, info = fetch_json(ip, port, "/api/peer-info", {}, timeout=5)
        except Exception as exc:
            self._respond(502, {"error": "could not reach peer: %s" % exc})
            return
        if status != 200 or not isinstance(info, dict):
            self._respond(502, {"error": "peer did not return valid info"})
            return
        peer_id = str(info.get("device_id", ""))
        if not valid_id(peer_id) or peer_id == self.state.device_id:
            self._respond(400, {"error": "invalid peer identity"})
            return
        peer_name = str(info.get("name", host))[:60]
        peer_port = int(info.get("port", port) or port)
        if not valid_peer_addr(ip, peer_port):
            peer_port = port
        now = time.time()
        with self.state.lock:
            self.state.known[peer_id] = {
                "name": peer_name, "ip": ip, "port": peer_port,
                "kind": "device", "ts": now, "manual": True, "address": host,
            }
            # Also expose as "nearby" so existing Connect button flow works in UI.
            self.state.nearby[peer_id] = {
                "id": peer_id, "name": peer_name, "ip": ip, "port": peer_port,
                "last_seen": now, "manual": True,
            }
        self.state.save()
        self._respond(200, {"ok": True, "peer": {"id": peer_id, "name": peer_name, "ip": ip, "port": peer_port}})

    def _post_settings(self, parsed, body, uid, role):
        state = self.state
        if "downloads_dir" in body:
            raw_dir = str(body["downloads_dir"] or "").strip()
            if not raw_dir:
                self._respond(400, {"error": "download folder cannot be empty"})
                return
            new_dir = os.path.abspath(os.path.expanduser(raw_dir))
            try:
                os.makedirs(new_dir, exist_ok=True)
            except OSError as exc:
                self._respond(400, {"error": str(exc)})
                return
        else:
            new_dir = None
        with state.lock:
            if new_dir is not None:
                state.downloads_dir = new_dir
            if "name" in body:
                state.name = str(body["name"]).strip()[:60] or state.name
            if "network_mode" in body:
                mode = str(body.get("network_mode", "")).strip().lower()
                if mode not in ("lan", "wan"):
                    self._respond(400, {"error": "invalid network mode"})
                    return
                state.network_mode = mode
            if "public_host" in body:
                state.public_host = str(body.get("public_host", "")).strip().lower()[:255]
            if "wan_profile" in body:
                profile = str(body.get("wan_profile", "")).strip().lower()
                if profile not in ("private_p2p", "public_url"):
                    self._respond(400, {"error": "invalid WAN profile"})
                    return
                state.wan_profile = profile
            if "passcode" in body:
                passcode = str(body["passcode"])[:128]
                new_auth = auth_hash(passcode)
                if not hmac.compare_digest(new_auth, state.auth):
                    state.set_auth(new_auth)
                    state.connections.clear()
                    state.peer_keys.clear()
                    state.pending_in.clear()
                    state.pending_out.clear()
                    state.pending_dh.clear()
                    state.nearby.clear()
                    state.known.clear()
                    state.adj.clear()
                    state.catalog = {fid: state.public_record(fid, rec) for fid, rec in state.files.items()}
        state.save()
        self._respond(200, {
            "ok": True,
            "downloads_dir": state.downloads_dir,
            "network_mode": state.network_mode,
            "public_host": state.public_host,
            "wan_profile": state.wan_profile,
        })

    def _post_autostart(self, parsed, body, uid, role):
        enabled = bool(body.get("enabled"))
        try:
            result = autostart.set_enabled(enabled, self.state)
        except Exception as exc:
            self._respond(400, {"ok": False, "error": str(exc)})
            return
        self._respond(200, result)

    def _post_qr(self, parsed, body, uid, role):
        token = secrets.token_hex(12)
        now = time.time()
        state = self.state
        with state.lock:
            state.qr_tokens = {k: exp for k, exp in state.qr_tokens.items() if exp > now}
            if len(state.qr_tokens) >= MAX_QR_TOKENS:
                oldest = min(state.qr_tokens, key=state.qr_tokens.get)
                del state.qr_tokens[oldest]
            state.qr_tokens[token] = now + QR_TTL
            base_host = state.public_host or state.ip
            url = "http://%s:%d/?connect=%s&token=%s&name=%s" % (
                base_host, state.port, state.device_id, token, quote(state.name, safe=""))
        try:
            svg = qr_svg(url)
        except Exception as exc:
            self._respond(400, {"error": str(exc)})
            return
        self._respond(200, {"url": url, "svg": svg})

    # -- optional link downloader (yt-dlp + ffmpeg) --------------------------- #

    def _get_downloader_status(self, parsed):
        self._respond(200, {"ok": True, **downloader.status(self.state)})

    def _get_downloader_thumbnail(self, parsed):
        url = parse_qs(parsed.query).get("url", [""])[0]
        try:
            data, content_type = downloader.thumbnail_bytes(url)
        except Exception as exc:
            self._respond(400, {"error": str(exc)})
            return
        headers = {}
        if parse_qs(parsed.query).get("download", [""])[0] == "1":
            headers["Content-Disposition"] = 'attachment; filename="thumbnail"'
        self._respond(200, data, content_type, headers)

    def _get_downloader_file(self, parsed):
        _, role = self._session()
        if role != "host":
            self._respond(403, {"error": "host access required"})
            return
        query = parse_qs(parsed.query)
        jid = query.get("id", [""])[0]
        inline = query.get("inline", [""])[0] == "1"
        path, filename = downloader.downloaded_file(self.state, jid)
        if not path:
            self._respond(404, {"error": "downloaded file not found"})
            return
        ext = os.path.splitext(filename)[1].lower()
        ctype = {".mp4": "video/mp4", ".mkv": "video/x-matroska", ".mp3": "audio/mpeg"}.get(
            ext, mimetypes.guess_type(filename)[0] or "application/octet-stream"
        )
        disposition = "inline" if inline else "attachment"
        self._send_download_headers(os.path.getsize(path), filename, ctype, disposition)
        if self.command == "HEAD":
            return
        try:
            with open(path, "rb") as handle:
                for block in iter(lambda: handle.read(CHUNK_SIZE), b""):
                    self.wfile.write(block)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            self.close_connection = True

    def _post_downloader_probe(self, parsed, body, uid, role):
        try:
            info = downloader.probe(body.get("url", ""))
        except Exception as exc:
            self._respond(400, {"error": str(exc)})
            return
        self._respond(200, {"ok": True, "info": info})

    def _post_downloader_start(self, parsed, body, uid, role):
        try:
            meta = body.get("meta") if isinstance(body.get("meta"), dict) else {}
            job = downloader.start(
                self.state, body.get("url", ""),
                body.get("format", "mp4"), str(body.get("name", "") or ""),
                str(body.get("extractor", "") or ""), body.get("quality", "best"),
                meta=meta)
        except Exception as exc:
            self._respond(400, {"error": str(exc)})
            return
        self._respond(200, {"ok": True, "job": job})

    def _post_downloader_cancel(self, parsed, body, uid, role):
        ok = downloader.cancel(body.get("id", ""))
        self._respond(200 if ok else 400,
                      {"ok": ok, "error": "" if ok else "Job not found or already finished"})

    def _post_downloader_clear(self, parsed, body, uid, role):
        downloader.clear()
        self._respond(200, {"ok": True})

    def _post_downloader_clear_history(self, parsed, body, uid, role):
        downloader.clear_history(self.state)
        self._respond(200, {"ok": True})

    def _post_downloader_record_history(self, parsed, body, uid, role):
        try:
            dur = body.get("duration")
            entry = downloader.record_asset(
                self.state,
                raw_url=str(body.get("url", "") or ""),
                kind=str(body.get("kind", "") or ""),
                title=str(body.get("title", "") or ""),
                description=str(body.get("description", "") or ""),
                thumbnail=str(body.get("thumbnail", "") or ""),
                source=str(body.get("source", "") or ""),
                channel=str(body.get("channel", "") or ""),
                duration=dur if isinstance(dur, (int, float)) else None,
                webpage_url=str(body.get("webpage_url", "") or ""),
            )
        except Exception as exc:
            self._respond(400, {"error": str(exc)})
            return
        self._respond(200, {"ok": True, "entry": entry})


_GET_ROUTES = {
    "/": LanXHandler._get_ui,
    "/index.html": LanXHandler._get_ui,
    "/style.css": LanXHandler._get_ui,
    "/app.js": LanXHandler._get_ui,
    "/api/state": LanXHandler._get_state,
    "/api/peer-info": LanXHandler._get_peer_info,
    "/api/qr.svg": LanXHandler._get_qr_svg,
    "/favicon.ico": LanXHandler._get_favicon,
    "/api/fs/list": LanXHandler._get_fs_list,
    "/api/file/stream": LanXHandler._get_file_stream,
    "/api/files/archive": LanXHandler._get_files_archive,
    "/public/file": LanXHandler._get_public_file,
    "/api/file-manifest": LanXHandler._get_peer_file,
    "/api/file-chunk": LanXHandler._get_peer_file,
    "/api/downloader/status": LanXHandler._get_downloader_status,
    "/api/downloader/thumbnail": LanXHandler._get_downloader_thumbnail,
    "/api/downloader/file": LanXHandler._get_downloader_file,
    "/api/autostart/status": LanXHandler._get_autostart_status,
}

_POST_ROUTES = {
    "/api/qr-connect": ("public", LanXHandler._post_qr_connect),
    "/api/upload": ("user", LanXHandler._post_upload),
    "/api/file/visibility": ("user", LanXHandler._post_file_visibility),
    "/api/file/meta": ("user", LanXHandler._post_file_meta),
    "/api/file/delete": ("user", LanXHandler._post_file_delete),
    "/api/file/hide": ("user", LanXHandler._post_file_hide),
    "/api/file/share-link": ("user", LanXHandler._post_file_share_link),
    "/api/chat": ("user", LanXHandler._post_api_chat),
    "/api/fs/mkdir": ("host", LanXHandler._post_fs_mkdir),
    "/api/download": ("host", LanXHandler._post_download),
    "/api/download/bulk": ("host", LanXHandler._post_download_bulk),
    "/api/library/add": ("host", LanXHandler._post_library_add),
    "/api/download/delete": ("host", LanXHandler._post_download_delete),
    "/api/peer/add": ("host", LanXHandler._post_peer_add),
    "/connect": ("host", LanXHandler._post_connect),
    "/connection/accept": ("host", LanXHandler._post_conn_accept),
    "/connection/reject": ("host", LanXHandler._post_conn_reject),
    "/connection/remove": ("host", LanXHandler._post_conn_remove),
    "/api/settings": ("host", LanXHandler._post_settings),
    "/api/autostart": ("host", LanXHandler._post_autostart),
    "/api/qr": ("host", LanXHandler._post_qr),
    "/connection/request": ("peer_auth", LanXHandler._post_conn_request),
    "/connection/accepted": ("peer_auth", LanXHandler._post_conn_accepted),
    "/connection/rejected": ("peer_auth", LanXHandler._post_conn_rejected),
    "/connection/removed": ("peer_pair", LanXHandler._post_conn_removed),
    "/gossip": ("peer_pair", LanXHandler._post_gossip),
    "/chat": ("peer_pair", LanXHandler._post_peer_chat),
    "/api/downloader/probe": ("host", LanXHandler._post_downloader_probe),
    "/api/downloader/start": ("host", LanXHandler._post_downloader_start),
    "/api/downloader/cancel": ("host", LanXHandler._post_downloader_cancel),
    "/api/downloader/clear": ("host", LanXHandler._post_downloader_clear),
    "/api/downloader/history/clear": ("host", LanXHandler._post_downloader_clear_history),
    "/api/downloader/history/record": ("host", LanXHandler._post_downloader_record_history),
}
