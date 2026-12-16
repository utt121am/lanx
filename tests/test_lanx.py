"""Unit, security, and integration tests for LanX v3 (pure Python stdlib)."""

import hashlib
import hmac
import http.client
import io
import json
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.parse
from unittest import mock
import zipfile

from lanx_core import autostart, downloader
from lanx_core.config import DEFAULT_PORTAL_PORT
from lanx_core.crypto import sign_discovery, signed_headers
from lanx_core.packager import PortalPackager
from lanx_core.portal import start_portal_server
from lanx_core.qr import qr_matrix, qr_svg
from lanx_core.server import LanXHandler, LanXServer
from lanx_core.state import AppState
from lanx_core.transfer import download_file
from lanx_core.utils import chunk_plan, chunk_slice, file_sha256, is_path_within, normalize_tags, safe_filename, valid_host_header


def start_test_node(tmpdir, name, passcode="test-secret-123"):
    data_dir = os.path.join(tmpdir, name)
    os.makedirs(data_dir, exist_ok=True)
    state = AppState(data_dir=data_dir, name=name, passcode=passcode)
    state.ip = "127.0.0.1"
    server = LanXServer(("127.0.0.1", 0), LanXHandler)
    state.port = server.server_address[1]
    handler_cls = type(f"Handler_{name}", (LanXHandler,), {"state": state, "verbose": False})
    server.RequestHandlerClass = handler_cls
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    return state, server


def http_req(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    hdrs = dict(headers or {})
    if "Host" not in hdrs:
        hdrs["Host"] = f"127.0.0.1:{port}"
    raw = None
    if isinstance(body, (dict, list)):
        raw = json.dumps(body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
        hdrs.setdefault("Content-Length", str(len(raw)))
    elif isinstance(body, bytes):
        raw = body
        hdrs.setdefault("Content-Length", str(len(raw)))
    conn.request(method, path, body=raw, headers=hdrs)
    resp = conn.getresponse()
    data = resp.read()
    resp_headers = dict(resp.getheaders())
    conn.close()
    return resp.status, resp_headers, data


class TestLanXHelpers(unittest.TestCase):
    def test_safe_filename_and_chunk_plan(self):
        self.assertEqual(safe_filename("../../etc/passwd"), "passwd")
        self.assertEqual(safe_filename(".."), "unnamed")
        self.assertEqual(normalize_tags(["#Work", "work", "  invoice  ", "", "a" * 30]), ["Work", "invoice", "a" * 24])
        self.assertEqual(normalize_tags("#photo, video, Photo"), ["photo", "video"])
        self.assertEqual(chunk_plan(500), (1, 500))
        total, length = chunk_plan(2_000_000)
        self.assertEqual(total, 6)
        covered = sum(chunk_slice(2_000_000, length, i)[1] for i in range(total))
        self.assertEqual(covered, 2_000_000)

    def test_qr_generation(self):
        size, matrix = qr_matrix("http://192.168.1.10:8321/?connect=abc&token=123")
        self.assertGreaterEqual(size, 21)
        self.assertEqual(len(matrix), size)
        svg = qr_svg("http://192.168.1.10:8321/")
        self.assertTrue(svg.startswith("<svg ") and svg.endswith("</svg>"))

    def test_is_path_within(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = os.path.join(tmpdir, "dl")
            os.makedirs(base)
            inside = os.path.join(base, "file.txt")
            outside = os.path.join(tmpdir, "other.txt")
            self.assertTrue(is_path_within(base, inside))
            self.assertFalse(is_path_within(base, base))
            self.assertFalse(is_path_within(base, outside))

    def test_valid_host_header_allows_mdns_and_blocks_evil(self):
        local_name = socket.gethostname().split(".")[0]
        self.assertEqual(DEFAULT_PORTAL_PORT, 4444)
        self.assertTrue(valid_host_header(f"{local_name}.local:4444", 4444, "192.168.1.5"))
        self.assertTrue(valid_host_header("192.168.1.5:4444", 4444, "192.168.1.5"))
        self.assertFalse(valid_host_header("evil.com:4444", 4444, "192.168.1.5"))


class TestLanXSecurityAndMesh(unittest.TestCase):
    def setUp(self):
        self.tmpdir_ctx = tempfile.TemporaryDirectory()
        self.tmpdir = self.tmpdir_ctx.name
        self.state_a, self.srv_a = start_test_node(self.tmpdir, "nodeA")
        self.state_b, self.srv_b = start_test_node(self.tmpdir, "nodeB")
        self.state_c, self.srv_c = start_test_node(self.tmpdir, "nodeC")

    def tearDown(self):
        for srv in (self.srv_a, self.srv_b, self.srv_c):
            srv.shutdown()
            srv.server_close()
        self.tmpdir_ctx.cleanup()

    def _connect_a_to_b(self):
        self.state_a.nearby[self.state_b.device_id] = {
            "id": self.state_b.device_id, "name": self.state_b.name,
            "ip": "127.0.0.1", "port": self.state_b.port, "last_seen": time.time(),
        }
        st, _, _ = http_req(self.state_a.port, "POST", "/connect", {"id": self.state_b.device_id})
        self.assertEqual(st, 200)
        st, _, _ = http_req(self.state_b.port, "POST", "/connection/accept", {"id": self.state_a.device_id})
        self.assertEqual(st, 200)
        return bytes.fromhex(self.state_a.peer_keys[self.state_b.device_id])

    def test_host_header_and_csrf_protection(self):
        st, _, _ = http_req(self.state_a.port, "GET", "/", headers={"Host": f"evil.com:{self.state_a.port}"})
        self.assertEqual(st, 403)
        st, _, _ = http_req(self.state_a.port, "GET", "/", headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(st, 403)
        st, _, _ = http_req(
            self.state_a.port, "POST", "/api/settings", {"name": "hacked"},
            headers={"Origin": f"http://evil.com:{self.state_a.port}"}
        )
        self.assertEqual(st, 403)

    def test_static_ui_assets_and_csp(self):
        st, hdrs, html_bytes = http_req(self.state_a.port, "GET", "/")
        self.assertEqual(st, 200)
        csp = hdrs.get("Content-Security-Policy", "")
        self.assertIn("script-src 'self'", csp)
        self.assertNotIn("'unsafe-inline'", csp.split("script-src")[1].split(";")[0])
        self.assertIn(b'<link rel="stylesheet" href="/style.css">', html_bytes)
        self.assertIn(b'<script src="/app.js"></script>', html_bytes)
        self.assertIn(b'data-mode="calculator"', html_bytes)
        self.assertIn(b'id="mode-calculator"', html_bytes)
        for field_id in (b'id="ciamount"', b'id="cirate"', b'id="ciduration"', b'id="ciunits"', b'id="cicsv"', b'id="cimilestones"'):
            self.assertIn(field_id, html_bytes)

        st_css, hdrs_css, css_bytes = http_req(self.state_a.port, "GET", "/style.css")
        self.assertEqual(st_css, 200)
        self.assertIn("text/css", hdrs_css.get("Content-Type", ""))
        self.assertIn(b"--accent:", css_bytes)

        st_js, hdrs_js, js_bytes = http_req(self.state_a.port, "GET", "/app.js")
        self.assertEqual(st_js, 200)
        self.assertIn("javascript", hdrs_js.get("Content-Type", ""))
        self.assertNotIn(b"S.settings.passcode", js_bytes)
        self.assertIn(b"renderCalculator", js_bytes)
        self.assertIn(b"ciRenderChartSvg", js_bytes)

        st_xs, _, _ = http_req(self.state_a.port, "GET", "/app.js", headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(st_xs, 403)

    def test_no_auth_open_access(self):
        # No-auth mode: UI/API should be directly usable without unlock/session.
        st, _, data = http_req(self.state_a.port, "GET", "/api/state")
        self.assertEqual(st, 200)
        state = json.loads(data)
        self.assertEqual(state["me"]["role"], "host")

        st, _, _ = http_req(self.state_a.port, "POST", "/api/settings", {"name": "open-node"})
        self.assertEqual(st, 200)
        self.assertEqual(self.state_a.name, "open-node")

    def test_dh_handshake_replay_impersonation_and_gossip(self):
        pair_key_ab = self._connect_a_to_b()
        self.assertEqual(
            self.state_a.peer_keys[self.state_b.device_id],
            self.state_b.peer_keys[self.state_a.device_id],
        )

        chat_body = {"text": "hello B", "from": "nodeA", "from_id": self.state_a.device_id}
        raw_chat = json.dumps(chat_body).encode("utf-8")
        signed_hdrs = signed_headers(pair_key_ab, self.state_a.device_id, "POST", "/chat", raw_chat)
        st, _, _ = http_req(self.state_b.port, "POST", "/chat", raw_chat, headers=signed_hdrs)
        self.assertEqual(st, 200)

        # Replay rejected
        st, _, _ = http_req(self.state_b.port, "POST", "/chat", raw_chat, headers=signed_hdrs)
        self.assertEqual(st, 403)

        # Impersonation by node C (same passcode) rejected
        forged = signed_headers(self.state_c.auth_bytes(), self.state_a.device_id, "POST", "/chat", raw_chat)
        st, _, _ = http_req(self.state_b.port, "POST", "/chat", raw_chat, headers=forged)
        self.assertEqual(st, 403)

        # Gossip XSS visibility & phone hijack rejected
        evil_gossip = {
            "from": self.state_a.device_id, "name": "nodeA", "port": self.state_a.port,
            "neighbors": [self.state_b.device_id],
            "members": {
                "victim_phone": {"name": "VictimPhone", "ip": "127.0.0.1", "port": 9999,
                                 "kind": "phone", "host": self.state_b.device_id, "ts": 9999999999}
            },
            "files": {
                "xssfile1": {
                    "name": "x.txt", "size": 5, "sha": "a" * 64,
                    "owner": self.state_a.device_id, "owner_name": "A",
                    "visibility": '"><img src=x onerror=alert(1)>',
                    "host": self.state_a.device_id,
                }
            },
            "deleted": {},
        }
        raw_gossip = json.dumps(evil_gossip).encode("utf-8")
        g_hdrs = signed_headers(pair_key_ab, self.state_a.device_id, "POST", "/gossip", raw_gossip)
        st, _, _ = http_req(self.state_b.port, "POST", "/gossip", raw_gossip, headers=g_hdrs)
        self.assertEqual(st, 200)
        self.assertNotIn("xssfile1", self.state_b.catalog)
        self.assertNotIn("victim_phone", self.state_b.known)

    def test_upload_parallel_download_and_delete_confinement(self):
        pair_key_ab = self._connect_a_to_b()

        with socket.create_connection(("127.0.0.1", self.state_a.port), timeout=5) as sock:
            sock.sendall(
                f"POST /api/upload?name=test.bin HTTP/1.1\r\nHost: 127.0.0.1:{self.state_a.port}\r\n"
                "Connection: close\r\n\r\n".encode()
            )
            self.assertIn(b"411 ", sock.recv(4096).splitlines()[0])

        payload_bytes = secrets.token_bytes(1_500_000)
        expected_sha = hashlib.sha256(payload_bytes).hexdigest()
        st, _, up_resp = http_req(self.state_a.port, "POST", "/api/upload?name=sample.bin", payload_bytes)
        self.assertEqual(st, 200)
        fid = json.loads(up_resp)["id"]
        st, _, _ = http_req(self.state_a.port, "POST", "/api/file/visibility", {"id": fid, "visibility": "public"})
        self.assertEqual(st, 200)

        head_st, head_hdrs, head_body = http_req(self.state_a.port, "HEAD", f"/api/file/stream?id={fid}")
        self.assertEqual(head_st, 200)
        self.assertEqual(head_hdrs.get("Content-Length"), str(len(payload_bytes)))
        self.assertIn("attachment; filename=", head_hdrs.get("Content-Disposition", ""))
        self.assertEqual(head_body, b"")

        stream_st, _, stream_body = http_req(self.state_a.port, "GET", f"/api/file/stream?id={fid}")
        self.assertEqual(stream_st, 200)
        self.assertEqual(stream_body, payload_bytes)

        with self.state_a.lock:
            g_payload = {
                "from": self.state_a.device_id, "name": self.state_a.name, "port": self.state_a.port,
                "neighbors": sorted(self.state_a.connections), "members": {}, "deleted": {},
                "files": {fid: self.state_a.public_record(fid, self.state_a.files[fid])},
            }
        raw_gp = json.dumps(g_payload).encode("utf-8")
        st, _, _ = http_req(
            self.state_b.port, "POST", "/gossip", raw_gp,
            headers=signed_headers(pair_key_ab, self.state_a.device_id, "POST", "/gossip", raw_gp)
        )
        self.assertEqual(st, 200)
        self.assertIn(fid, self.state_b.catalog)

        dl_dest = os.path.join(self.tmpdir, "custom_dl")
        download_file(self.state_b, fid, self.state_b.device_id, dest_dir=dl_dest, dest_name="sample.bin")
        saved_file = os.path.join(dl_dest, "sample.bin")
        self.assertTrue(os.path.isfile(saved_file))
        self.assertEqual(file_sha256(saved_file), expected_sha)
        self.assertEqual(self.state_b.download_jobs[fid]["status"], "done")
        self.assertEqual(len(self.state_b.downloads), 1)
        self.assertEqual(len(self.state_b.files), 0)

        outside_file = os.path.join(self.tmpdir, "outside.txt")
        with open(outside_file, "w", encoding="utf-8") as handle:
            handle.write("keep me")
        st, _, _ = http_req(self.state_b.port, "POST", "/api/download/delete", {
            "path": outside_file, "name": "outside.txt"
        })
        self.assertEqual(st, 400)
        self.assertTrue(os.path.isfile(outside_file))

        st, _, _ = http_req(self.state_b.port, "POST", "/api/download/delete", {
            "path": saved_file, "name": "sample.bin"
        })
        self.assertEqual(st, 200)
        self.assertFalse(os.path.exists(saved_file))

    def test_bulk_download_to_dir_and_zip(self):
        st, _, r1 = http_req(self.state_a.port, "POST", "/api/upload?name=dup.txt", b"one")
        self.assertEqual(st, 200)
        fid1 = json.loads(r1)["id"]
        st, _, r2 = http_req(self.state_a.port, "POST", "/api/upload?name=dup.txt", b"two")
        self.assertEqual(st, 200)
        fid2 = json.loads(r2)["id"]
        st, _, r3 = http_req(self.state_a.port, "POST", "/api/upload?name=note", b"text note")
        self.assertEqual(st, 200)
        fid3 = json.loads(r3)["id"]

        bulk_dir = os.path.join(self.tmpdir, "bulk_saved")
        st, _, res_raw = http_req(self.state_a.port, "POST", "/api/download/bulk", {
            "ids": [fid1, fid2, fid3],
            "dir": bulk_dir,
            "as_zip": False,
            "names": {fid3: "note.txt"},
        })
        self.assertEqual(st, 200)
        res = json.loads(res_raw)
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["saved"]), 3)
        self.assertEqual(res["failed"], [])
        saved_names = sorted(os.listdir(bulk_dir))
        self.assertEqual(saved_names, ["dup.txt", "dup_1.txt", "note.txt"])
        self.assertEqual(len(self.state_a.files), 3)  # Not duplicated back into Private

        # Also test saving a bulk ZIP directly into bulk_dir and streaming /api/files/archive
        st, _, zip_raw = http_req(self.state_a.port, "POST", "/api/download/bulk", {
            "ids": [fid1, fid2, fid3],
            "dir": bulk_dir,
            "as_zip": True,
            "zip_name": "bundle.zip",
        })
        self.assertEqual(st, 200)
        zip_res = json.loads(zip_raw)
        self.assertTrue(zip_res["ok"])
        zip_path = os.path.join(bulk_dir, "bundle.zip")
        self.assertTrue(os.path.isfile(zip_path))
        with zipfile.ZipFile(zip_path) as zf:
            self.assertEqual(sorted(zf.namelist()), ["dup.txt", "dup_2.txt", "note.txt"])

        st, hdrs, archive_bytes = http_req(self.state_a.port, "GET", f"/api/files/archive?ids={fid1},{fid3}")
        self.assertEqual(st, 200)
        self.assertIn("application/zip", hdrs.get("Content-Type", ""))
        with zipfile.ZipFile(io.BytesIO(archive_bytes)) as zf:
            self.assertEqual(sorted(zf.namelist()), ["dup.txt", "note.txt"])

        # Chosen download folder is remembered and survives AppState reload even with --downloads=data_dir
        self.assertEqual(self.state_a.downloads_dir, os.path.abspath(bulk_dir))
        reloaded = AppState(data_dir=self.state_a.data_dir, downloads_dir=self.state_a.data_dir)
        self.assertEqual(reloaded.downloads_dir, os.path.abspath(bulk_dir))

    def test_discovery_hmac(self):
        ts = "%.3f" % time.time()
        nonce = secrets.token_hex(12)
        sig = sign_discovery(
            self.state_a.auth_bytes(), self.state_a.device_id, self.state_a.name, self.state_a.port, ts, nonce
        )
        expected = sign_discovery(
            self.state_b.auth_bytes(), self.state_a.device_id, self.state_a.name, self.state_a.port, ts, nonce
        )
        self.assertTrue(hmac.compare_digest(sig, expected))

    def test_file_pin_tags_and_gossip(self):
        pair_key_ab = self._connect_a_to_b()
        st, _, r1 = http_req(self.state_a.port, "POST", "/api/upload?name=first.txt", b"first")
        self.assertEqual(st, 200)
        fid1 = json.loads(r1)["id"]
        st, _, r2 = http_req(self.state_a.port, "POST", "/api/upload?name=second.txt", b"second")
        self.assertEqual(st, 200)
        fid2 = json.loads(r2)["id"]

        # Make first.txt public, pinned, and tagged; second.txt stays unpinned.
        st, _, _ = http_req(self.state_a.port, "POST", "/api/file/visibility", {"id": fid1, "visibility": "public"})
        self.assertEqual(st, 200)
        st, _, meta_resp = http_req(self.state_a.port, "POST", "/api/file/meta", {
            "id": fid1, "pinned": True, "tags": ["#receipt", "Work", "work", ""],
        })
        self.assertEqual(st, 200)
        meta_json = json.loads(meta_resp)
        self.assertTrue(meta_json["pinned"])
        self.assertEqual(meta_json["tags"], ["receipt", "Work"])

        snap_a = self.state_a.snapshot(self.state_a.device_id, "host")
        self.assertEqual(snap_a["my_files"][0]["id"], fid1)
        self.assertTrue(snap_a["my_files"][0]["pinned"])
        self.assertEqual(snap_a["my_files"][0]["tags"], ["receipt", "Work"])

        # Gossip to node B propagates pinned + tags.
        with self.state_a.lock:
            g_payload = {
                "from": self.state_a.device_id, "name": self.state_a.name, "port": self.state_a.port,
                "neighbors": sorted(self.state_a.connections), "members": {}, "deleted": {},
                "files": {fid1: self.state_a.public_record(fid1, self.state_a.files[fid1])},
            }
        raw_gp = json.dumps(g_payload).encode("utf-8")
        st, _, _ = http_req(
            self.state_b.port, "POST", "/gossip", raw_gp,
            headers=signed_headers(pair_key_ab, self.state_a.device_id, "POST", "/gossip", raw_gp),
        )
        self.assertEqual(st, 200)
        snap_b = self.state_b.snapshot(self.state_b.device_id, "host")
        self.assertEqual(snap_b["network_files"][0]["id"], fid1)
        self.assertTrue(snap_b["network_files"][0]["pinned"])
        self.assertEqual(snap_b["network_files"][0]["tags"], ["receipt", "Work"])

        # Receiver can also override pin/tags locally on visible received files; non-visible rejected.
        st, _, _ = http_req(self.state_b.port, "POST", "/api/file/meta", {
            "id": fid1, "pinned": False, "tags": ["archived"],
        })
        self.assertEqual(st, 200)
        snap_b2 = self.state_b.snapshot(self.state_b.device_id, "host")
        self.assertFalse(snap_b2["network_files"][0]["pinned"])
        self.assertEqual(snap_b2["network_files"][0]["tags"], ["archived"])

        st, _, _ = http_req(self.state_b.port, "POST", "/api/file/meta", {"id": fid2, "pinned": True})
        self.assertEqual(st, 403)


class TestPortalAndPackaging(unittest.TestCase):
    def test_packager_builds_all_os_artifacts(self):
        packager = PortalPackager()
        origin = "http://127.0.0.1:4444"
        pkgs = packager.list_packages(origin)
        oses = {p["os"] for p in pkgs}
        self.assertEqual(oses, {"windows", "linux", "macos", "android", "python"})

        # Verify wheel contents
        whl_data, _, _ = packager.get_artifact("lanx-3.0.0-py3-none-any.whl", origin)
        with zipfile.ZipFile(io.BytesIO(whl_data)) as zf:
            names = set(zf.namelist())
            self.assertIn("lanx_core/__init__.py", names)
            self.assertIn("lanx_core/ui/index.html", names)
            self.assertIn("lanx-3.0.0.dist-info/RECORD", names)

        # Verify Windows zip contents
        win_data, _, _ = packager.get_artifact("lanx-windows.zip", origin)
        with zipfile.ZipFile(io.BytesIO(win_data)) as zf:
            names = set(zf.namelist())
            self.assertIn("Run-LanX.bat", names)
            self.assertIn("Install-LanX.ps1", names)
            self.assertIn("lanx_core/ui/app.js", names)

        # Verify Debian .deb ar header, md5sums, directories, and dpkg-deb if present
        deb_data, _, _ = packager.get_artifact("lanx_3.0.0_all.deb", origin)
        self.assertTrue(deb_data.startswith(b"!<arch>\ndebian-binary"))
        self.assertIn(b"control.tar.gz", deb_data)
        self.assertIn(b"data.tar.gz", deb_data)
        if shutil.which("dpkg-deb"):
            with tempfile.TemporaryDirectory() as tmpdir:
                deb_path = os.path.join(tmpdir, "lanx_3.0.0_all.deb")
                with open(deb_path, "wb") as handle:
                    handle.write(deb_data)
                ctrl_dir = os.path.join(tmpdir, "ctrl")
                ext_dir = os.path.join(tmpdir, "ext")
                os.makedirs(ctrl_dir)
                os.makedirs(ext_dir)
                subprocess.run(["dpkg-deb", "-e", deb_path, ctrl_dir], check=True)
                subprocess.run(["dpkg-deb", "-x", deb_path, ext_dir], check=True)
                self.assertTrue(os.path.isfile(os.path.join(ctrl_dir, "md5sums")))
                self.assertTrue(os.path.isfile(os.path.join(ext_dir, "usr/bin/lanx")))
                self.assertTrue(os.path.isfile(os.path.join(ext_dir, "usr/lib/lanx/lanx.py")))

        # Verify single-file executable zipapp runs cleanly
        pyz_data, _, _ = packager.get_artifact("lanx.pyz", origin)
        with tempfile.TemporaryDirectory() as tmpdir:
            pyz_path = os.path.join(tmpdir, "lanx.pyz")
            with open(pyz_path, "wb") as handle:
                handle.write(pyz_data)
            os.chmod(pyz_path, 0o755)
            res = subprocess.run([pyz_path, "--help"], capture_output=True, text=True, check=True)
            self.assertIn("--portal-port", res.stdout)

    def test_portal_server_routes_and_isolation(self):
        srv, port, used_fallback = start_portal_server("127.0.0.1", "TestHost", 8321, 18322)
        self.assertIsNotNone(srv)
        self.assertEqual(port, 18322)
        self.assertFalse(used_fallback)
        t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        t.start()
        try:
            # Host header & cross-site checks
            st, _, _ = http_req(port, "GET", "/", headers={"Host": f"evil.com:{port}"})
            self.assertEqual(st, 403)
            st, _, _ = http_req(port, "GET", "/", headers={"Sec-Fetch-Site": "cross-site"})
            self.assertEqual(st, 403)

            # Portal HTML, CSS, JS, and API
            st, hdrs, html = http_req(port, "GET", "/")
            self.assertEqual(st, 200)
            self.assertIn("script-src 'self'", hdrs.get("Content-Security-Policy", ""))
            self.assertIn(b"/portal.js", html)

            st, _, js = http_req(port, "GET", "/portal.js")
            self.assertEqual(st, 200)
            self.assertIn(b"/api/packages", js)

            st, _, pkg_json = http_req(port, "GET", "/api/packages")
            self.assertEqual(st, 200)
            meta = json.loads(pkg_json)
            self.assertGreaterEqual(len(meta["packages"]), 10)

            # Download Debian package & PowerShell script
            st, dl_hdrs, deb = http_req(port, "GET", "/download/lanx_3.0.0_all.deb")
            self.assertEqual(st, 200)
            self.assertIn("attachment; filename=", dl_hdrs.get("Content-Disposition", ""))
            self.assertTrue(deb.startswith(b"!<arch>\n"))

            st, _, ps1 = http_req(port, "GET", "/download/install-lanx.ps1")
            self.assertEqual(st, 200)
            self.assertIn(b"Invoke-WebRequest", ps1)

            # Verify Android APK matches releases/lanx-android.apk on disk
            st, apk_hdrs, apk_bytes = http_req(port, "GET", "/download/lanx-android.apk")
            self.assertEqual(st, 200)
            self.assertIn("android.package-archive", apk_hdrs.get("Content-Type", ""))
            apk_disk = os.path.join(os.path.dirname(os.path.dirname(__file__)), "releases", "lanx-android.apk")
            with open(apk_disk, "rb") as handle:
                self.assertEqual(apk_bytes, handle.read())
            with zipfile.ZipFile(io.BytesIO(apk_bytes)) as zf:
                apk_names = set(zf.namelist())
                self.assertIn("AndroidManifest.xml", apk_names)
                self.assertIn("classes.dex", apk_names)

            # Verify EVERY listed package supports HEAD + GET with matching size & SHA-256
            for pkg in meta["packages"]:
                url_path = pkg["url"]
                h_st, h_hdrs, h_body = http_req(port, "HEAD", url_path)
                self.assertEqual(h_st, 200, url_path)
                self.assertEqual(h_hdrs.get("Content-Length"), str(pkg["size"]), url_path)
                self.assertIn("attachment; filename=", h_hdrs.get("Content-Disposition", ""), url_path)
                self.assertEqual(h_body, b"", url_path)

                g_st, _, g_body = http_req(port, "GET", url_path)
                self.assertEqual(g_st, 200, url_path)
                self.assertEqual(len(g_body), pkg["size"], url_path)
                self.assertEqual(hashlib.sha256(g_body).hexdigest(), pkg["sha256"], url_path)

            # Isolation: main UI/admin endpoints must NOT exist on portal port
            st, _, _ = http_req(port, "GET", "/api/state")
            self.assertEqual(st, 404)
            st, _, _ = http_req(port, "GET", "/api/fs/list")
            self.assertEqual(st, 404)

            # Fallback when fixed portal port is already taken
            srv2, fb_port, fb_used = start_portal_server("127.0.0.1", "TestHost2", 8321, 18322)
            self.assertIsNotNone(srv2)
            self.assertTrue(fb_used)
            self.assertNotEqual(fb_port, 18322)
            t2 = threading.Thread(target=srv2.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            t2.start()
            try:
                st2, _, _ = http_req(fb_port, "GET", "/api/packages")
                self.assertEqual(st2, 200)
            finally:
                srv2.shutdown()
                srv2.server_close()
        finally:
            srv.shutdown()
            srv.server_close()


class TestLinkDownloader(unittest.TestCase):
    def test_capabilities_shape(self):
        cap = downloader.capabilities()
        for key in ("yt_dlp", "ffmpeg", "ready", "hint"):
            self.assertIn(key, cap)
        self.assertIsInstance(cap["ready"], bool)

    def test_safe_url_rejects_non_http_and_private_targets(self):
        for bad in ("", "not-a-url", "file:///etc/passwd", "ftp://example.com/x",
                    "http://127.0.0.1:8321/", "http://localhost/",
                    "http://192.168.1.5/", "http://[::1]/"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                downloader.safe_url(bad)

    def test_format_args_produce_requested_containers(self):
        mp3 = downloader._format_args("mp3")
        self.assertIn("mp3", mp3)
        self.assertTrue(any("bestaudio" in arg for arg in mp3))
        self.assertIn("mp4", downloader._format_args("mp4"))
        self.assertIn("mkv", downloader._format_args("mkv"))
        with self.assertRaises(ValueError):
            downloader._format_args("avi")

    def test_quality_selection(self):
        self.assertIn("height<=720", " ".join(downloader._format_args("mp4", "720")))
        self.assertIn("height<=144", " ".join(downloader._format_args("mkv", "144")))
        self.assertIn("320K", downloader._format_args("mp3", "320"))
        mp3_best = downloader._format_args("mp3", "best")
        self.assertEqual(mp3_best[mp3_best.index("--audio-quality") + 1], "0")
        self.assertEqual(downloader.normalize_quality("mp4", "720p"), "720")
        self.assertEqual(downloader.normalize_quality("mp3", "128"), "128")
        for fmt, quality in (("mp4", "9999"), ("mp3", "720"), ("mp4", "128"),
                             ("mp3", "best;rm -rf /")):
            with self.subTest(fmt=fmt, quality=quality), self.assertRaises(ValueError):
                downloader.normalize_quality(fmt, quality)
        self.assertEqual(
            downloader._qualities_from_formats(
                [{"height": 360}, {"height": 720}, {"height": 720}, {"height": None}]),
            [360, 720])

    def test_downloader_status_snapshot_and_routes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            state, server = start_test_node(tmpdir, "dlNode")
            try:
                snap = state.snapshot(state.device_id, "host")
                self.assertIn("downloader", snap)
                self.assertIn("capabilities", snap["downloader"])
                self.assertIn("jobs", snap["downloader"])

                st, _, body = http_req(state.port, "GET", "/api/downloader/status")
                self.assertEqual(st, 200)
                data = json.loads(body)
                self.assertTrue(data["ok"])
                self.assertIn("capabilities", data)

                for path, payload in (
                    ("/api/downloader/probe", {"url": "http://127.0.0.1/"}),
                    ("/api/downloader/start", {"url": "http://127.0.0.1/", "format": "mp4"}),
                    ("/api/downloader/start", {"url": "https://example.com/", "format": "avi"}),
                ):
                    st, _, _ = http_req(state.port, "POST", path, payload)
                    self.assertEqual(st, 400, path)

                st, _, _ = http_req(state.port, "POST", "/api/downloader/clear", {})
                self.assertEqual(st, 200)

                st, _, body = http_req(
                    state.port, "GET",
                    "/api/downloader/thumbnail?url=" + urllib.parse.quote("http://127.0.0.1/"))
                self.assertEqual(st, 400)
                st, _, body = http_req(state.port, "POST", "/api/downloader/history/clear", {})
                self.assertEqual(st, 200)
                self.assertTrue(json.loads(body)["ok"])
            finally:
                server.shutdown()
                server.server_close()

    def test_probe_returns_details_for_history_cards(self):
        url = "https://www.youtube.com/watch?v=abc123"
        meta = {
            "title": "A clip", "description": "Line one\nLine two",
            "channel": "Example channel", "duration": 100,
            "thumbnail": "https://i.ytimg.com/vi/abc123/hqdefault.jpg",
            "extractor_key": "Youtube", "webpage_url": url,
            "formats": [
                {"vcodec": "none", "acodec": "mp4a.40.2", "ext": "m4a", "filesize": 1_600_000},
                {"height": 360, "vcodec": "avc1", "acodec": "mp4a", "ext": "mp4", "filesize": 5_000_000},
                {"height": 720, "vcodec": "avc1", "acodec": "none", "ext": "mp4", "filesize": 12_000_000},
            ],
        }
        with mock.patch.object(downloader, "safe_url", return_value=url), \
             mock.patch.object(downloader, "_tool_command", return_value=["yt-dlp"]), \
             mock.patch.object(downloader.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0, stdout=json.dumps(meta), stderr="")
            info = downloader.probe(url)
        self.assertEqual(info["title"], "A clip")
        self.assertEqual(info["description"], "Line one\nLine two")
        self.assertEqual(info["channel"], "Example channel")
        self.assertEqual(info["source"], "YouTube")
        self.assertEqual(info["thumbnail"], meta["thumbnail"])
        self.assertEqual(info["qualities"], [360, 720])
        self.assertEqual(info["sizes"]["mp4"]["360"], 5_000_000)
        self.assertEqual(info["sizes"]["mp4"]["720"], 13_600_000)
        self.assertEqual(info["sizes"]["mp4"]["best"], 13_600_000)
        self.assertEqual(info["sizes"]["mp3"]["128"], 128 * 125 * 100)
        self.assertEqual(info["sizes"]["mp3"]["320"], 320 * 125 * 100)
        self.assertGreater(info["sizes"]["mp3"]["best"], 0)

        fallback_sizes = downloader._estimate_quality_sizes({
            "duration": 100,
            "formats": [{"height": 720}],
        })
        self.assertGreater(fallback_sizes["mp4"]["720"], 0)
        self.assertEqual(fallback_sizes["mp4"]["best"], fallback_sizes["mp4"]["720"])

    def test_downloader_history_persists_and_clears(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            state, server = start_test_node(tmpdir, "dlHistory")
            try:
                job = {
                    "id": "job-1", "title": "A clip", "description": "desc",
                    "thumbnail": "https://example.com/t.jpg", "source": "YouTube",
                    "channel": "Channel", "duration": 93,
                    "webpage_url": "https://example.com/watch", "url": "https://example.com/watch",
                    "format": "mp3", "quality": "best", "status": "done",
                    "name": "A clip.mp3", "path": "/tmp/A clip.mp3",
                    "size": 1234, "error": "", "started": 100, "finished": 200,
                }
                with mock.patch.object(downloader, "_LOCK", threading.Lock()):
                    downloader._record_history(state, job)
                self.assertEqual(len(state.downloader_history), 1)
                self.assertEqual(state.downloader_history[0]["source"], "YouTube")
                snap = state.snapshot(state.device_id, "host")
                self.assertEqual(snap["downloader"]["history"][0]["title"], "A clip")
                reloaded = AppState(data_dir=state.data_dir)
                self.assertEqual(reloaded.downloader_history[0]["id"], "job-1")

                st, _, body = http_req(state.port, "POST", "/api/downloader/history/clear", {})
                self.assertEqual(st, 200)
                self.assertEqual(state.downloader_history, [])
            finally:
                server.shutdown()
                server.server_close()

    def test_downloader_file_route_and_info_json_enrichment(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            state, server = start_test_node(tmpdir, "dlFile")
            try:
                media_path = os.path.join(state.downloads_dir, "clip.mp4")
                os.makedirs(state.downloads_dir, exist_ok=True)
                with open(media_path, "wb") as fh:
                    fh.write(b"MP4DATA")
                job = {
                    "id": "job-dl-1", "title": "watch", "description": "",
                    "thumbnail": "", "source": "Web link", "channel": "",
                    "duration": None, "webpage_url": "https://www.youtube.com/watch?v=1",
                    "url": "https://www.youtube.com/watch?v=1", "format": "mp4",
                    "quality": "720", "status": "done", "name": "clip.mp4",
                    "path": media_path, "size": 7, "error": "",
                    "started": 100, "finished": 200, "extractor": "",
                    "_auto_title": True,
                }
                with tempfile.TemporaryDirectory() as info_dir:
                    with open(os.path.join(info_dir, "video.info.json"), "w", encoding="utf-8") as fh:
                        json.dump({
                            "title": "Real Video Title",
                            "description": "Full description",
                            "thumbnail": "https://i.ytimg.com/vi/1/hqdefault.jpg",
                            "channel": "Real Channel",
                            "duration": 42,
                            "extractor_key": "Youtube",
                            "webpage_url": "https://www.youtube.com/watch?v=1",
                        }, fh)
                    downloader._apply_info_json(job, info_dir)
                self.assertEqual(job["title"], "Real Video Title")
                self.assertEqual(job["description"], "Full description")
                self.assertEqual(job["source"], "YouTube")
                self.assertEqual(job["channel"], "Real Channel")
                self.assertEqual(job["duration"], 42)

                with mock.patch.object(downloader, "_LOCK", threading.Lock()):
                    downloader._record_history(state, job)

                st, hdrs, body = http_req(state.port, "GET", "/api/downloader/file?id=job-dl-1")
                self.assertEqual(st, 200)
                self.assertEqual(body, b"MP4DATA")
                self.assertIn("attachment", hdrs.get("Content-Disposition", ""))

                st, hdrs, body = http_req(state.port, "GET", "/api/downloader/file?id=job-dl-1&inline=1")
                self.assertEqual(st, 200)
                self.assertEqual(body, b"MP4DATA")
                self.assertIn("inline", hdrs.get("Content-Disposition", ""))
                self.assertEqual(hdrs.get("Content-Type"), "video/mp4")

                st, _, _ = http_req(state.port, "GET", "/api/downloader/file?id=missing")
                self.assertEqual(st, 404)

                st, _, body = http_req(state.port, "POST", "/api/downloader/history/record", {
                    "kind": "thumbnail",
                    "url": "https://www.youtube.com/watch?v=1",
                    "title": "Sample Video",
                    "thumbnail": "https://i.ytimg.com/vi/1/hqdefault.jpg",
                    "source": "YouTube",
                })
                self.assertEqual(st, 200)
                self.assertEqual(json.loads(body)["entry"]["format"], "thumbnail")

                st, _, body = http_req(state.port, "POST", "/api/downloader/history/record", {
                    "kind": "description",
                    "url": "https://www.youtube.com/watch?v=1",
                    "title": "Sample Video",
                    "description": "Hello world",
                })
                self.assertEqual(st, 200)
                self.assertEqual(json.loads(body)["entry"]["format"], "description")

                st, _, _ = http_req(state.port, "POST", "/api/downloader/history/record", {
                    "kind": "thumbnail",
                    "thumbnail": "http://127.0.0.1/secret.jpg",
                })
                self.assertEqual(st, 400)
            finally:
                server.shutdown()
                server.server_close()


class TestAutostart(unittest.TestCase):
    def test_autostart_toggle_and_routes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            xdg_dir = os.path.join(tmpdir, "xdg")
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": xdg_dir}):
                state, server = start_test_node(tmpdir, "autoNode")
                try:
                    st, _, body = http_req(state.port, "GET", "/api/autostart/status")
                    self.assertEqual(st, 200)
                    data = json.loads(body)
                    self.assertTrue(data["ok"])
                    self.assertTrue(data["supported"])
                    self.assertFalse(data["enabled"])

                    st, _, body = http_req(state.port, "POST", "/api/autostart", {"enabled": True})
                    self.assertEqual(st, 200)
                    res = json.loads(body)
                    self.assertTrue(res["ok"])
                    self.assertTrue(res["enabled"])
                    self.assertTrue(os.path.isfile(res["path"]))
                    self.assertTrue(autostart.is_enabled())

                    st, _, body = http_req(state.port, "GET", "/api/autostart/status")
                    self.assertEqual(st, 200)
                    self.assertTrue(json.loads(body)["enabled"])

                    st, _, body = http_req(state.port, "POST", "/api/autostart", {"enabled": False})
                    self.assertEqual(st, 200)
                    self.assertFalse(json.loads(body)["enabled"])
                    self.assertFalse(os.path.exists(res["path"]))
                    self.assertFalse(autostart.is_enabled())
                finally:
                    server.shutdown()
                    server.server_close()


if __name__ == "__main__":
    unittest.main()
