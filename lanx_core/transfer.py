"""Parallel chunked file downloader and network chat broadcaster."""

import os
import shutil
import threading
import time
import uuid

from .config import MAX_FILE_SIZE, MIN_FREE_DISK, SHA256_RE
from .net import fetch_bytes, fetch_json, request
from .utils import chunk_plan, chunk_slice, file_sha256, safe_filename, unique_path


def download_file(state, fid, uid, dest_dir=None, dest_name=None):
    with state.lock:
        rec = dict(state.catalog.get(fid, {}))
        if not rec or not state.visible(rec, uid):
            return
        host_id = rec.get("host", "")
        size = rec.get("size", 0)
        sha = rec.get("sha", "")
        target_dir = dest_dir or state.downloads_dir
        local = dict(state.files.get(fid, {})) if host_id == state.device_id else None
        peer = dict(state.known.get(host_id, {})) if host_id != state.device_id else None
        pair_key = state.pair_key_bytes(host_id) if host_id != state.device_id else None
        my_id = state.device_id
        my_name = state.name
        job = {"status": "downloading", "done": 0, "size": size,
               "error": None, "finished": None}
        state.download_jobs[fid] = job

    temp_path = None
    try:
        if not isinstance(size, int) or size < 0 or size > MAX_FILE_SIZE:
            raise RuntimeError("invalid file size")
        if not SHA256_RE.fullmatch(str(sha)):
            raise RuntimeError("invalid file checksum metadata")
        free = shutil.disk_usage(state.library_dir).free
        if size + MIN_FREE_DISK > free:
            raise RuntimeError("not enough disk space")

        total, length = chunk_plan(size)

        if host_id == my_id:
            if not local or not os.path.isfile(local.get("path", "")):
                raise RuntimeError("local file missing")
            plan = {"id": fid, "name": local["name"], "size": size,
                    "sha": sha, "total": total, "length": length}
            source_path = local["path"]
        else:
            if not peer or not pair_key:
                raise RuntimeError("file owner is offline")
            status, plan = fetch_json(peer["ip"], peer["port"], "/api/file-manifest", {
                "file_id": fid, "from": my_id, "user_id": uid,
            }, auth_key=pair_key, sender_id=my_id)
            if status != 200:
                raise RuntimeError("owner denied access")
            if plan.get("size") != size or plan.get("sha") != sha:
                raise RuntimeError("manifest mismatch")

        temp_path = os.path.join(state.library_dir, "dl-" + uuid.uuid4().hex[:12])
        with open(temp_path, "wb") as handle:
            handle.truncate(size)

        errors = []
        error_lock = threading.Lock()
        file_lock = threading.Lock()

        def worker(index):
            offset, expected = chunk_slice(size, length, index)
            try:
                if host_id == my_id:
                    with open(source_path, "rb") as handle:
                        handle.seek(offset)
                        body = handle.read(expected)
                else:
                    status_code, body = fetch_bytes(
                        peer["ip"], peer["port"], "/api/file-chunk",
                        {"file_id": fid, "index": index, "from": my_id, "user_id": uid},
                        timeout=20, auth_key=pair_key, sender_id=my_id,
                    )
                    if status_code != 200:
                        raise RuntimeError("owner returned HTTP %d" % status_code)
                if len(body) != expected:
                    raise RuntimeError("short chunk")
                with file_lock:
                    with open(temp_path, "r+b") as handle:
                        handle.seek(offset)
                        handle.write(body)
                with state.lock:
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

        new_id = uuid.uuid4().hex[:14]
        copy_path = os.path.join(state.library_dir, new_id)
        shutil.copyfile(final_path, copy_path)

        with state.lock:
            state.downloads.append({
                "name": os.path.basename(final_path),
                "path": final_path,
                "size": size,
                "from": rec.get("owner_name", "network"),
                "time": time.time(),
            })
            new_record = {
                "name": os.path.basename(final_path), "size": size, "sha": sha,
                "path": copy_path, "owner": uid,
                "owner_name": rec.get("owner_name", my_name),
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


def broadcast_chat(state, text, sender_label="me"):
    with state.lock:
        state.chat.append({
            "from": sender_label,
            "from_id": state.device_id,
            "text": text,
            "time": time.time(),
            "mine": True,
        })
        targets = []
        for peer_id in state.connections:
            user = state.known.get(peer_id) or state.nearby.get(peer_id)
            pair_key = state.pair_key_bytes(peer_id)
            if user and pair_key:
                targets.append((user["ip"], user["port"], pair_key))
        my_id = state.device_id
        my_name = state.name
    for ip, port, pair_key in targets:
        try:
            request(ip, port, "/chat", {
                "text": text,
                "from": sender_label if sender_label != "me" else my_name,
                "from_id": my_id,
            }, timeout=5, auth_key=pair_key, sender_id=my_id)
        except Exception:
            pass
