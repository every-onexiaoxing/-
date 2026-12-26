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


class ConsolePanelTest(unittest.TestCase):
    def _feed(self, answers):
        it = iter(answers)
        return lambda prompt="": next(it)

    def test_ask_time_retries_until_valid(self):
        import app as A
        from unittest import mock
        with mock.patch("builtins.input", self._feed(["25:99", "8:5"])):
            self.assertEqual(A.ask_time("上班", "08:30"), "08:05")

    def test_ask_days_validates_range(self):
        import app as A
        from unittest import mock
        with mock.patch("builtins.input", self._feed(["1,9", "1,2,3,4,5"])):
            self.assertEqual(A.ask_days([1]), [1, 2, 3, 4, 5])

    def test_ask_int_validates(self):
        import app as A
        from unittest import mock
        with mock.patch("builtins.input", self._feed(["abc", "999", "5"])):
            self.assertEqual(A.ask_int("浮动", 5, 0, 120), 5)

    def test_mask_phone(self):
        import app as A
        self.assertEqual(A.mask_phone("138" + "00000001"), "138****0001")
        self.assertEqual(A.mask_phone(""), "-")

    def test_print_menu_groups_and_diag(self):
        import app as A
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            A.print_menu({"users": [], "ai": {}})
        text = buf.getvalue()
        for needle in ("账号与数据", "打卡", "报告", "系统", "13", "自检诊断", "退出"):
            self.assertIn(needle, text)

    def test_cleanup_cancel_keeps_files(self):
        import app as A
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            old = A.BASE
            A.BASE = d
            try:
                path = os.path.join(d, "state.json")
                with open(path, "w", encoding="utf-8") as f:
                    f.write("{}")
                with mock.patch("builtins.input", return_value="n"):
                    A.cleanup(ask_confirm=True)
                self.assertTrue(os.path.exists(path))
            finally:
                A.BASE = old


class AutomationTest(unittest.TestCase):
    def test_window_from_days(self):
        import app as A
        import datetime
        c = {}
        auto = A.set_automation(c, 30, today=datetime.date(2026, 12, 27))
        self.assertEqual(auto["start_date"], "2026-12-27")
        self.assertEqual(auto["end_date"], "2027-01-25")
        self.assertTrue(A.automation_active(auto, datetime.date(2027, 1, 25)))
        self.assertFalse(A.automation_active(auto, datetime.date(2027, 1, 26)))

    def test_report_due_weekly_and_monthly(self):
        import app as A
        import datetime
        auto = dict(A.AUTO_TPL, enable=True, daily_report=False,
                    weekly_report=True, monthly_report=True,
                    report_time="18:30", weekly_day=5)
        friday = datetime.datetime(2026, 12, 25, 19, 0)  # Friday
        self.assertEqual([t for t, _ in A.report_due(auto, friday)], ["week"])
        before = datetime.datetime(2026, 12, 25, 18, 0)
        self.assertEqual(A.report_due(auto, before), [])
        month_end = datetime.datetime(2026, 12, 31, 19, 0)
        self.assertIn("month", [t for t, _ in A.report_due(auto, month_end)])

    def test_submit_once_per_period(self):
        import app as A
        import datetime
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            old = A.AUTO_STATE_PATH
            A.AUTO_STATE_PATH = os.path.join(d, "automation_state.json")
            try:
                auto = dict(A.AUTO_TPL, enable=True, weekly_report=True,
                            monthly_report=False, daily_report=False,
                            report_time="18:30", weekly_day=5)
                user = {"name": "u1", "phone": "138" + "00000001"}
                now = datetime.datetime(2026, 12, 25, 19, 0)
                with mock.patch.object(A.M, "session", return_value={"token": "t", "userId": 1}), \
                     mock.patch.object(A.M, "ensure_plan", return_value="p"), \
                     mock.patch.object(A.M, "do_paper", return_value=True) as submit:
                    self.assertEqual(A.submit_auto_reports([user], auto, now), 1)
                    self.assertEqual(A.submit_auto_reports([user], auto, now), 0)
                    self.assertEqual(submit.call_count, 1)
            finally:
                A.AUTO_STATE_PATH = old

    def test_validate_automation(self):
        import web_server as W
        ok = W.validate_automation({"enable": True, "days": 30, "punch_in": True,
                                    "report_time": "18:30", "weekly_day": 5})
        self.assertEqual(ok[1], 30)
        for bad in ({"enable": True, "days": 0, "punch_in": True},
                    {"enable": True, "days": 30},
                    {"enable": True, "days": 30, "punch_in": True,
                     "report_time": "99:99"},
                    {"enable": True, "days": 30, "punch_in": True,
                     "weekly_day": 8}):
            with self.assertRaises(ValueError):
                W.validate_automation(bad)


class AutomationSubmitTest(unittest.TestCase):
    def test_web_submit_saves_and_starts_worker(self):
        import app as A
        import web_server as W
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            old = A.CFG_PATH
            A.CFG_PATH = os.path.join(d, "config.json")
            try:
                with open(A.CFG_PATH, "w", encoding="utf-8") as f:
                    json.dump({"users": [], "ai": {}}, f)
                with mock.patch.object(W, "ensure_automation_worker",
                                       return_value=True) as start:
                    r = W.automation_save({
                        "enable": True, "days": 30, "punch_in": True,
                        "punch_out": True, "weekly_report": True,
                        "monthly_report": True, "report_time": "18:30",
                        "weekly_day": 5})
                self.assertTrue(r["ok"])
                self.assertTrue(r["worker_started"])
                start.assert_called_once()
                saved = json.load(open(A.CFG_PATH, encoding="utf-8"))
                self.assertTrue(saved["automation"]["enable"])
                self.assertEqual(saved["automation"]["days"], 30)
            finally:
                A.CFG_PATH = old
