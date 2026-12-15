"""Network, filesystem, chunking, and atomic JSON helpers."""

import hashlib
import ipaddress
import json
import math
import os
import re
import socket
import uuid

from .config import CHUNK_SIZE, ID_RE, MAX_PARALLEL_CHUNKS, SMALL_FILE_LIMIT


def get_lan_ip():
    """Detect the primary LAN IPv4 address of this host (works offline too)."""
    for probe in (("8.8.8.8", 80), ("10.255.255.255", 1), ("192.168.1.1", 80)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(probe)
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
        except Exception:
            pass
        finally:
            sock.close()
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    return "127.0.0.1"


def valid_host_header(host_hdr, expected_port, lan_ip, conn=None, extra_hosts=None):
    """Verify Host header matches local interface IP, loopback, mDNS hostname, or allowed local host."""
    host_hdr = (host_hdr or "").strip()
    if not host_hdr:
        return False
    if host_hdr.startswith("["):
        end = host_hdr.find("]")
        if end == -1:
            return False
        hostname = host_hdr[1:end]
        rest = host_hdr[end + 1:]
        port_part = rest[1:] if rest.startswith(":") else ""
    elif ":" in host_hdr:
        hostname, port_part = host_hdr.rsplit(":", 1)
    else:
        hostname, port_part = host_hdr, ""
    if port_part:
        if port_part != str(expected_port):
            return False
    elif expected_port != 80:
        return False
    local_name = socket.gethostname().split(".")[0]
    allowed = {"127.0.0.1", "localhost", "::1", lan_ip, local_name, f"{local_name}.local"}
    if conn is not None:
        try:
            sock_ip = conn.getsockname()[0]
            if sock_ip:
                allowed.add(sock_ip)
        except Exception:
            pass
    for item in (extra_hosts or []):
        item = str(item or "").strip().lower()
        if not item:
            continue
        if item.startswith("[") and "]" in item:
            item = item[1:item.find("]")]
        elif ":" in item and item.count(":") == 1:
            item = item.rsplit(":", 1)[0]
        allowed.add(item)
    return hostname.lower() in {a.lower() for a in allowed if a}


def subnet_broadcast(ip):
    """Return the /24 broadcast address for an IPv4 address."""
    parts = ip.split(".")
    return ".".join(parts[:3] + ["255"]) if len(parts) == 4 else "255.255.255.255"


def safe_filename(name):
    """Sanitize a filename to prevent path separators and unsafe characters."""
    name = os.path.basename(str(name).replace("\\", "/"))
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    return (name.strip(" .") or "unnamed")[:180]


def unique_path(directory, name):
    """Return a non-colliding file path in *directory* based on *name*."""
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


def is_path_within(base_dir, target_path):
    """Return True if *target_path* is a non-symlink strictly inside *base_dir*."""
    if not target_path or os.path.islink(target_path):
        return False
    real_base = os.path.realpath(base_dir)
    real_target = os.path.realpath(target_path)
    try:
        return os.path.commonpath([real_base, real_target]) == real_base and real_target != real_base
    except ValueError:
        return False


def is_loopback(addr):
    try:
        return ipaddress.ip_address(str(addr)).is_loopback
    except ValueError:
        return False


def valid_peer_addr(ip_str, port):
    try:
        ip_obj = ipaddress.ip_address(str(ip_str))
        port_num = int(port)
        return not ip_obj.is_unspecified and not ip_obj.is_multicast and 1 <= port_num <= 65535
    except (ValueError, TypeError):
        return False


def valid_id(val):
    return isinstance(val, str) and bool(ID_RE.fullmatch(val))


def normalize_tags(raw_tags, limit=8, max_len=24):
    """Sanitize a list or comma-separated string of tags into unique clean strings."""
    if isinstance(raw_tags, str):
        items = raw_tags.split(",")
    elif isinstance(raw_tags, (list, tuple)):
        items = raw_tags
    else:
        return []
    cleaned = []
    seen = set()
    for item in items:
        tag = re.sub(r"\s+", " ", str(item or "").strip().lstrip("#")).strip()[:max_len]
        if not tag:
            continue
        key = tag.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(tag)
        if len(cleaned) >= limit:
            break
    return cleaned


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


def save_raw(path, raw_text, mode=0o600):
    """Atomically write *raw_text* to *path* with restrictive file permissions."""
    temp = f"{path}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        with open(temp, "w", encoding="utf-8") as handle:
            handle.write(raw_text)
        try:
            os.chmod(temp, mode)
        except OSError:
            pass
        os.replace(temp, path)
    except Exception:
        try:
            os.remove(temp)
        except OSError:
            pass
