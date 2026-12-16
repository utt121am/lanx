"""Thread-safe persistent application state, session tokens, and visibility."""

import hashlib
import hmac
import json
import math
import os
import re
import secrets
import socket
import threading
import time

from . import downloader
from .config import INFO_TTL, MAX_NONCES, NONCE_RE, PEER_SIG_WINDOW, PEER_TIMEOUT, SHA256_RE
from .crypto import auth_hash
from .utils import get_lan_ip, load_json, normalize_tags, save_raw, valid_id


class AppState:
    def __init__(self, data_dir, name=None, passcode=None, downloads_dir=None, network_mode="lan", public_host="", wan_profile="private_p2p"):
        # network_mode/public_host/wan_profile are kept for state compatibility.
        self.device_id = secrets.token_hex(6)
        self.session_key = secrets.token_hex(32)
        self.admin_secret = secrets.token_hex(24)
        self.data_dir = os.path.abspath(data_dir)
        self.downloads_dir = os.path.abspath(downloads_dir or self.data_dir)
        self.library_dir = os.path.join(self.data_dir, "library")
        os.makedirs(self.library_dir, mode=0o700, exist_ok=True)
        os.makedirs(self.downloads_dir, exist_ok=True)
        self.state_path = os.path.join(self.data_dir, ".lanx_state.json")

        self.name = socket.gethostname()
        self._empty_auth = auth_hash("")
        self.auth = self._empty_auth
        self.ip = get_lan_ip()
        self.port = None
        self.portal_port = None
        self.discovery_port = None
        self.network_mode = "wan" if str(network_mode).lower() == "wan" else "lan"
        self.public_host = str(public_host or "").strip().lower()
        self.wan_profile = "public_url" if str(wan_profile).lower() == "public_url" else "private_p2p"

        self.nearby = {}         # device id -> info
        self.connections = set()
        self.peer_keys = {}      # peer device id -> 64-char hex pairwise key
        self.pending_in = {}     # device id -> info
        self.pending_out = set()
        self.pending_dh = {}     # device id -> {priv, pub, ts}
        self.known = {}          # user id -> {name, ip, port, kind, ts, host}
        self.adj = {}            # device id -> {neighbors: [], ts}
        self.files = {}          # hosted file id -> record (with local path)
        self.catalog = {}        # all known file id -> record
        self.deleted = {}        # file id -> deletion time, gossiped to the mesh
        self.hidden = {}         # user id -> set of file ids
        self.local_meta = {}     # user id -> {file id -> {pinned, tags}}
        self.clients = {}        # QR-paired browser users
        self.downloads = []
        self.downloader_history = []
        self.download_jobs = {}
        self.qr_tokens = {}
        self.seen_nonces = {}    # (scope, sender, nonce) -> expiry ts
        self.auth_failures = {}  # ip -> [timestamps]
        self.chat = []

        self.lock = threading.RLock()
        self._save_lock = threading.Lock()
        self._dl_file_lock = threading.Lock()
        self._has_saved_downloads_dir = False
        self._load()
        if name is not None:
            self.name = name
        if passcode is not None:
            self.auth = auth_hash(passcode)
        if downloads_dir is not None and not self._has_saved_downloads_dir:
            self.downloads_dir = os.path.abspath(downloads_dir)
            os.makedirs(self.downloads_dir, exist_ok=True)
        # LAN-only runtime (WAN options intentionally not exposed in CLI/UI).
        self.network_mode = "lan"
        self.public_host = ""
        self.wan_profile = "private_p2p"
        self._refresh_key_caches()

    def _refresh_key_caches(self):
        self._auth_bytes = bytes.fromhex(self.auth)
        self._session_bytes = bytes.fromhex(self.session_key)

    def _load(self):
        saved = load_json(self.state_path, {})
        self.name = saved.get("name", self.name)
        if saved.get("auth"):
            self.auth = str(saved["auth"])
        elif "passcode" in saved:
            self.auth = auth_hash(saved.get("passcode", ""))
        self.device_id = saved.get("device_id", self.device_id)
        if saved.get("session_key"):
            self.session_key = str(saved["session_key"])
        if saved.get("admin_secret"):
            self.admin_secret = str(saved["admin_secret"])
        if saved.get("downloads_dir"):
            self.downloads_dir = os.path.abspath(saved["downloads_dir"])
            os.makedirs(self.downloads_dir, exist_ok=True)
            self._has_saved_downloads_dir = True
        if saved.get("network_mode") in ("lan", "wan"):
            self.network_mode = saved["network_mode"]
        if saved.get("public_host"):
            self.public_host = str(saved.get("public_host", "")).strip().lower()
        if saved.get("wan_profile") in ("private_p2p", "public_url"):
            self.wan_profile = saved["wan_profile"]
        self.peer_keys = {
            k: str(v) for k, v in saved.get("peer_keys", {}).items()
            if valid_id(k) and isinstance(v, str) and SHA256_RE.fullmatch(v)
        }
        self.connections = {
            cid for cid in saved.get("connections", []) if cid in self.peer_keys
        }
        self.known = {k: v for k, v in saved.get("known", {}).items() if v}
        self.adj = {k: v for k, v in saved.get("adj", {}).items() if v}
        self.files = {k: v for k, v in saved.get("files", {}).items() if v}
        self.catalog = {k: v for k, v in saved.get("catalog", {}).items() if v}
        self.deleted = saved.get("deleted", {})
        self.hidden = {k: set(v) for k, v in saved.get("hidden", {}).items()}
        self.local_meta = {
            uid: {
                fid: {
                    **({"pinned": bool(meta["pinned"])} if "pinned" in meta else {}),
                    **({"tags": normalize_tags(meta["tags"])} if "tags" in meta else {}),
                }
                for fid, meta in per_user.items()
                if valid_id(fid) and isinstance(meta, dict)
            }
            for uid, per_user in saved.get("local_meta", {}).items()
            if isinstance(per_user, dict)
        }
        self.clients = saved.get("clients", {})
        self.downloads = saved.get("downloads", [])
        saved_history = saved.get("downloader_history", [])
        self.downloader_history = [
            dict(item) for item in saved_history[:60] if isinstance(item, dict)
        ] if isinstance(saved_history, list) else []
        self.chat = saved.get("chat", [])[-100:]

    def save(self):
        with self._save_lock:
            with self.lock:
                payload = json.dumps({
                    "name": self.name, "auth": self.auth,
                    "device_id": self.device_id,
                    "session_key": self.session_key,
                    "admin_secret": self.admin_secret,
                    "downloads_dir": self.downloads_dir,
                    "network_mode": self.network_mode,
                    "public_host": self.public_host,
                    "wan_profile": self.wan_profile,
                    "connections": sorted(self.connections),
                    "peer_keys": self.peer_keys,
                    "known": self.known, "adj": self.adj,
                    "files": self.files, "catalog": self.catalog,
                    "deleted": self.deleted,
                    "hidden": {k: sorted(v) for k, v in self.hidden.items()},
                    "local_meta": self.local_meta,
                    "clients": self.clients, "downloads": self.downloads,
                    "downloader_history": self.downloader_history[:60],
                    "chat": self.chat[-100:],
                })
            save_raw(self.state_path, payload)

    def set_auth(self, new_auth_hex):
        self.auth = new_auth_hex
        self._auth_bytes = bytes.fromhex(new_auth_hex)

    def auth_bytes(self):
        return self._auth_bytes

    def pair_key_bytes(self, peer_id):
        hex_key = self.peer_keys.get(peer_id)
        return bytes.fromhex(hex_key) if hex_key else None

    def check_nonce(self, scope, sender_id, nonce, ts, window=PEER_SIG_WINDOW):
        if not NONCE_RE.fullmatch(str(nonce or "")):
            return False
        now = time.time()
        try:
            ts_val = float(ts)
        except (TypeError, ValueError):
            return False
        if not math.isfinite(ts_val) or abs(now - ts_val) > window:
            return False
        key = (scope, str(sender_id), str(nonce))
        with self.lock:
            if len(self.seen_nonces) >= MAX_NONCES:
                self.seen_nonces = {k: exp for k, exp in self.seen_nonces.items() if exp > now}
                if len(self.seen_nonces) >= MAX_NONCES:
                    return False
            exp = self.seen_nonces.get(key)
            if exp and exp > now:
                return False
            self.seen_nonces[key] = now + window
        return True

    def is_rate_limited(self, ip, limit=10, window=60.0):
        now = time.time()
        with self.lock:
            recent = [t for t in self.auth_failures.get(ip, []) if now - t < window]
            if recent:
                self.auth_failures[ip] = recent
            else:
                self.auth_failures.pop(ip, None)
            return len(recent) >= limit

    def record_auth_failure(self, ip, window=60.0):
        now = time.time()
        with self.lock:
            recent = [t for t in self.auth_failures.get(ip, []) if now - t < window]
            recent.append(now)
            self.auth_failures[ip] = recent

    def sign_session(self, uid):
        sig = hmac.new(self._session_bytes, uid.encode("utf-8"), hashlib.sha256).hexdigest()
        return "%s.%s" % (uid, sig)

    def verify_session(self, token):
        if not token or "." not in token:
            return None, None
        uid, sig = token.split(".", 1)
        if not re.fullmatch(r"[a-zA-Z0-9]+", uid):
            return None, None
        expected = hmac.new(self._session_bytes, uid.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, sig):
            return None, None
        with self.lock:
            if uid == self.device_id:
                return uid, "host"
            if uid in self.clients:
                return uid, "phone"
        return None, None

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
        rec = {k: v for k, v in record.items() if k not in ("path", "local", "seen", "share_token")}
        rec["id"] = fid
        rec["host"] = host or self.device_id
        rec["pinned"] = bool(record.get("pinned"))
        rec["tags"] = normalize_tags(record.get("tags", []))
        return rec

    # -- UI snapshot -------------------------------------------------------- #

    def snapshot(self, uid, role="host"):
        now = time.time()
        is_host = role == "host"
        dl_status = downloader.status(self) if is_host else {
            "capabilities": downloader.capabilities(), "jobs": [], "downloads_dir": ""}
        with self.lock:
            nearby = []
            if is_host:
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
                if now - user.get("ts", 0) > INFO_TTL or user_id == self.device_id:
                    continue
                kind = user.get("kind", "device")
                if kind == "device" and user_id not in self.connections:
                    continue
                network.append({
                    "id": user_id, "name": user.get("name", user_id),
                    "kind": kind, "connected": True,
                })
            for client_id, client in self.clients.items():
                if not any(u["id"] == client_id for u in network):
                    network.append({"id": client_id, "name": client.get("name", "Phone"),
                                    "kind": "phone", "connected": True})

            my_files = []
            for fid, rec in self.files.items():
                if rec.get("owner") != uid:
                    continue
                entry = self.public_record(fid, rec, rec.get("host"))
                entry["selected"] = rec.get("selected", [])
                my_files.append(entry)
            my_files.sort(key=lambda f: (bool(f.get("pinned")), f.get("created", 0)), reverse=True)

            hidden_ids = self.hidden.get(uid, set())
            user_meta = self.local_meta.get(uid, {})
            network_files = []
            for fid, rec in self.catalog.items():
                if fid in hidden_ids or not self.visible(rec, uid):
                    continue
                if rec.get("host") == self.device_id and rec.get("owner") == uid:
                    continue
                entry = self.public_record(fid, rec, rec.get("host"))
                override = user_meta.get(fid)
                if isinstance(override, dict):
                    if "pinned" in override:
                        entry["pinned"] = bool(override["pinned"])
                    if "tags" in override:
                        entry["tags"] = normalize_tags(override["tags"])
                entry["download"] = dict(self.download_jobs.get(fid, {})) if is_host else {}
                network_files.append(entry)
            network_files.sort(key=lambda f: (bool(f.get("pinned")), f.get("created", 0)), reverse=True)

            chat = []
            for msg in self.chat[-100:]:
                item = dict(msg)
                msg_from = item.get("from_id")
                if msg_from:
                    item["mine"] = msg_from == self.device_id
                else:
                    # Legacy fallback (older messages had no from_id)
                    item["mine"] = bool(item.get("mine")) or item.get("from") == "me"
                chat.append(item)

            return {
                "me": {"device_id": self.device_id, "user_id": uid, "role": role,
                       "name": self.name if is_host else self.clients.get(uid, {}).get("name", "Phone"),
                       "ip": self.ip, "port": self.port,
                       "portal_port": self.portal_port if is_host else None,
                       "network_mode": self.network_mode,
                       "public_host": self.public_host,
                       "wan_profile": self.wan_profile},
                "settings": {"name": self.name,
                             "has_passcode": not hmac.compare_digest(self.auth, self._empty_auth),
                             "downloads_dir": self.downloads_dir if is_host else "",
                             "default_dir": self.data_dir if is_host else "",
                             "network_mode": self.network_mode,
                             "public_host": self.public_host,
                             "wan_profile": self.wan_profile},
                "nearby": nearby, "network": network,
                "my_files": my_files, "network_files": network_files,
                "downloads": list(reversed(self.downloads[-40:])) if is_host else [],
                "chat": chat,
                "downloader": dl_status,
            }
