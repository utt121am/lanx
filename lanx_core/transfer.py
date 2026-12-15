"""Parallel chunked file downloader and network chat broadcaster."""

import os
import shutil
import threading
import time
import uuid
import zipfile

from .config import MAX_FILE_SIZE, MIN_FREE_DISK, SHA256_RE
from .net import fetch_bytes, fetch_json, request
from .utils import chunk_plan, chunk_slice, file_sha256, safe_filename, unique_path, valid_id


def download_file(state, fid, uid, dest_dir=None, dest_name=None):
    with state.lock:
        rec = dict(state.catalog.get(fid, {}))
        if not rec or not state.visible(rec, uid):
            return False, None, "file not available"
        host_id = rec.get("host", "")
        size = rec.get("size", 0)
        sha = rec.get("sha", "")
        target_dir = dest_dir or state.downloads_dir
        local = dict(state.files.get(fid, {})) if host_id == state.device_id else None
        peer = dict(state.known.get(host_id, {})) if host_id != state.device_id else None
        pair_key = state.pair_key_bytes(host_id) if host_id != state.device_id else None
        my_id = state.device_id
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
        file_op_lock = getattr(state, "_dl_file_lock", state.lock)
        with file_op_lock:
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
            job["status"] = "done"
            job["finished"] = time.time()
    except Exception as exc:
        err_msg = str(exc)
        with state.lock:
            job["status"] = "failed"
            job["error"] = err_msg
            job["finished"] = time.time()
        state.save()
        return False, None, err_msg
    finally:
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass
    state.save()
    return True, final_path, None


def build_zip_archive(state, ids, uid, zip_path):
    """Write selected visible *ids* into *zip_path* and return count of archived files."""
    added = 0
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
        for fid in ids:
            if not valid_id(fid):
                continue
            with state.lock:
                rec = dict(state.catalog.get(fid, {}))
                allowed = bool(rec) and state.visible(rec, uid)
                host_id = rec.get("host", "")
                local = dict(state.files.get(fid, {})) if host_id == state.device_id else None
                peer = dict(state.known.get(host_id, {})) if host_id != state.device_id else None
                pair_key = state.pair_key_bytes(host_id) if host_id != state.device_id else None
                my_id = state.device_id
            if not allowed:
                continue
            name = safe_filename(rec.get("name", "file"))
            # Text notes may be stored without extension; give them .txt in ZIP downloads.
            base = os.path.basename(name)
            if "." not in base and len(base) <= 80:
                name = name + ".txt"
            arcname = name
            existing = zf.namelist()
            if arcname in existing:
                stem, ext = os.path.splitext(name)
                n = 2
                while arcname in existing:
                    arcname = "%s_%d%s" % (stem, n, ext)
                    n += 1
            try:
                if host_id == my_id:
                    src = local.get("path", "") if local else ""
                    if src and os.path.isfile(src):
                        zf.write(src, arcname)
                        added += 1
                else:
                    if not peer or not pair_key:
                        continue
                    status, plan = fetch_json(peer["ip"], peer["port"], "/api/file-manifest", {
                        "file_id": fid, "from": my_id, "user_id": uid,
                    }, auth_key=pair_key, sender_id=my_id)
                    if status != 200:
                        continue
                    total = int(plan.get("total", 0))
                    with zf.open(arcname, "w") as out:
                        for index in range(total):
                            chunk_status, body = fetch_bytes(
                                peer["ip"], peer["port"], "/api/file-chunk",
                                {"file_id": fid, "index": index, "from": my_id, "user_id": uid},
                                timeout=30, auth_key=pair_key, sender_id=my_id,
                            )
                            if chunk_status != 200:
                                raise RuntimeError("chunk fetch failed")
                            out.write(body)
                    added += 1
            except Exception:
                continue
    return added


def bulk_download_to_dir(state, ids, uid, dest_dir, as_zip=False, zip_name="", names_map=None):
    """Save multiple files (individually or as a ZIP) directly into *dest_dir*."""
    os.makedirs(dest_dir, exist_ok=True)
    clean_ids = [x for x in dict.fromkeys(str(i) for i in ids) if valid_id(x)][:500]
    if not clean_ids:
        return {"ok": False, "dir": dest_dir, "saved": [], "failed": [{"error": "no files selected"}]}

    if as_zip:
        zname = safe_filename(zip_name or ("LanX-files-%d.zip" % len(clean_ids)))
        if not zname.lower().endswith(".zip"):
            zname += ".zip"
        temp_zip = os.path.join(state.library_dir, "zip-" + uuid.uuid4().hex[:12] + ".zip")
        try:
            added = build_zip_archive(state, clean_ids, uid, temp_zip)
            if added == 0:
                return {"ok": False, "dir": dest_dir, "saved": [], "failed": [{"error": "no downloadable files found"}]}
            file_op_lock = getattr(state, "_dl_file_lock", state.lock)
            with file_op_lock:
                final_zip = unique_path(dest_dir, zname)
                shutil.move(temp_zip, final_zip)
                temp_zip = None
            size = os.path.getsize(final_zip)
            with state.lock:
                state.downloads.append({
                    "name": os.path.basename(final_zip),
                    "path": final_zip,
                    "size": size,
                    "from": "bulk (%d files)" % added,
                    "time": time.time(),
                })
            state.save()
            return {"ok": True, "dir": dest_dir, "saved": [final_zip], "failed": [], "count": added}
        finally:
            if temp_zip and os.path.exists(temp_zip):
                try:
                    os.remove(temp_zip)
                except OSError:
                    pass

    names = names_map if isinstance(names_map, dict) else {}
    saved = []
    failed = []
    res_lock = threading.Lock()
    queue = list(clean_ids)
    q_lock = threading.Lock()

    def worker():
        while True:
            with q_lock:
                if not queue:
                    return
                fid = queue.pop(0)
            custom_name = safe_filename(names[fid]) if names.get(fid) else None
            ok, path, err = download_file(state, fid, uid, dest_dir=dest_dir, dest_name=custom_name)
            with res_lock:
                if ok and path:
                    saved.append(path)
                else:
                    failed.append({"id": fid, "error": err or "download failed"})

    workers = [threading.Thread(target=worker, daemon=True) for _ in range(min(3, len(clean_ids)))]
    for t in workers:
        t.start()
    for t in workers:
        t.join()

    return {"ok": len(saved) > 0, "dir": dest_dir, "saved": saved, "failed": failed}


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
