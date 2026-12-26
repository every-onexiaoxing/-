#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import http.client
import json
import os
import stat
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mgd_auto as M
import pii_scan
import web_server as W


class AtomicWriteTest(unittest.TestCase):
    def test_atomic_write_json_roundtrip_and_permissions(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "sub", "config.json")
            M.atomic_write_json(path, {"a": "中文"})
            with open(path, encoding="utf-8") as f:
                self.assertEqual(json.load(f), {"a": "中文"})
            if os.name != "nt":
                self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
            leftovers = [n for n in os.listdir(os.path.dirname(path))
                         if n.startswith(".tmp-")]
            self.assertEqual(leftovers, [])


class SessionBindingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = M.STATE_PATH
        M.STATE_PATH = os.path.join(self.tmp.name, "state.json")

    def tearDown(self):
        M.STATE_PATH = self.old
        self.tmp.cleanup()

    def test_session_is_bound_to_phone_not_alias(self):
        user = {"name": "user1", "phone": "test-phone-a"}
        M.sess_set(user, {"token": "t", "userId": 1})
        self.assertIsNotNone(M.sess_get(user))
        changed = {"name": "user1", "phone": "test-phone-b"}
        self.assertIsNone(M.sess_get(changed))

    def test_legacy_alias_session_is_not_reused(self):
        M.save_state({"sessions": {"user1": {"token": "old", "userId": 1}},
                      "cooldown": {}, "plan": {}})
        self.assertIsNone(M.sess_get({"name": "user1", "phone": "test-phone-a"}))

    def test_clear_session(self):
        user = {"name": "user1", "phone": "test-phone-a"}
        M.sess_set(user, {"token": "t", "userId": 1})
        M.clear_session(user)
        self.assertIsNone(M.sess_get(user))


class DaemonLockTest(unittest.TestCase):
    def test_second_instance_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            old = M.DAEMON_LOCK_PATH
            M.DAEMON_LOCK_PATH = os.path.join(d, "daemon.lock")
            try:
                self.assertTrue(M._acquire_daemon_lock())
                # Simulate another process by dropping our handle bookkeeping:
                # a fresh open+flock must fail while the lock is held.
                import fcntl
                fh = open(M.DAEMON_LOCK_PATH, "a+")
                try:
                    with self.assertRaises(OSError):
                        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                finally:
                    fh.close()
            finally:
                M._release_daemon_lock()
                M.DAEMON_LOCK_PATH = old


class PiiScanTest(unittest.TestCase):
    def test_no_baked_in_denylist(self):
        self.assertFalse(hasattr(pii_scan, "DENY_B64"))

    def test_hits_are_masked(self):
        fake = "138" + "00000001"  # built dynamically so this file stays clean
        hits = pii_scan.scan_text("x.txt", "phone %s end" % fake)
        self.assertTrue(hits)
        self.assertNotIn(fake, str(hits))


class WebAuthHelpersTest(unittest.TestCase):
    def test_host_validation(self):
        self.assertTrue(W.valid_host_header("127.0.0.1:8765", "127.0.0.1", 8765))
        self.assertTrue(W.valid_host_header("localhost:8765", "127.0.0.1", 8765))
        self.assertFalse(W.valid_host_header("evil.example:8765", "127.0.0.1", 8765))
        self.assertFalse(W.valid_host_header("127.0.0.1:9999", "127.0.0.1", 8765))

    def test_origin_validation(self):
        self.assertTrue(W.valid_origin(None, "127.0.0.1:8765"))
        self.assertTrue(W.valid_origin("http://127.0.0.1:8765", "127.0.0.1:8765"))
        self.assertFalse(W.valid_origin("http://evil.example", "127.0.0.1:8765"))

    def test_page_has_no_inner_html(self):
        self.assertNotIn("innerHTML", W.PAGE)

    def test_non_loopback_requires_token(self):
        old = os.environ.pop("GXY_WEB_TOKEN", None)
        try:
            with self.assertRaises(ValueError):
                W.make_server("0.0.0.0", 0)
        finally:
            if old is not None:
                os.environ["GXY_WEB_TOKEN"] = old


class WebServerIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_cfg = W.A.CFG_PATH
        self.old_base = W.A.BASE
        self.old_state = M.STATE_PATH
        W.A.BASE = self.tmp.name
        W.A.CFG_PATH = os.path.join(self.tmp.name, "config.json")
        M.STATE_PATH = os.path.join(self.tmp.name, "state.json")
        with open(W.A.CFG_PATH, "w", encoding="utf-8") as f:
            json.dump({"users": [], "ai": {}}, f)
        self.httpd, self.token = W.make_server("127.0.0.1", 0, token="test-token")
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        W.A.CFG_PATH = self.old_cfg
        W.A.BASE = self.old_base
        M.STATE_PATH = self.old_state
        self.tmp.cleanup()

    def req(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        return resp.status, dict(resp.getheaders()), data

    def test_auth_flow_and_csrf_guards(self):
        status, _, _ = self.req("GET", "/")
        self.assertEqual(status, 401)

        status, _, _ = self.req("GET", "/api/overview")
        self.assertEqual(status, 401)

        status, headers, _ = self.req("GET", "/?token=" + self.token)
        self.assertEqual(status, 302)
        cookie = headers.get("Set-Cookie", "").split(";")[0]
        self.assertIn("gxy_token=", cookie)

        status, _, data = self.req("GET", "/api/overview",
                                   headers={"Cookie": cookie})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(data)["ok"])

        # POST without the custom header is refused (CSRF guard)
        status, _, _ = self.req(
            "POST", "/api/user/delete", body=b'{"name":"nobody"}',
            headers={"Cookie": cookie, "Content-Type": "application/json"})
        self.assertEqual(status, 403)

        # Cross-origin POST is refused even with the header
        status, _, _ = self.req(
            "POST", "/api/user/delete", body=b'{"name":"nobody"}',
            headers={"Cookie": cookie, "Content-Type": "application/json",
                     "X-GXY-Request": "1", "Origin": "http://evil.example"})
        self.assertEqual(status, 403)

        # Legitimate same-origin POST works
        status, _, data = self.req(
            "POST", "/api/user/delete", body=b'{"name":"nobody"}',
            headers={"Cookie": cookie, "Content-Type": "application/json",
                     "X-GXY-Request": "1",
                     "Origin": "http://127.0.0.1:%d" % self.port})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(data)["ok"])

        # Oversized body is refused before parsing
        status, _, _ = self.req(
            "POST", "/api/user/delete",
            body=b"x" * (W.MAX_BODY_BYTES + 1),
            headers={"Cookie": cookie, "Content-Type": "application/json",
                     "X-GXY-Request": "1"})
        self.assertEqual(status, 413)


if __name__ == "__main__":
    unittest.main()
