#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse, json, os, sys, time, base64, random, re, datetime, tempfile

import gxy_v6 as G


USERS = [
    {
        "name": "user1",
        "enabled": False,
        "phone": "",
        "password": "",
        "rolekey": "student",
        "planId": "",
        "location": {
            "address": "",
            "latitude": "",
            "longitude": "",
            "province": "",
            "city": "",
            "lastDetailAddress": "",
        },
        "schedule": {
            "in_time": "08:30",
            "out_time": "17:30",
            "days": [1, 2, 3, 4, 5, 6, 7],
            "enable_in": True,
            "enable_out": True,
            "in_jitter_min": 5,
            "out_jitter_min": 5,
            "catch_up_min": 180,
        },
        "captcha": {"enable": True, "max_try": 2, "min_score": 0.42},
        "report": {
            "style": "template",
            "min_len": 300,
            "llm": {"url": "", "key": "", "model": "gpt-4o-mini"},
        },
    },
]

STATE_PATH = "state.json"
LOG_PATH = "mgd_auto.log"
DAEMON_LOCK_PATH = "daemon.lock"
COOLDOWN_SEC = 900
_daemon_lock_fh = None


def _chmod_private(path):
    try:
        os.chmod(path, 0o600)
    except Exception:
        pass


def atomic_write_json(path, obj):
    """Write JSON atomically with owner-only permissions where supported."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        _chmod_private(tmp)
        os.replace(tmp, path)
        _chmod_private(path)
    finally:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass


def state_key(u):
    """Bind cached state to the account identity, not the editable alias."""
    phone = str((u or {}).get("phone") or "").strip()
    if phone:
        return "phone:" + phone
    return "name:" + str((u or {}).get("name") or "")


def load_state():
    if not os.path.exists(STATE_PATH):
        return {"sessions": {}, "cooldown": {}, "plan": {}}
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("state is not an object")
        data.setdefault("sessions", {})
        data.setdefault("cooldown", {})
        data.setdefault("plan", {})
        return data
    except Exception:
        return {"sessions": {}, "cooldown": {}, "plan": {}}


def save_state(st):
    atomic_write_json(STATE_PATH, st)


def log(msg, who=""):
    line = "[%s]%s %s" % (time.strftime("%m-%d %H:%M:%S"),
                          (" [" + who + "]") if who else "", msg)
    print(line)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(line + "\n")
    _chmod_private(LOG_PATH)


def users(only=None):
    sel = [json.loads(json.dumps(u)) for u in USERS]
    for u in sel:
        u.setdefault("enabled", True)
        u.setdefault("rolekey", "student")
        u.setdefault("planId", "")
        u.setdefault("schedule", {})
        u.setdefault("captcha", {"enable": True, "max_try": 2, "min_score": 0.42})
        u.setdefault("report", {"style": "template", "min_len": 300, "llm": {}})
        u.setdefault("location", {})
    if only:
        keys = [x.strip() for x in str(only).split(",") if x.strip()]
        out = []
        for k in keys:
            hit = [u for u in sel if k in (str(u["name"]), str(u["phone"]))]
            if not hit:
                log("--user %s matched nothing" % k)
            out.extend(hit)
        sel = out
    return [u for u in sel if u.get("enabled")]


def sess_get(u):
    st = load_state().get("sessions", {}).get(state_key(u))
    if not st:
        return None
    phone = str(u.get("phone") or "").strip()
    if phone and str(st.get("_phone") or "") != phone:
        return None
    if st.get("expiredTime") and st["expiredTime"] / 1000 < time.time() + 300:
        return None
    return st


def sess_set(u, s):
    st = load_state()
    saved = dict(s)
    saved["_phone"] = str(u.get("phone") or "").strip()
    saved["_name"] = u.get("name")
    st.setdefault("sessions", {})[state_key(u)] = saved
    save_state(st)


def clear_session(u):
    st = load_state()
    sessions = st.setdefault("sessions", {})
    if sessions.pop(state_key(u), None) is not None:
        save_state(st)


def plan_get(u):
    if u.get("planId"):
        return u["planId"]
    return load_state().get("plan", {}).get(state_key(u), "")


def plan_set(u, pid):
    st = load_state()
    st.setdefault("plan", {})[state_key(u)] = pid
    save_state(st)


def cooldown_left(u):
    ts = load_state().get("cooldown", {}).get(state_key(u))
    if not ts:
        return 0
    return max(0, int(ts + COOLDOWN_SEC - time.time()))


def set_cooldown(u):
    st = load_state()
    st.setdefault("cooldown", {})[state_key(u)] = int(time.time())
    save_state(st)


def do_login(u):
    log("logging in (slider included) ...", u["name"])
    t0 = time.time()
    s = G.login(u["phone"], u["password"],
                manual_x=(u.get("captcha") or {}).get("slider_x"))
    sess_set(u, s)
    log("login ok userId=%s name=%s took %.1fs"
        % (s.get("userId"), s.get("nikeName") or s.get("nickName"), time.time() - t0), u["name"])
    return s


def session(u):
    return sess_get(u) or do_login(u)


def ensure_plan(u, sess):
    pid = plan_get(u)
    if pid:
        return pid
    r = G.plan(sess["token"], sess["userId"], u.get("rolekey", "student"))
    ps = r.get("data") or []
    if not ps:
        raise RuntimeError("no practice plan: %s" % r.get("msg"))
    pid = ps[0]["planId"]
    plan_set(u, pid)
    log("plan bound %s (%s)" % (pid, ps[0].get("planName")), u["name"])
    return pid


def _hm(s):
    h, m = s.split(":")[:2]
    return int(h) * 60 + int(m)


def due_targets(u):
    sc = u["schedule"]
    now = datetime.datetime.now()
    workday = now.isoweekday() in (sc.get("days") or [1, 2, 3, 4, 5, 6, 7])
    r = random.Random("%s|%s" % (u.get("phone", ""), now.strftime("%Y-%m-%d")))
    jin = r.randint(-abs(sc.get("in_jitter_min", 0)), abs(sc.get("in_jitter_min", 0)))
    jout = r.randint(-abs(sc.get("out_jitter_min", 0)), abs(sc.get("out_jitter_min", 0)))
    return (_hm(sc.get("in_time", "08:30")) + jin,
            _hm(sc.get("out_time", "17:30")) + jout, workday, jin, jout)


def show_state(u, sess, pid):
    st, recs = G.today_state(sess["token"], sess["userId"], pid, u.get("rolekey", "student"))
    log("today: %s" % {"NONE": "nothing yet", "IN": "clock-in done", "DONE": "day complete"}[st], u["name"])
    for r in recs:
        log("  %s  %s  %s  %s" % (r.get("type"), r.get("createTime"), r.get("state"),
                                  str(r.get("address", ""))[:26]), u["name"])
    return st, recs


def show_addr(u, sess, pid):
    loc = u.get("location") or {}
    log("address   %s" % (loc.get("address") or "-"), u["name"])
    log("lat/lng   %s, %s" % (loc.get("latitude") or "-", loc.get("longitude") or "-"), u["name"])
    log("prov/city %s / %s / %s  country=%s" % (loc.get("province") or "-", loc.get("city") or "-",
                                                 loc.get("lastDetailAddress") or "-",
                                                 loc.get("country") or "中国"), u["name"])
    if not str(loc.get("latitude") or "").strip() or not str(loc.get("longitude") or "").strip():
        log("WARN coordinates empty -> punch will be blocked, run: syncaddr", u["name"])
    try:
        rows = (G.record(sess["token"], sess["userId"], pid,
                         u.get("rolekey", "student")) or {}).get("data") or []
    except Exception as e:
        log("record read failed: %s" % e, u["name"]); return
    if not rows:
        log("this month: no record", u["name"]); return
    for r in rows[:5]:
        log("  %s %-5s %s" % (r.get("createTime"), r.get("type"),
                              str(r.get("address") or "")[:44]), u["name"])
    if rows[0].get("address"):
        log("  ^ last used address: %s" % rows[0]["address"], u["name"])


def _locate(b64, words):
    import captcha_runner as CR
    r = CR.locate(b64, words)
    if r.get("ok"):
        return r["points"], r["score"], r["backend"]
    return None, 0.0, "none"


def solve_captcha(u, sess, pid):
    t0 = time.time()
    r = G.post("/attendence/clock/v1/get", {"planId": pid, "t": G.ts()},
               sess["token"], sess["userId"], u.get("rolekey", "student"))
    d = r.get("data") or {}
    if not d.get("secretKey"):
        log("fetch challenge failed: %s" % r.get("msg"), u["name"]); return None
    words = d.get("wordList") or []
    pts, minsc, backend = _locate(d["originalImageBase64"], words)
    dt = time.time() - t0
    if not pts:
        log("locate failed %.2fs" % dt, u["name"]); return None
    log("solved %s via %s score %.2f %.2fs" % (pts, backend, minsc, dt), u["name"])
    if backend == "ddddocr" and minsc < u["captcha"].get("min_score", 0.42):
        log("below threshold, re-fetch", u["name"]); return None
    if len(pts) < len(words):
        log("only %d/%d located, re-fetch" % (len(pts), len(words)), u["name"]); return None
    res = G.clock_check(pts, d["secretKey"], d.get("token"), "clickWord",
                        token=sess["token"], uid=sess["userId"],
                        rolekey=u.get("rolekey", "student"))
    ok = res.get("code") == 200 and (res.get("data") or {}).get("result") is True
    log("submit %s" % ("pass" if ok else "fail:" + str(res.get("msg"))), u["name"])
    return {"token": d.get("token"),
            "pointJson": (res.get("data") or {}).get("pointJson")} if ok else None


def punch(u, sess, pid, ctype, dry=False):
    who = u["name"]
    if cooldown_left(u):
        log("cooling down (%ds left), skip" % cooldown_left(u), who); return False
    st, _ = show_state(u, sess, pid)
    if ctype == "START" and st in ("IN", "DONE"):
        log("clock-in already exists, skip", who); return True
    if ctype == "END" and st == "DONE":
        log("clock-out already exists, skip", who); return True
    if dry:
        log("dry-run: would punch %s" % ctype, who); return True

    loc = u["location"]
    lat = str(loc.get("latitude") or "").strip()
    lng = str(loc.get("longitude") or "").strip()
    if not lat or not lng:
        log("location missing: latitude/longitude empty, punch aborted "
            "(run: syncaddr to pull real coords from listSynchro)", who)
        return False
    if not str(loc.get("address") or "").strip():
        log("location missing: address empty, punch aborted", who)
        return False
    t0 = time.time()
    r = G.clock(sess["token"], sess["userId"], pid, ctype, loc=loc,
                rolekey=u.get("rolekey", "student"))
    log("punch %s -> %s %s (%.2fs)" % (ctype, r.get("code"), r.get("msg"), time.time() - t0), who)

    msg = str(r.get("msg", ""))
    if r.get("code") not in (200, None) and "考勤失败" in msg:
        log("geofence or field mismatch: server rejected the record "
            "(lat/lng must fall inside the company fence, address must match body)", who)
    if "v5" in str(r.get("msg", "")) or "最新版本" in msg:
        log("endpoint deprecated: use /attendence/clock/v6/save (v5 always answers "
            "'download the latest app', that message is misleading)", who)
    if "验证失败数过多" in msg:
        set_cooldown(u); log("fail counter hit, cooldown %ds" % COOLDOWN_SEC, who); return False
    if r.get("code") == 200:
        log("ok attendanceId=%s" % (r.get("data") or {}).get("attendanceId"), who)
        return True
    if any(k in msg for k in ("验证", "captcha", "安全")):
        log("captcha required, starting solver", who)
        for _ in range(u["captcha"].get("max_try", 2)):
            cap = solve_captcha(u, sess, pid)
            if not cap:
                continue
            body = {
                "country": loc.get("country") or "中国", "province": loc.get("province"),
                "city": loc.get("city"),
                "address": loc.get("address"), "latitude": loc.get("latitude"),
                "longitude": loc.get("longitude"), "description": None, "device": "android",
                "state": "NORMAL", "type": ctype, "planId": pid, "userId": sess["userId"],
                "createTime": time.strftime("%Y-%m-%d %H:%M:%S"), "t": G.ts(),
                "attachments": None, "images": None, "isWarning": 0,
                "lastDetailAddress": loc.get("lastDetailAddress"),
                "captchaId": cap.get("token"), "captchaVerification": cap.get("pointJson"),
            }
            r2 = G.post("/attendence/clock/v6/save", body, sess["token"], sess["userId"],
                        u.get("rolekey", "student"),
                        G.sign("android", ctype, pid, sess["userId"], loc["address"]))
            log("retry with token -> %s %s" % (r2.get("code"), r2.get("msg")), who)
            if r2.get("code") == 200:
                return True
    return False


def auto_once(u, sess, pid, dry=False):
    who = u["name"]
    sc = u["schedule"]
    in_t, out_t, workday, jin, jout = due_targets(u)
    now = datetime.datetime.now()
    cur = now.hour * 60 + now.minute
    catch = sc.get("catch_up_min", 180)
    log("schedule: in %02d:%02d(%+d) out %02d:%02d(%+d) workday=%s now %02d:%02d"
        % (in_t // 60, in_t % 60, jin, out_t // 60, out_t % 60, jout,
           "yes" if workday else "no", now.hour, now.minute), who)
    if not workday:
        log("not a workday, skip", who); return False
    st, _ = show_state(u, sess, pid)
    if st == "DONE":
        log("already complete today", who); return True

    todo = []
    if st == "NONE" and sc.get("enable_in", True):
        if in_t <= cur <= in_t + catch:
            todo.append("START")
        elif cur < in_t:
            log("before clock-in (%d min left)" % (in_t - cur), who)
    if sc.get("enable_out", True):
        if cur >= out_t and (st == "IN" or (st == "NONE" and cur >= out_t)):
            todo.append("END")
        elif st == "IN" and cur < out_t:
            log("clocked in, before clock-out (%d min left)" % (out_t - cur), who)
    if not todo:
        return False
    for t in todo:
        punch(u, sess, pid, t, dry=dry)
    return True


def do_paper(u, sess, pid, rtype="week", content=None, dry=False):
    import report_gen as RG
    rule = G.paper_rule(sess["token"], sess["userId"], pid, u.get("rolekey", "student"))
    d = rule.get("data") or {}
    if not d.get("%sReportSubIsOn" % rtype, 0):
        log("%s report disabled in this plan, skip" % rtype, u["name"]); return False
    text, meta = RG.build(u, sess, pid, rtype, custom=content)
    log("generated %s \"%s\" %d chars" % (rtype, meta["title"], len(text)), u["name"])
    if dry:
        print("\n----- preview -----\n%s\n----------------" % text); return True
    r = G.paper_save(sess["token"], sess["userId"], pid, rtype, meta["title"], text,
                     start_time=meta["startTime"], end_time=meta["endTime"],
                     weeks_str=meta.get("weeks"), yearmonth=meta.get("yearmonth"),
                     rolekey=u.get("rolekey", "student"))
    log("submit -> %s %s" % (r.get("code"), r.get("msg")), u["name"])
    return r.get("code") == 200


def run_for_user(u, action, **kw):
    who = u["name"]
    try:
        sess = session(u)
        pid = ensure_plan(u, sess)
        if action == "login":
            return True
        if action == "state":
            show_state(u, sess, pid); return True
        if action == "addr":
            show_addr(u, sess, pid); return True
        if action == "in":
            return punch(u, sess, pid, "START", dry=kw.get("dry", False))
        if action == "out":
            return punch(u, sess, pid, "END", dry=kw.get("dry", False))
        if action == "auto":
            return auto_once(u, sess, pid, kw.get("dry", False))
        if action == "paper":
            return do_paper(u, sess, pid, kw.get("rtype", "week"),
                            kw.get("content"), kw.get("dry", False))
    except Exception as e:
        log("error: %s: %s" % (type(e).__name__, e), who)
        return False


def _acquire_daemon_lock():
    global _daemon_lock_fh
    if _daemon_lock_fh is not None:
        return True
    fh = open(DAEMON_LOCK_PATH, "a+", encoding="utf-8")
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except Exception:
        fh.close()
        return False
    _chmod_private(DAEMON_LOCK_PATH)
    _daemon_lock_fh = fh
    return True


def _release_daemon_lock():
    global _daemon_lock_fh
    if _daemon_lock_fh is None:
        return
    try:
        if os.name == "nt":
            import msvcrt
            _daemon_lock_fh.seek(0)
            msvcrt.locking(_daemon_lock_fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(_daemon_lock_fh.fileno(), fcntl.LOCK_UN)
    except Exception:
        pass
    try:
        _daemon_lock_fh.close()
    finally:
        _daemon_lock_fh = None


def daemon(us, reload_users=None, tick=None):
    if not _acquire_daemon_lock():
        log("daemon already running, refusing to start a second instance")
        return False
    try:
        log("daemon start, %d user(s); config is reloaded every minute" % len(us))
        last_min = None
        last_count = None
        while True:
            now = time.strftime("%H:%M")
            if now != last_min:
                last_min = now
                try:
                    current = reload_users() if reload_users else users(None)
                except Exception as e:
                    log("config reload failed, skipping this minute: %s: %s"
                        % (type(e).__name__, e))
                    current = []
                if len(current) != last_count:
                    log("daemon active users: %d" % len(current))
                    last_count = len(current)
                if tick is not None:
                    if tick(current) is False:
                        log("daemon stop")
                        return True
                else:
                    for u in current:
                        run_for_user(u, "auto")
                        time.sleep(random.uniform(1.0, 3.0))
            time.sleep(20)
    finally:
        _release_daemon_lock()


def test_captcha(image, words):
    t0 = time.time()
    b64 = base64.b64encode(open(image, "rb").read()).decode()
    pts, sc, backend = _locate(b64, words.split(","))
    log("%s: %s score %.2f took %.2fs" % (backend, pts, sc, time.time() - t0))


def main():
    ap = argparse.ArgumentParser(description="attendance controller - inline config - multi-user")
    ap.add_argument("cmd", choices=["login", "state", "addr", "in", "out", "auto", "daemon",
                                    "paper", "captcha", "users"])
    ap.add_argument("--user", default=None)
    ap.add_argument("--content", default=None)
    ap.add_argument("--rtype", default="week")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--image", default=None)
    ap.add_argument("--words", default=None)
    a = ap.parse_args()

    if a.cmd == "captcha":
        test_captcha(a.image, a.words); return

    us = users(a.user)
    if not us:
        log("no runnable user (check USERS enabled flag / --user)"); return

    if a.cmd == "users":
        for u in us:
            s = sess_get(u)
            log("%-10s %-13s %-18s cooldown %s" % (
                u["name"], u["phone"],
                ("logged in uid=%s" % s["userId"]) if s else "not logged in",
                cooldown_left(u) or "-"))
        return

    if a.cmd == "daemon":
        daemon(us); return

    for u in us:
        run_for_user(u, a.cmd, content=a.content, rtype=a.rtype, dry=a.dry)
        time.sleep(random.uniform(1.0, 3.0))


if __name__ == "__main__":
    main()
