"""Peer HTTP client helpers and background discovery, gossip, and janitor threads."""

import hmac
import http.client
import json
import secrets
import socket
import time
from urllib.parse import quote

from .config import (
    BROADCAST_INTERVAL,
    DISCOVERY_MULTICAST,
    GOSSIP_INTERVAL,
    INFO_TTL,
    PEER_TIMEOUT,
    QR_TTL,
    TOMBSTONE_TTL,
)
from .crypto import sign_discovery, signed_headers
from .utils import subnet_broadcast, valid_id, valid_peer_addr


def request(host, port, path, payload=None, method="POST", timeout=10,
            auth_key=None, sender_id=None):
    """Send a JSON HTTP request and return (status, parsed_body)."""
    conn = http.client.HTTPConnection(host, int(port), timeout=timeout)
    try:
        body = json.dumps(payload).encode("utf-8") if payload is not None else b""
        headers = {"Content-Type": "application/json"}
        if payload is not None:
            headers["Content-Length"] = str(len(body))
        if auth_key is not None and sender_id:
            headers.update(signed_headers(auth_key, sender_id, method, path, body))
        conn.request(method, path, body=body if payload is not None else None, headers=headers)
        response = conn.getresponse()
        raw = response.read()
        try:
            data = json.loads(raw.decode("utf-8")) if raw else {}
        except ValueError:
            data = {}
        return response.status, data
    finally:
        conn.close()


def fetch_bytes(host, port, path, params, timeout=20, auth_key=None, sender_id=None):
    """Send a signed HTTP GET request and return (status, raw_bytes)."""
    query = "&".join("%s=%s" % (quote(str(k)), quote(str(v))) for k, v in params.items())
    path_and_query = path + ("?" + query if query else "")
    headers = signed_headers(auth_key, sender_id, "GET", path_and_query) if (auth_key is not None and sender_id) else {}
    conn = http.client.HTTPConnection(host, int(port), timeout=timeout)
    try:
        conn.request("GET", path_and_query, headers=headers)
        response = conn.getresponse()
        return response.status, response.read()
    finally:
        conn.close()


def fetch_json(host, port, path, params, timeout=10, auth_key=None, sender_id=None):
    """Send a signed HTTP GET request and return (status, parsed_json)."""
    status, raw = fetch_bytes(host, port, path, params, timeout=timeout,
                              auth_key=auth_key, sender_id=sender_id)
    try:
        data = json.loads(raw.decode("utf-8")) if raw else {}
    except (ValueError, UnicodeDecodeError):
        data = {}
    return status, data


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
            ts = "%.3f" % time.time()
            nonce = secrets.token_hex(12)
            sig = sign_discovery(
                state.auth_bytes(), state.device_id, state.name, state.port, ts, nonce
            )
            beacon = {
                "id": state.device_id, "name": state.name,
                "port": state.port, "ts": ts, "nonce": nonce, "sig": sig,
            }
            if state.portal_port:
                beacon["portal_port"] = state.portal_port
            payload = json.dumps(beacon).encode("utf-8")
        for target in targets:
            try:
                sock.sendto(payload, target)
            except Exception:
                pass
        time.sleep(BROADCAST_INTERVAL)


def discovery_receiver(state, sock):
    while True:
        try:
            data, sender_addr = sock.recvfrom(65535)
        except OSError:
            return
        try:
            msg = json.loads(data.decode("utf-8"))
            if not isinstance(msg, dict):
                continue
            peer_id = str(msg.get("id", ""))
            peer_ip = sender_addr[0]
            peer_name = str(msg.get("name", "Unknown"))[:60]
            peer_port = int(msg.get("port", 0))
            ts = str(msg.get("ts", ""))
            nonce = str(msg.get("nonce", ""))
            sig = str(msg.get("sig", ""))
            if (not valid_id(peer_id) or peer_id == state.device_id
                    or not valid_peer_addr(peer_ip, peer_port)):
                continue
            with state.lock:
                auth_bytes = state.auth_bytes()
            expected = sign_discovery(auth_bytes, peer_id, peer_name, peer_port, ts, nonce)
            if not hmac.compare_digest(sig, expected):
                continue
            if not state.check_nonce("discover", peer_id, nonce, ts):
                continue
        except (ValueError, TypeError, AttributeError):
            continue
        now = time.time()
        with state.lock:
            state.nearby[peer_id] = {
                "id": peer_id, "name": peer_name,
                "ip": peer_ip, "port": peer_port, "last_seen": now,
            }
            existing = state.known.get(peer_id, {})
            if existing.get("kind") != "phone":
                state.known[peer_id] = {
                    "name": peer_name, "ip": peer_ip,
                    "port": peer_port, "kind": "device", "ts": now,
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
                pair_key = state.pair_key_bytes(peer_id)
                if user and user.get("ip") and user.get("port") and pair_key:
                    targets.append((peer_id, user["ip"], user["port"], pair_key))
            members = {uid: dict(u) for uid, u in state.known.items()
                       if now - u.get("ts", 0) <= INFO_TTL}
            neighbors = sorted(state.connections)
            deleted = dict(state.deleted)
            my_id, my_name, my_ip, my_port = state.device_id, state.name, state.ip, state.port
        for peer_id, ip, port, pair_key in targets:
            payload = {
                "from": my_id, "name": my_name, "ip": my_ip, "port": my_port,
                "neighbors": neighbors, "members": members, "deleted": deleted, "files": {},
            }
            with state.lock:
                for fid, rec in state.catalog.items():
                    if fid in state.deleted or not state.visible(rec, peer_id):
                        continue
                    payload["files"][fid] = state.public_record(
                        fid, rec, rec.get("host", state.device_id))
            try:
                request(ip, port, "/gossip", payload, timeout=8,
                        auth_key=pair_key, sender_id=my_id)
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
            for fid in [k for k, v in state.catalog.items()
                        if v.get("host") != state.device_id and now - v.get("seen", now) > INFO_TTL]:
                del state.catalog[fid]
                changed = True
            for key in [k for k, v in state.qr_tokens.items() if now > v]:
                del state.qr_tokens[key]
                changed = True
            for key in [k for k, v in state.pending_dh.items() if now - v.get("ts", 0) > QR_TTL]:
                del state.pending_dh[key]
            for key in [k for k, v in state.deleted.items() if now - v > TOMBSTONE_TTL]:
                del state.deleted[key]
                changed = True
            for key in [k for k, exp in state.seen_nonces.items() if now > exp]:
                del state.seen_nonces[key]
            for ip in list(state.auth_failures):
                recent = [t for t in state.auth_failures[ip] if now - t < 60.0]
                if recent:
                    state.auth_failures[ip] = recent
                else:
                    del state.auth_failures[ip]
            for fid, job in list(state.download_jobs.items()):
                if job.get("finished") and now - job["finished"] > 120:
                    del state.download_jobs[fid]
                    changed = True
        if changed:
            state.save()
