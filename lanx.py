#!/usr/bin/env python3
"""LanX v3 - a connected network with a shared file library.

Devices discover each other, exchange connect requests, and form a mesh. Files
are uploaded once into a private library, made public or shared with selected
users, and downloaded on demand by other members. No third-party packages.
"""

import argparse
import hashlib
import http.client
import json
import math
import os
import re
import shutil
import socket
import sys
import tempfile
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlparse

from lanx_qr import qr_svg
from lanx_ui import WEB_UI

APP_NAME = "LanX"
VERSION = "3.0"
DEFAULT_HTTP_PORT = 8321
DEFAULT_DISCOVERY_PORT = 45231
DISCOVERY_MULTICAST = "239.255.42.99"
BROADCAST_INTERVAL = 2.0
PEER_TIMEOUT = 7.0
GOSSIP_INTERVAL = 3.0
INFO_TTL = 90.0
CHUNK_SIZE = 256 * 1024
SMALL_FILE_LIMIT = 1024 * 1024
MAX_PARALLEL_CHUNKS = 6
QR_TTL = 600.0
SALT = b"LanX-v3-network-secret"


# --------------------------------------------------------------------------- #
# Helpers                                                                     #
# --------------------------------------------------------------------------- #

def get_lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        pass
    finally:
        s.close()
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip != "127.0.0.1":
            return ip
    except Exception:
        pass
    return "127.0.0.1"


def subnet_broadcast(ip):
    parts = ip.split(".")
    return ".".join(parts[:3] + ["255"]) if len(parts) == 4 else "255.255.255.255"


def safe_filename(name):
    name = os.path.basename(str(name).replace("\\", "/"))
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    return (name.strip(" .") or "unnamed")[:180]


def unique_path(directory, name):
    base, ext = os.path.splitext(name)
    candidate = os.path.join(directory, name)
    counter = 1
    while os.path.exists(candidate):
        candidate = os.path.join(directory, "%s_%d%s" % (base, counter, ext))
        counter += 1
    return candidate


def resolve_download_target(default_dir, default_name, target_path="", target_dir=""):
    """Resolve user-chosen destination (dir, filename) from a path or directory."""
    raw_path = (target_path or "").strip()
    raw_dir = (target_dir or "").strip()
    if raw_path:
        expanded = os.path.expanduser(raw_path)
        if not os.path.isabs(expanded):
            expanded = os.path.join(default_dir, expanded)
        full = os.path.abspath(expanded)
        if raw_path.endswith(("/", "\\")) or os.path.isdir(full):
            return full, safe_filename(default_name)
        return os.path.dirname(full), safe_filename(os.path.basename(full))
    if raw_dir:
        expanded = os.path.expanduser(raw_dir)
        if not os.path.isabs(expanded):
            expanded = os.path.join(default_dir, expanded)
        return os.path.abspath(expanded), safe_filename(default_name)
    return os.path.abspath(default_dir), safe_filename(default_name)


def auth_hash(passcode):
    return hashlib.sha256(SALT + (passcode or "").encode("utf-8")).hexdigest()


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def chunk_plan(size):
    if size <= 0:
        return 1, 1
    if size <= SMALL_FILE_LIMIT:
        return 1, size
    total = min(MAX_PARALLEL_CHUNKS, max(2, math.ceil(size / float(CHUNK_SIZE))))
    return total, math.ceil(size / float(total))


def chunk_slice(size, length, index):
    offset = index * length
    return offset, min(length, size - offset)


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except Exception:
        return default


def save_json(path, data):
    temp = path + ".tmp"
    try:
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        os.replace(temp, path)
    except Exception:
        try:
            os.remove(temp)
        except OSError:
            pass


def request(host, port, path, payload=None, method="POST", timeout=10):
    """Small JSON HTTP client. Returns (status, parsed_body)."""
    conn = http.client.HTTPConnection(host, int(port), timeout=timeout)
    try:
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"}
        if body is not None:
            headers["Content-Length"] = str(len(body))
        conn.request(method, path, body=body, headers=headers)
        response = conn.getresponse()
        raw = response.read()
        try:
            data = json.loads(raw.decode("utf-8")) if raw else {}
        except ValueError:
            data = {}
        return response.status, data
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# Persistent state                                                            #
# --------------------------------------------------------------------------- #

class AppState:
    def __init__(self, data_dir, name=None, passcode=None, downloads_dir=None):
        self.device_id = uuid.uuid4().hex[:10]
        self.data_dir = os.path.abspath(data_dir)
        self.downloads_dir = os.path.abspath(downloads_dir or self.data_dir)
        self.library_dir = os.path.join(self.data_dir, "library")
        os.makedirs(self.library_dir, exist_ok=True)
        os.makedirs(self.downloads_dir, exist_ok=True)
        self.state_path = os.path.join(self.data_dir, ".lanx_state.json")

        self.name = socket.gethostname()
        self.passcode = ""
        self.auth = auth_hash(self.passcode)
        self.ip = get_lan_ip()
        self.port = None
        self.discovery_port = None

        self.nearby = {}         # device id -> info
        self.connections = set()
        self.pending_in = {}     # device id -> info
        self.pending_out = set()
        self.known = {}          # user id -> {name, ip, port, kind, ts, host}
        self.adj = {}            # device id -> {neighbors: [], ts}
        self.files = {}          # hosted file id -> record (with local path)
        self.catalog = {}        # all known file id -> record
        self.deleted = {}        # file id -> deletion time, gossiped to the mesh
        self.hidden = {}         # user id -> set of file ids
        self.clients = {}        # QR-paired browser users
        self.downloads = []
        self.download_jobs = {}
        self.qr_tokens = {}
        self.chat = []

        self.lock = threading.RLock()
        self._load()
        if name is not None:
            self.name = name
        if passcode is not None:
            self.passcode = passcode
            self.auth = auth_hash(passcode)
        if downloads_dir is not None:
            self.downloads_dir = os.path.abspath(downloads_dir)
            os.makedirs(self.downloads_dir, exist_ok=True)

    # -- persistence -------------------------------------------------------- #

    def _load(self):
        saved = load_json(self.state_path, {})
        self.name = saved.get("name", self.name)
        self.passcode = saved.get("passcode", self.passcode)
        self.auth = auth_hash(self.passcode)
        self.device_id = saved.get("device_id", self.device_id)
        if saved.get("downloads_dir"):
            self.downloads_dir = os.path.abspath(saved["downloads_dir"])
            os.makedirs(self.downloads_dir, exist_ok=True)
        self.connections = set(saved.get("connections", []))
        self.known = {k: v for k, v in saved.get("known", {}).items() if v}
        self.adj = {k: v for k, v in saved.get("adj", {}).items() if v}
        self.files = {k: v for k, v in saved.get("files", {}).items() if v}
        self.catalog = {k: v for k, v in saved.get("catalog", {}).items() if v}
        self.deleted = saved.get("deleted", {})
        self.hidden = {k: set(v) for k, v in saved.get("hidden", {}).items()}
        self.clients = saved.get("clients", {})
        self.downloads = saved.get("downloads", [])
        self.chat = saved.get("chat", [])[-100:]

    def save(self):
        with self.lock:
            data = {
                "name": self.name, "passcode": self.passcode,
                "device_id": self.device_id,
                "downloads_dir": self.downloads_dir,
                "connections": sorted(self.connections),
                "known": self.known, "adj": self.adj,
                "files": self.files, "catalog": self.catalog,
                "deleted": self.deleted,
                "hidden": {k: sorted(v) for k, v in self.hidden.items()},
                "clients": self.clients, "downloads": self.downloads,
                "chat": self.chat[-100:],
            }
        save_json(self.state_path, data)

    # -- visibility --------------------------------------------------------- #

    def viewer_ids(self, device_or_user_id):
        ids = {device_or_user_id}
        for uid, user in self.known.items():
            if user.get("kind") == "phone" and user.get("host") == device_or_user_id:
                ids.add(uid)
        return ids

    def visible(self, record, viewer_id):
        if not record:
            return False
        if record.get("owner") == viewer_id:
            return True
        visibility = record.get("visibility", "private")
        if visibility == "public":
            return True
        if visibility == "selected":
            selected = set(record.get("selected", []))
            return bool(selected & self.viewer_ids(viewer_id))
        return False

    def public_record(self, fid, record, host=None):
        copy = {k: v for k, v in record.items() if k not in ("path", "local")}
        copy["id"] = fid
        copy["host"] = host or self.device_id
        return copy

    # -- UI snapshot -------------------------------------------------------- #

    def snapshot(self, uid):
        now = time.time()
        with self.lock:
            nearby = []
            for peer in self.nearby.values():
                entry = dict(peer)
                entry["online"] = now - peer["last_seen"] <= PEER_TIMEOUT
                pid = peer["id"]
                entry["status"] = ("connected" if pid in self.connections else
                                   "incoming" if pid in self.pending_in else
                                   "outgoing" if pid in self.pending_out else "none")
                nearby.append(entry)
            nearby.sort(key=lambda p: (not p["online"], p["name"].lower()))

            network = [{
                "id": self.device_id, "name": self.name, "kind": "device", "you": True,
            }]
            for user_id, user in self.known.items():
                if now - user.get("ts", 0) > INFO_TTL:
                    continue
                if user_id == self.device_id:
                    continue
                kind = user.get("kind", "device")
                if kind == "device" and user_id not in self.connections:
                    continue
                network.append({
                    "id": user_id, "name": user.get("name", user_id),
                    "kind": kind,
                    "connected": True,
                })
            for client_id, client in self.clients.items():
                if not any(u["id"] == client_id for u in network):
                    network.append({"id": client_id, "name": client.get("name", "Phone"),
                                    "kind": "phone", "connected": True})

            my_files = []
            for fid, rec in self.files.items():
                if rec.get("owner") != uid:
                    continue
                entry = self.public_record(fid, rec)
                entry["selected"] = rec.get("selected", [])
                my_files.append(entry)
            my_files.sort(key=lambda f: f.get("created", 0), reverse=True)

            hidden_ids = self.hidden.get(uid, set())
            network_files = []
            for fid, rec in self.catalog.items():
                if fid in hidden_ids or not self.visible(rec, uid):
                    continue
                if rec.get("host") == self.device_id and rec.get("owner") == uid:
                    continue
                entry = self.public_record(fid, rec)
                entry["download"] = dict(self.download_jobs.get(fid, {}))
                network_files.append(entry)
            network_files.sort(key=lambda f: f.get("created", 0), reverse=True)

            return {
                "me": {"device_id": self.device_id, "user_id": uid,
                       "name": self.name, "ip": self.ip, "port": self.port},
                "settings": {"name": self.name, "passcode": self.passcode,
                             "downloads_dir": self.downloads_dir,
                             "default_dir": self.data_dir},
                "nearby": nearby, "network": network,
                "my_files": my_files, "network_files": network_files,
                "downloads": list(reversed(self.downloads[-40:])),
                "chat": self.chat[-100:],
            }


# --------------------------------------------------------------------------- #
# Background threads                                                          #
# --------------------------------------------------------------------------- #

def discovery_sender(state):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    try:
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(state.ip))
    except Exception:
        pass
    targets = [("255.255.255.255", state.discovery_port),
               (DISCOVERY_MULTICAST, state.discovery_port)]
    subnet = subnet_broadcast(state.ip)
    if subnet != "255.255.255.255":
        targets.append((subnet, state.discovery_port))
    while True:
        with state.lock:
            payload = json.dumps({"id": state.device_id, "name": state.name,
                                  "ip": state.ip, "port": state.port,
                                  "auth": state.auth}).encode("utf-8")
        for target in targets:
            try:
                sock.sendto(payload, target)
            except Exception:
                pass
        time.sleep(BROADCAST_INTERVAL)


def discovery_receiver(state, sock):
    while True:
        try:
            data, _ = sock.recvfrom(65535)
        except OSError:
            return
        try:
            msg = json.loads(data.decode("utf-8"))
            if (msg.get("id") == state.device_id or not msg.get("id")
                    or not msg.get("ip") or not msg.get("port")
                    or msg.get("auth") != state.auth):
                continue
        except (ValueError, AttributeError):
            continue
        with state.lock:
            state.nearby[str(msg["id"])] = {
                "id": str(msg["id"]), "name": str(msg.get("name", "Unknown"))[:60],
                "ip": str(msg["ip"]), "port": int(msg["port"]), "last_seen": time.time(),
            }
            state.known[str(msg["id"])] = {
                "name": str(msg.get("name", "Unknown"))[:60], "ip": str(msg["ip"]),
                "port": int(msg["port"]), "kind": "device", "ts": time.time(),
            }


def gossip_loop(state):
    while True:
        time.sleep(GOSSIP_INTERVAL)
        now = time.time()
        with state.lock:
            state.adj[state.device_id] = {"neighbors": sorted(state.connections), "ts": now}
            targets = []
            for peer_id in state.connections:
                user = state.known.get(peer_id) or state.nearby.get(peer_id)
                if user and user.get("ip") and user.get("port"):
                    targets.append((peer_id, user["ip"], user["port"]))
            members = {uid: dict(u) for uid, u in state.known.items()
                       if now - u.get("ts", 0) <= INFO_TTL}
        for peer_id, ip, port in targets:
            payload = {
                "from": state.device_id, "auth": state.auth,
                "name": state.name, "ip": state.ip, "port": state.port,
                "neighbors": sorted(state.connections), "members": members,
                "deleted": dict(state.deleted),
                "files": {},
            }
            # Relay every visible catalog entry so files travel across the mesh.
            with state.lock:
                for fid, rec in state.catalog.items():
                    if fid in state.deleted or not state.visible(rec, peer_id):
                        continue
                    payload["files"][fid] = state.public_record(
                        fid, rec, rec.get("host", state.device_id))
            try:
                request(ip, port, "/gossip", payload, timeout=8)
            except Exception:
                pass


def janitor(state):
    while True:
        time.sleep(5.0)
        now = time.time()
        changed = False
        with state.lock:
            for key in [k for k, v in state.nearby.items() if now - v["last_seen"] > PEER_TIMEOUT]:
                del state.nearby[key]
                changed = True
            for key in [k for k, v in state.adj.items() if now - v.get("ts", 0) > INFO_TTL]:
                del state.adj[key]
                changed = True
            for key in [k for k, v in state.known.items() if now - v.get("ts", 0) > INFO_TTL]:
                del state.known[key]
                changed = True
            for key in [k for k, v in state.qr_tokens.items() if now > v]:
                del state.qr_tokens[key]
                changed = True
            for key in [k for k, v in state.deleted.items() if now - v > INFO_TTL]:
                del state.deleted[key]
                changed = True
            for fid, job in list(state.download_jobs.items()):
                if job.get("finished") and now - job["finished"] > 120:
                    del state.download_jobs[fid]
                    changed = True
        if changed:
            state.save()


# --------------------------------------------------------------------------- #
# File helpers                                                                #
# --------------------------------------------------------------------------- #

def fetch_json(host, port, path, params, timeout=10):
    query = "&".join("%s=%s" % (quote(str(k)), quote(str(v))) for k, v in params.items())
    conn = http.client.HTTPConnection(host, int(port), timeout=timeout)
    try:
        conn.request("GET", path + "?" + query)
        response = conn.getresponse()
        raw = response.read()
        data = json.loads(raw.decode("utf-8")) if raw else {}
        return response.status, data
    finally:
        conn.close()


def download_file(state, fid, uid, dest_dir=None, dest_name=None):
    with state.lock:
        rec = dict(state.catalog.get(fid, {}))
        if not rec or not state.visible(rec, uid):
            return
        target_dir = dest_dir or state.downloads_dir
        job = {"status": "downloading", "done": 0, "size": rec.get("size", 0),
               "error": None, "finished": None}
        state.download_jobs[fid] = job

    temp_path = None
    try:
        host_id = rec["host"]
        size = rec["size"]
        sha = rec["sha"]
        total, length = chunk_plan(size)

        if host_id == state.device_id:
            local = dict(state.files[fid])
            plan = {"id": fid, "name": local["name"], "size": size,
                    "sha": sha, "total": total, "length": length}
            source_path = local["path"]
        else:
            peer = state.known.get(host_id)
            if not peer:
                raise RuntimeError("file owner is offline")
            status, plan = fetch_json(peer["ip"], peer["port"], "/api/file-manifest", {
                "file_id": fid, "user_id": uid, "auth": state.auth,
            })
            if status != 200:
                raise RuntimeError("owner denied access")

        temp_path = os.path.join(state.library_dir, "dl-" + uuid.uuid4().hex[:12])
        with open(temp_path, "wb") as handle:
            handle.truncate(size)

        errors = []
        error_lock = threading.Lock()

        def worker(index):
            offset, expected = chunk_slice(size, length, index)
            try:
                if host_id == state.device_id:
                    with open(source_path, "rb") as handle:
                        handle.seek(offset)
                        body = handle.read(expected)
                else:
                    query = "&".join("%s=%s" % (quote(k), quote(str(v))) for k, v in {
                        "file_id": fid, "index": index, "user_id": uid, "auth": state.auth,
                    }.items())
                    conn = http.client.HTTPConnection(peer["ip"], int(peer["port"]), timeout=20)
                    try:
                        conn.request("GET", "/api/file-chunk?" + query)
                        response = conn.getresponse()
                        body = response.read()
                        if response.status != 200:
                            raise RuntimeError("owner returned HTTP %d" % response.status)
                    finally:
                        conn.close()
                if len(body) != expected:
                    raise RuntimeError("short chunk")
                with state.lock:
                    with open(temp_path, "r+b") as handle:
                        handle.seek(offset)
                        handle.write(body)
                    job["done"] += len(body)
            except Exception as exc:
                with error_lock:
                    errors.append(str(exc))

        threads = [threading.Thread(target=worker, args=(i,), daemon=True)
                   for i in range(total)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        if errors:
            raise RuntimeError(errors[0])
        if file_sha256(temp_path) != sha:
            raise RuntimeError("checksum mismatch")

        os.makedirs(target_dir, exist_ok=True)
        final_name = safe_filename(dest_name or plan["name"])
        final_path = unique_path(target_dir, final_name)
        shutil.move(temp_path, final_path)
        temp_path = None
        with state.lock:
            state.downloads.append({
                "name": os.path.basename(final_path),
                "path": final_path,
                "size": size,
                "from": rec.get("owner_name", "network"),
                "time": time.time(),
            })
            # A downloaded copy goes into the library as private, ready to re-share.
            new_id = uuid.uuid4().hex[:14]
            copy_path = os.path.join(state.library_dir, new_id)
            shutil.copyfile(final_path, copy_path)
            new_record = {
                "name": os.path.basename(final_path), "size": size, "sha": sha,
                "path": copy_path, "owner": uid,
                "owner_name": rec.get("owner_name", state.name),
                "visibility": "private", "selected": [],
                "created": time.time(), "origin": fid,
            }
            state.files[new_id] = new_record
            state.catalog[new_id] = state.public_record(new_id, new_record)
            job["status"] = "done"
            job["finished"] = time.time()
    except Exception as exc:
        with state.lock:
            job["status"] = "failed"
            job["error"] = str(exc)
            job["finished"] = time.time()
    finally:
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass
    state.save()


def broadcast_chat(state, text):
    with state.lock:
        state.chat.append({"from": "me", "text": text, "time": time.time(), "mine": True})
        targets = []
        for peer_id in state.connections:
            user = state.known.get(peer_id) or state.nearby.get(peer_id)
            if user:
                targets.append((user["ip"], user["port"]))
    for ip, port in targets:
        try:
            request(ip, port, "/chat", {"text": text, "from": state.name,
                                        "auth": state.auth}, timeout=5)
        except Exception:
            pass


# --------------------------------------------------------------------------- #
# HTTP handler                                                                #
# --------------------------------------------------------------------------- #

class LanXServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        _, exc, _ = sys.exc_info()
        if isinstance(exc, (ConnectionResetError, BrokenPipeError, ConnectionAbortedError,
                            TimeoutError, socket.timeout)):
            return
        super().handle_error(request, client_address)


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

    def _uid(self):
        cookie = self.headers.get("Cookie", "")
        match = re.search(r"(?:^|;)\s*lanx_uid=([a-zA-Z0-9]+)", cookie)
        uid = match.group(1) if match else self.state.device_id
        with self.state.lock:
            if uid == self.state.device_id or uid in self.state.clients:
                return uid
        return self.state.device_id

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
            for key, value in (extra_headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            self.close_connection = True

    def _read_body(self):
        try:
            remaining = max(0, int(self.headers.get("Content-Length", 0)))
        except ValueError:
            remaining = 0
        while remaining:
            chunk = self.rfile.read(min(256 * 1024, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk

    def _json_body(self):
        try:
            raw = b"".join(self._read_body())
            return json.loads(raw.decode("utf-8")) if raw else {}
        except (ValueError, UnicodeDecodeError):
            return {}

    def _authorized(self, payload):
        return str(payload.get("auth", "")) == self.state.auth

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        state = self.state
        if path in ("/", "/index.html"):
            uid = self._uid()
            headers = {}
            if "lanx_uid=" not in self.headers.get("Cookie", ""):
                headers["Set-Cookie"] = "lanx_uid=%s; Path=/; Max-Age=31536000" % state.device_id
            self._respond(200, WEB_UI, "text/html; charset=utf-8", headers)
        elif path == "/api/state":
            self._respond(200, state.snapshot(self._uid()))
        elif path == "/api/qr.svg":
            text = parse_qs(parsed.query).get("text", [""])[0]
            try:
                svg = qr_svg(text)
            except Exception as exc:
                self._respond(400, {"error": str(exc)})
                return
            self._respond(200, svg, "image/svg+xml")
        elif path == "/favicon.ico":
            self._respond(204, b"", "image/x-icon")
        elif path == "/api/fs/list":
            raw_path = parse_qs(parsed.query).get("path", [""])[0].strip()
            candidate = os.path.abspath(os.path.expanduser(raw_path)) if raw_path else state.downloads_dir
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
            shortcuts = [{"label": "Default", "path": state.data_dir}]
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
        elif path == "/api/file/stream":
            fid = parse_qs(parsed.query).get("id", [""])[0]
            uid = self._uid()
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
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(os.path.getsize(src_path)))
                self.send_header("Content-Disposition", 'attachment; filename="%s"' % filename)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                try:
                    with open(src_path, "rb") as handle:
                        for block in iter(lambda: handle.read(CHUNK_SIZE), b""):
                            self.wfile.write(block)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                return
            peer = state.known.get(host_id)
            if not peer:
                self._respond(404, {"error": "file owner is offline"})
                return
            try:
                status, plan = fetch_json(peer["ip"], peer["port"], "/api/file-manifest", {
                    "file_id": fid, "user_id": uid, "auth": state.auth,
                })
            except Exception as exc:
                self._respond(502, {"error": str(exc)})
                return
            if status != 200:
                self._respond(403, {"error": "owner denied access"})
                return
            total = int(plan["total"])
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(plan.get("size", size)))
            self.send_header("Content-Disposition", 'attachment; filename="%s"' % filename)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                for index in range(total):
                    query = "&".join("%s=%s" % (quote(k), quote(str(v))) for k, v in {
                        "file_id": fid, "index": index, "user_id": uid, "auth": state.auth,
                    }.items())
                    conn = http.client.HTTPConnection(peer["ip"], int(peer["port"]), timeout=20)
                    try:
                        conn.request("GET", "/api/file-chunk?" + query)
                        resp = conn.getresponse()
                        body = resp.read()
                        if resp.status != 200:
                            break
                        self.wfile.write(body)
                    finally:
                        conn.close()
            except (BrokenPipeError, ConnectionResetError):
                pass
        elif path in ("/api/file-manifest", "/api/file-chunk"):
            query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
            if not self._authorized(query):
                self._respond(403, {"error": "unauthorized"})
                return
            fid = query.get("file_id", "")
            viewer = query.get("user_id", "")
            with state.lock:
                record = state.files.get(fid)
            if not record or not state.visible(record, viewer):
                self._respond(403, {"error": "not available"})
                return
            size, sha = record["size"], record["sha"]
            total, length = chunk_plan(size)
            if path == "/api/file-manifest":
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
        else:
            self._respond(404, {"error": "not found"})

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        state = self.state
        uid = self._uid()

        if path == "/api/upload":
            query = parse_qs(parsed.query)
            name = safe_filename(query.get("name", ["file"])[0])
            fid = uuid.uuid4().hex[:14]
            target = os.path.join(state.library_dir, fid)
            written = 0
            try:
                with open(target, "wb") as handle:
                    for chunk in self._read_body():
                        handle.write(chunk)
                        written += len(chunk)
            except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError, OSError):
                self.close_connection = True
                try:
                    os.remove(target)
                except OSError:
                    pass
                return
            record = {
                "name": name, "size": written, "sha": file_sha256(target),
                "path": target, "owner": uid,
                "owner_name": state.name if uid == state.device_id
                else state.clients.get(uid, {}).get("name", "Phone"),
                "visibility": "private", "selected": [], "created": time.time(),
            }
            with state.lock:
                state.files[fid] = record
                state.catalog[fid] = state.public_record(fid, record)
            state.save()
            self._respond(200, {"id": fid, "name": name, "size": written})

        elif path == "/api/file/visibility":
            body = self._json_body()
            fid = str(body.get("id", ""))
            visibility = str(body.get("visibility", "private"))
            selected = [str(x) for x in body.get("selected", [])]
            if visibility not in ("private", "public", "selected"):
                self._respond(400, {"error": "invalid visibility"})
                return
            with state.lock:
                record = state.files.get(fid)
                if not record or record.get("owner") != uid:
                    self._respond(403, {"error": "not your file"})
                    return
                record["visibility"] = visibility
                record["selected"] = selected if visibility == "selected" else []
                state.catalog[fid] = state.public_record(fid, record)
            state.save()
            self._respond(200, {"ok": True})

        elif path == "/api/file/delete":
            body = self._json_body()
            fid = str(body.get("id", ""))
            with state.lock:
                record = state.files.get(fid)
                if not record or record.get("owner") != uid:
                    self._respond(403, {"error": "not your file"})
                    return
                path_to_remove = record.get("path")
                del state.files[fid]
                state.catalog.pop(fid, None)
                state.deleted[fid] = time.time()
                for hidden_ids in state.hidden.values():
                    hidden_ids.discard(fid)
            if path_to_remove and os.path.exists(path_to_remove):
                try:
                    os.remove(path_to_remove)
                except OSError:
                    pass
            state.save()
            self._respond(200, {"ok": True})

        elif path == "/api/file/hide":
            body = self._json_body()
            fid = str(body.get("id", ""))
            with state.lock:
                state.hidden.setdefault(uid, set()).add(fid)
            state.save()
            self._respond(200, {"ok": True})

        elif path == "/api/fs/mkdir":
            body = self._json_body()
            parent = os.path.abspath(os.path.expanduser(str(body.get("parent", "") or state.downloads_dir)))
            folder_name = safe_filename(body.get("name", ""))
            if not folder_name or folder_name == "unnamed":
                self._respond(400, {"error": "invalid folder name"})
                return
            new_dir = os.path.join(parent, folder_name)
            try:
                os.makedirs(new_dir, exist_ok=True)
            except OSError as exc:
                self._respond(400, {"error": str(exc)})
                return
            self._respond(200, {"ok": True, "path": new_dir})

        elif path == "/api/download":
            body = self._json_body()
            fid = str(body.get("id", ""))
            with state.lock:
                rec = dict(state.catalog.get(fid, {}))
                allowed = bool(rec) and state.visible(rec, uid)
                default_dir = state.downloads_dir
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
            threading.Thread(
                target=download_file, args=(state, fid, uid, dest_dir, dest_name), daemon=True
            ).start()
            self._respond(200, {"ok": True, "dir": dest_dir, "name": dest_name})

        elif path == "/api/library/add":
            body = self._json_body()
            raw_path = str(body.get("path", "") or "")
            name = safe_filename(body.get("name", ""))
            source = ""
            with state.lock:
                for entry in reversed(state.downloads):
                    if (raw_path and entry.get("path") == raw_path) or (
                            not raw_path and entry.get("name") == name):
                        if entry.get("path") and os.path.isfile(entry["path"]):
                            source = entry["path"]
                            name = os.path.basename(source)
                            break
                if not source:
                    candidate = os.path.join(state.downloads_dir, name)
                    if os.path.isfile(candidate):
                        source = candidate
            if not source or not os.path.isfile(source):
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
            }
            with state.lock:
                state.files[fid] = record
                state.catalog[fid] = state.public_record(fid, record)
            state.save()
            self._respond(200, {"ok": True})

        elif path == "/api/download/delete":
            body = self._json_body()
            raw_path = str(body.get("path", "") or "")
            name = safe_filename(body.get("name", ""))
            target = ""
            with state.lock:
                for entry in reversed(state.downloads):
                    if (raw_path and entry.get("path") == raw_path) or (
                            not raw_path and entry.get("name") == name):
                        target = entry.get("path") or os.path.join(state.downloads_dir, name)
                        break
                if not target:
                    target = raw_path or os.path.join(state.downloads_dir, name)
            if not target or not os.path.isfile(target):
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

        # -- connections --------------------------------------------------- #

        elif path == "/connect":
            body = self._json_body()
            target_id = str(body.get("id", ""))
            with state.lock:
                if target_id in state.connections or target_id in state.pending_out:
                    self._respond(200, {"ok": True})
                    return
                peer = state.known.get(target_id) or state.nearby.get(target_id)
            if not peer:
                self._respond(400, {"error": "device not found"})
                return
            try:
                request(peer["ip"], peer["port"], "/connection/request", {
                    "from": state.device_id, "name": state.name, "ip": state.ip,
                    "port": state.port, "auth": state.auth,
                }, timeout=8)
            except Exception as exc:
                self._respond(400, {"error": str(exc)})
                return
            with state.lock:
                state.pending_out.add(target_id)
            self._respond(200, {"ok": True})

        elif path == "/connection/request":
            body = self._json_body()
            if not self._authorized(body):
                self._respond(403, {"error": "unauthorized"})
                return
            sender = str(body.get("from", ""))
            if not sender or sender == state.device_id:
                self._respond(400, {"error": "invalid request"})
                return
            with state.lock:
                state.known[sender] = {
                    "name": str(body.get("name", "Device"))[:60],
                    "ip": str(body.get("ip", "")), "port": int(body.get("port", 0)),
                    "kind": "device", "ts": time.time(),
                }
                if sender in state.connections:
                    self._respond(200, {"ok": True, "already": True})
                    return
                state.pending_in[sender] = dict(state.known[sender])
            state.save()
            self._respond(200, {"ok": True})

        elif path == "/connection/accept":
            body = self._json_body()
            peer_id = str(body.get("id", ""))
            with state.lock:
                pending = state.pending_in.pop(peer_id, None)
                if not pending:
                    self._respond(400, {"error": "no pending request"})
                    return
                state.connections.add(peer_id)
                state.pending_out.discard(peer_id)
            try:
                request(pending["ip"], pending["port"], "/connection/accepted",
                        {"from": state.device_id, "name": state.name,
                         "ip": state.ip, "port": state.port, "auth": state.auth}, timeout=8)
            except Exception:
                pass
            state.save()
            self._respond(200, {"ok": True})

        elif path == "/connection/accepted":
            body = self._json_body()
            if not self._authorized(body):
                self._respond(403, {"error": "unauthorized"})
                return
            peer_id = str(body.get("from", ""))
            with state.lock:
                state.connections.add(peer_id)
                state.pending_out.discard(peer_id)
                state.known[peer_id] = {
                    "name": str(body.get("name", "Device"))[:60],
                    "ip": str(body.get("ip", "")), "port": int(body.get("port", 0)),
                    "kind": "device", "ts": time.time(),
                }
            state.save()
            self._respond(200, {"ok": True})

        elif path == "/connection/reject":
            body = self._json_body()
            peer_id = str(body.get("id", ""))
            with state.lock:
                pending = state.pending_in.pop(peer_id, None)
            if pending:
                try:
                    request(pending["ip"], pending["port"], "/connection/rejected",
                            {"from": state.device_id, "auth": state.auth}, timeout=5)
                except Exception:
                    pass
            state.save()
            self._respond(200, {"ok": True})

        elif path == "/connection/rejected":
            body = self._json_body()
            if not self._authorized(body):
                self._respond(403, {"error": "unauthorized"})
                return
            with state.lock:
                state.pending_out.discard(str(body.get("from", "")))
            self._respond(200, {"ok": True})

        elif path == "/connection/remove":
            body = self._json_body()
            peer_id = str(body.get("id", ""))
            with state.lock:
                state.connections.discard(peer_id)
                peer = dict(state.known.get(peer_id, {}))
            if peer.get("ip") and peer.get("port"):
                try:
                    request(peer["ip"], peer["port"], "/connection/removed",
                            {"from": state.device_id, "auth": state.auth}, timeout=5)
                except Exception:
                    pass
            state.save()
            self._respond(200, {"ok": True})

        elif path == "/connection/removed":
            body = self._json_body()
            if not self._authorized(body):
                self._respond(403, {"error": "unauthorized"})
                return
            with state.lock:
                state.connections.discard(str(body.get("from", "")))
            state.save()
            self._respond(200, {"ok": True})

        # -- mesh, chat, settings, QR -------------------------------------- #

        elif path == "/gossip":
            body = self._json_body()
            if not self._authorized(body):
                self._respond(403, {"error": "unauthorized"})
                return
            sender = str(body.get("from", ""))
            if not sender or sender == state.device_id:
                self._respond(400, {"error": "invalid gossip"})
                return
            now = time.time()
            with state.lock:
                state.known[sender] = {
                    "name": str(body.get("name", "Device"))[:60],
                    "ip": str(body.get("ip", "")), "port": int(body.get("port", 0)),
                    "kind": "device", "ts": now,
                }
                neighbors = body.get("neighbors", [])
                if isinstance(neighbors, list):
                    state.adj[sender] = {"neighbors": [str(x) for x in neighbors], "ts": now}
                for uid, user in (body.get("members") or {}).items():
                    if isinstance(user, dict):
                        existing = state.known.get(uid, {})
                        if user.get("ts", 0) >= existing.get("ts", 0):
                            state.known[uid] = dict(user)
                for fid, record in (body.get("files") or {}).items():
                    if isinstance(record, dict):
                        entry = dict(record)
                        entry["host"] = record.get("host") or sender
                        state.catalog[fid] = entry
                for fid, ts in (body.get("deleted") or {}).items():
                    if isinstance(ts, (int, float)) and ts > state.deleted.get(fid, 0):
                        state.deleted[fid] = ts
                        state.catalog.pop(fid, None)
                        for hidden_ids in state.hidden.values():
                            hidden_ids.discard(fid)
            self._respond(200, {"ok": True})

        elif path == "/chat":
            body = self._json_body()
            if not self._authorized(body):
                self._respond(403, {"error": "unauthorized"})
                return
            text = str(body.get("text", "")).strip()[:500]
            sender = str(body.get("from", "Device"))[:60]
            if text:
                with state.lock:
                    state.chat.append({"from": sender, "text": text,
                                       "time": time.time(), "mine": False})
                    state.chat = state.chat[-100:]
            self._respond(200, {"ok": True})

        elif path == "/api/chat":
            body = self._json_body()
            text = str(body.get("text", "")).strip()[:500]
            if text:
                broadcast_chat(state, text)
            self._respond(200, {"ok": True})

        elif path == "/api/settings":
            body = self._json_body()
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
                if "passcode" in body:
                    passcode = str(body["passcode"])[:128]
                    if passcode != state.passcode:
                        state.passcode = passcode
                        state.auth = auth_hash(passcode)
                        state.connections.clear()
                        state.pending_in.clear()
                        state.pending_out.clear()
                        state.nearby.clear()
                        state.known.clear()
                        state.adj.clear()
                        state.catalog = {fid: rec for fid, rec in state.files.items()}
            state.save()
            self._respond(200, {"ok": True, "downloads_dir": state.downloads_dir})

        elif path == "/api/qr":
            token = uuid.uuid4().hex[:10]
            with state.lock:
                state.qr_tokens[token] = time.time() + QR_TTL
                url = "http://%s:%d/?connect=%s&token=%s&name=%s" % (
                    state.ip, state.port, state.device_id, token, quote(state.name, safe=""))
            try:
                svg = qr_svg(url)
            except Exception as exc:
                self._respond(400, {"error": str(exc)})
                return
            self._respond(200, {"url": url, "svg": svg})

        elif path == "/api/qr-connect":
            body = self._json_body()
            device_id = str(body.get("device", ""))
            token = str(body.get("token", ""))
            with state.lock:
                valid = device_id == state.device_id and state.qr_tokens.get(token, 0) > time.time()
                if valid:
                    del state.qr_tokens[token]
                    client_id = uuid.uuid4().hex[:8]
                    client_name = str(body.get("name", "Phone"))[:60]
                    state.clients[client_id] = {"name": client_name, "ts": time.time()}
                    state.known[client_id] = {
                        "name": client_name, "ip": state.ip, "port": state.port,
                        "kind": "phone", "ts": time.time(), "host": state.device_id,
                    }
            if not valid:
                self._respond(400, {"error": "invalid or expired QR code"})
                return
            state.save()
            self._respond(200, {"ok": True}, extra_headers={
                "Set-Cookie": "lanx_uid=%s; Path=/; Max-Age=31536000" % client_id})

        else:
            self._respond(404, {"error": "not found"})


# --------------------------------------------------------------------------- #
# Entry point                                                                 #
# --------------------------------------------------------------------------- #

def parse_args(argv=None):
    parser = argparse.ArgumentParser(prog="lanx", description="Connected LAN file sharing.")
    parser.add_argument("--name", default=None, help="Display name (default: hostname)")
    parser.add_argument("--port", type=int, default=DEFAULT_HTTP_PORT,
                        help="Web port (default 8321, auto-increments if busy)")
    parser.add_argument("--discovery-port", type=int, default=DEFAULT_DISCOVERY_PORT,
                        help="UDP discovery port (default 45231)")
    parser.add_argument("--downloads", default=None,
                        help="Folder for the library and downloads (default: ./received)")
    parser.add_argument("--passcode", default=None, help="Shared network passcode")
    parser.add_argument("--no-browser", action="store_true", help="Don't open a browser tab")
    parser.add_argument("--verbose", action="store_true", help="Log HTTP requests")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    data_dir = os.path.abspath(args.downloads or os.path.join(os.getcwd(), "received"))
    os.makedirs(data_dir, exist_ok=True)
    state = AppState(
        data_dir=data_dir,
        name=args.name,
        passcode=args.passcode,
        downloads_dir=os.path.abspath(args.downloads) if args.downloads else None,
    )
    state.discovery_port = args.discovery_port

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    try:
        sock.bind(("0.0.0.0", args.discovery_port))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                        socket.inet_aton(DISCOVERY_MULTICAST) + socket.inet_aton("0.0.0.0"))
    except OSError as exc:
        print("Could not open discovery socket: %s" % exc, file=sys.stderr)
        return 1

    server = None
    for port in range(args.port, args.port + 30):
        try:
            server = LanXServer(("0.0.0.0", port), LanXHandler)
            state.port = port
            break
        except OSError:
            continue
    if server is None:
        print("Could not find a free port near %d" % args.port, file=sys.stderr)
        sock.close()
        return 1

    LanXHandler.state = state
    LanXHandler.verbose = args.verbose
    server.daemon_threads = True

    url = "http://127.0.0.1:%d" % state.port
    print("\n  " + "=" * 58)
    print("  LanX v%s is running" % VERSION)
    print("  Open this address: " + url)
    print("  Device: %s   LAN IP: %s   Passcode: %s" %
          (state.name, state.ip, state.passcode or "(none)"))
    print("  Library folder: %s" % state.library_dir)
    print("  Downloads folder: %s" % state.downloads_dir)
    print("  Press Ctrl+C to stop")
    print("  " + "=" * 58 + "\n")

    for thread in (
        threading.Thread(target=discovery_sender, args=(state,), daemon=True),
        threading.Thread(target=discovery_receiver, args=(state, sock), daemon=True),
        threading.Thread(target=gossip_loop, args=(state,), daemon=True),
        threading.Thread(target=janitor, args=(state,), daemon=True),
    ):
        thread.start()

    if not args.no_browser:
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()

    try:
        server.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        print("\nStopping LanX...")
    finally:
        server.shutdown()
        server.server_close()
        sock.close()
        state.save()
    return 0


if __name__ == "__main__":
    sys.exit(main())
