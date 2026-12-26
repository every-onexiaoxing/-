#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import base64
import json
import os
import sys
import time
import datetime
import calendar
import getpass

FROZEN = getattr(sys, "frozen", False)
BASE = os.path.dirname(sys.executable) if FROZEN else os.path.dirname(os.path.abspath(__file__))
CFG_PATH = os.path.join(BASE, "config.json")
try:
    os.chdir(BASE)
except Exception:
    pass

import mgd_auto as M
import gxy_v6 as G
import report_gen as RG

M.STATE_PATH = os.path.join(BASE, "state.json")
M.LOG_PATH = os.path.join(BASE, "run.log")
M.DAEMON_LOCK_PATH = os.path.join(BASE, "daemon.lock")

USER_TPL = {
    "name": "user1",
    "enabled": True,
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
        "country": "中国",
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
    "report": {"style": "template", "min_len": 300,
               "llm": {"url": "", "key": "", "model": "gpt-4o-mini"}},
}

AI_TPL = {"enable": False, "url": "", "key": "", "model": "gpt-4o-mini", "temperature": 0.8}

AUTO_TPL = {
    "enable": False,
    "days": 30,
    "start_date": "",
    "end_date": "",
    "punch_in": True,
    "punch_out": True,
    "daily_report": False,
    "weekly_report": True,
    "monthly_report": True,
    "report_time": "18:30",
    "weekly_day": 5,
}
AUTO_STATE_PATH = os.path.join(BASE, "automation_state.json")

VERSION = "1.4.0"
GROUP = "https://t.me/xiaotd123456"
MAIL = "velmablack871106@outlook.com"


def out(s=""):
    print(s, flush=True)


def hr(c="-", n=64):
    out(c * n)


def load_cfg():
    if not os.path.exists(CFG_PATH):
        c = {"users": [json.loads(json.dumps(USER_TPL))], "ai": json.loads(json.dumps(AI_TPL))}
        c["users"][0]["enabled"] = False
        save_cfg(c)
        out("[i] 已生成配置: %s" % CFG_PATH)
        return c
    try:
        with open(CFG_PATH, encoding="utf-8") as f:
            c = json.load(f)
    except Exception as e:
        out("[!] 配置读取失败 %s，使用内存模板" % e)
        return {"users": [], "ai": json.loads(json.dumps(AI_TPL))}
    c.setdefault("users", [])
    c.setdefault("ai", json.loads(json.dumps(AI_TPL)))
    return c


def save_cfg(c):
    M.atomic_write_json(CFG_PATH, c)


def apply_cfg(c):
    ai = c.get("ai") or {}
    for u in c.get("users", []):
        rep = u.setdefault("report", {})
        llm = rep.setdefault("llm", {})
        if ai.get("enable"):
            rep["style"] = "llm"
            llm["url"] = ai.get("url", "")
            llm["key"] = ai.get("key", "")
            llm["model"] = ai.get("model", "gpt-4o-mini")
        else:
            rep["style"] = "template"
    M.USERS = c.get("users", [])
    return M.USERS


def pick_users(us, only=None):
    if not only:
        return us
    keys = [x.strip() for x in str(only).split(",") if x.strip()]
    got = []
    for k in keys:
        got += [u for u in us if k in (str(u.get("name")), str(u.get("phone")))]
    return got


# ---------------------------------------------------------------- login / data
def do_login(us):
    ok = 0
    for u in us:
        try:
            s = M.session(u)
            out("  [OK] %-10s uid=%s %s" % (u.get("name"), s.get("userId"),
                                           s.get("nikeName") or s.get("nickName") or ""))
            ok += 1
        except Exception as e:
            out("  [!!] %-10s %s: %s" % (u.get("name"), type(e).__name__, e))
    out("[i] 登录完成 %d/%d" % (ok, len(us)))
    return ok


def show_addr(u, sess, pid, rk, indent=""):
    loc = u.get("location") or {}
    out("%s配置地址    %s" % (indent, loc.get("address") or "-"))
    out("%s坐标        %s, %s" % (indent, loc.get("latitude") or "-", loc.get("longitude") or "-"))
    out("%s省/市/门牌  %s / %s / %s" % (indent, loc.get("province") or "-",
                                    loc.get("city") or "-", loc.get("lastDetailAddress") or "-"))
    try:
        rows = (G.record(sess["token"], sess["userId"], pid, rk) or {}).get("data") or []
    except Exception as e:
        out("%s本月记录    读取失败 %s" % (indent, e))
        return
    if not rows:
        out("%s本月记录    无" % indent)
        return
    out("%s本月打卡地址（最近 %d 条）" % (indent, min(5, len(rows))))
    for r in rows[:5]:
        out("%s  %s  %-5s %s" % (indent, r.get("createTime"), r.get("type"),
                                 str(r.get("address") or "")[:44]))
    last = rows[0].get("address")
    if last:
        out("%s  ↑ 该账号最近一次实际地址：%s" % (indent, last))


def do_addr(us):
    for u in us:
        hr("=")
        out("账号 %s  %s" % (u.get("name"), u.get("phone")))
        try:
            s = M.session(u)
            pid = M.ensure_plan(u, s)
            show_addr(u, s, pid, u.get("rolekey", "student"), indent="  ")
        except Exception as e:
            out("  [!!] %s: %s" % (type(e).__name__, e))


def do_data(us):
    for u in us:
        hr("=")
        out("账号 %s  %s" % (u.get("name"), u.get("phone")))
        try:
            s = M.session(u)
            pid = M.ensure_plan(u, s)
            rk = u.get("rolekey", "student")
            out("  planId      %s" % pid)
            p = G.plan(s["token"], s["userId"], rk).get("data") or []
            for x in p:
                out("  计划        %s | %s ~ %s" % (x.get("planName"), x.get("startTime"), x.get("endTime")))
            j = (G.job(s["token"], s["userId"], pid, rk).get("data") or {})
            cc = (j.get("practiceCompanyEntity") or {})
            out("  单位        %s" % cc.get("companyName"))
            out("  部门        %s" % j.get("office"))
            out("  岗位        %s" % j.get("jobName"))
            out("  带教师傅    %s" % j.get("compTeaName"))
            st, recs = G.today_state(s["token"], s["userId"], pid, rk)
            out("  今日状态    %s" % st)
            for r in recs:
                out("    %-6s %s  %s  %s" % (r.get("type"), r.get("createTime"),
                                             r.get("state"), str(r.get("address", ""))[:30]))
            show_addr(u, s, pid, rk, indent="  ")
            rule = (G.paper_rule(s["token"], s["userId"], pid, rk).get("data") or {})
            out("  报告开关    周=%s 日=%s 月=%s 总结=%s" % (
                rule.get("weekReportSubIsOn"), rule.get("dayReportSubIsOn"),
                rule.get("monthReportSubIsOn"), rule.get("summaryReportSubIsOn")))
            out("  字数上限    日=%s 周=%s 月=%s" % (rule.get("maxDayNum"), rule.get("maxWeekNum"),
                                                rule.get("maxMonthNum")))
            for rt in ("week", "day", "month"):
                try:
                    cnt = G.paper_count(s["token"], s["userId"], pid, rt, rk)
                    out("  %s 已提交     %s" % (rt, (cnt.get("data") or cnt)))
                except Exception:
                    pass
        except Exception as e:
            out("  [!!] %s: %s" % (type(e).__name__, e))



# ---------------------------------------------------------------- automation
def automation_cfg(c=None):
    c = c if c is not None else load_cfg()
    auto = json.loads(json.dumps(AUTO_TPL))
    auto.update(c.get("automation") or {})
    return auto


def _parse_date(value):
    try:
        return datetime.date.fromisoformat(str(value))
    except Exception:
        return None


def automation_window(auto):
    """(start, end) dates for the configured run, or (None, None)."""
    start = _parse_date(auto.get("start_date"))
    end = _parse_date(auto.get("end_date"))
    if start and not end:
        try:
            days = max(1, int(auto.get("days") or 1))
        except Exception:
            days = 1
        end = start + datetime.timedelta(days=days - 1)
    return start, end


def set_automation(c, days, punch_in=True, punch_out=True, daily_report=False,
                   weekly_report=True, monthly_report=True, report_time="18:30",
                   weekly_day=5, today=None):
    today = today or datetime.date.today()
    days = max(1, min(365, int(days)))
    auto = {
        "enable": True,
        "days": days,
        "start_date": today.isoformat(),
        "end_date": (today + datetime.timedelta(days=days - 1)).isoformat(),
        "punch_in": bool(punch_in),
        "punch_out": bool(punch_out),
        "daily_report": bool(daily_report),
        "weekly_report": bool(weekly_report),
        "monthly_report": bool(monthly_report),
        "report_time": report_time,
        "weekly_day": max(1, min(7, int(weekly_day))),
    }
    c["automation"] = auto
    return auto


def automation_active(auto, today=None):
    if not auto.get("enable"):
        return False
    start, end = automation_window(auto)
    if not start or not end:
        return False
    today = today or datetime.date.today()
    return start <= today <= end


def report_due(auto, now=None):
    """Report types due at `now`: [(rtype, period_key), ...].

    Daily: every day after report_time. Weekly: on weekly_day (1=Mon)
    after report_time. Monthly: on the last day of the month.
    """
    now = now or datetime.datetime.now()
    try:
        rh, rm = [int(x) for x in str(auto.get("report_time") or "18:30").split(":")]
    except Exception:
        rh, rm = 18, 30
    if now.hour * 60 + now.minute < rh * 60 + rm:
        return []
    due = []
    if auto.get("daily_report"):
        due.append(("day", now.strftime("%Y-%m-%d")))
    if auto.get("weekly_report") and now.isoweekday() == int(auto.get("weekly_day") or 5):
        iso = now.isocalendar()
        due.append(("week", "%04d-W%02d" % (iso[0], iso[1])))
    if auto.get("monthly_report"):
        last = calendar.monthrange(now.year, now.month)[1]
        if now.day == last:
            due.append(("month", now.strftime("%Y-%m")))
    return due


def _auto_state_load():
    try:
        with open(AUTO_STATE_PATH, encoding="utf-8") as f:
            return json.load(f) or {}
    except Exception:
        return {}


def _auto_state_save(state):
    try:
        M.atomic_write_json(AUTO_STATE_PATH, state)
    except Exception:
        pass


def submit_auto_reports(us, auto, now=None):
    """Submit checked report types once per period per account.

    A failed attempt is retried at most once an hour; a success is
    recorded in automation_state.json and never submitted again.
    """
    due = report_due(auto, now)
    if not due:
        return 0
    now = now or datetime.datetime.now()
    state = _auto_state_load()
    submitted = 0
    for u in us:
        for rtype, period in due:
            key = "%s|%s|%s" % (M.state_key(u), rtype, period)
            rec = state.get(key) or {}
            if rec.get("done"):
                continue
            last_try = rec.get("last_try") or 0
            if now.timestamp() - last_try < 3600:
                continue
            state[key] = {"done": False, "last_try": now.timestamp()}
            _auto_state_save(state)
            try:
                sess = M.session(u)
                pid = M.ensure_plan(u, sess)
                ok = M.do_paper(u, sess, pid, rtype)
            except Exception as e:
                M.log("auto %s report failed: %s: %s" % (rtype, type(e).__name__, e),
                      u.get("name"))
                ok = False
            if ok:
                state[key] = {"done": True, "last_try": now.timestamp(),
                              "at": now.strftime("%Y-%m-%d %H:%M:%S")}
                _auto_state_save(state)
                submitted += 1
                M.log("auto %s report submitted (%s)" % (rtype, period), u.get("name"))
    return submitted


def automation_tick(current, stop_when_disabled=False):
    """One daemon minute. Returns False when the run window has ended."""
    c = load_cfg()
    apply_cfg(c)
    auto = automation_cfg(c)
    if not auto.get("enable"):
        if stop_when_disabled:
            return False
        for u in current:
            M.run_for_user(u, "auto")
        return True
    start, end = automation_window(auto)
    today = datetime.date.today()
    if end and today > end:
        auto["enable"] = False
        c["automation"] = auto
        save_cfg(c)
        out("[i] 自动任务已结束（%s 至 %s，共 %s 天）"
            % (auto.get("start_date"), auto.get("end_date"), auto.get("days")))
        M.log("automation window ended, daemon stops")
        return False
    if start and today < start:
        M.log("automation starts on %s, waiting" % start.isoformat())
        return True
    for u in current:
        uu = dict(u)
        sc = dict(u.get("schedule") or {})
        sc["enable_in"] = bool(auto.get("punch_in", True))
        sc["enable_out"] = bool(auto.get("punch_out", True))
        uu["schedule"] = sc
        M.run_for_user(uu, "auto")
    submit_auto_reports(current, auto)
    return True


# ---------------------------------------------------------------- punch
def do_punch(us, mode="auto", dry=False):
    for u in us:
        try:
            s = M.session(u)
            pid = M.ensure_plan(u, s)
            if mode == "in":
                M.punch(u, s, pid, "START", dry=dry)
            elif mode == "out":
                M.punch(u, s, pid, "END", dry=dry)
            else:
                M.auto_once(u, s, pid, dry)
        except Exception as e:
            M.log("error: %s: %s" % (type(e).__name__, e), u.get("name"))


def do_daemon(us, for_automation=False):
    # Preserve a --user selection across reloads; with no initial selection,
    # follow whatever accounts are enabled in the current config.
    selected = {M.state_key(u) for u in us}
    def reload_users():
        c = load_cfg()
        apply_cfg(c)
        current = M.users(None)
        if selected:
            current = [u for u in current if M.state_key(u) in selected]
        return current
    tick = (lambda cur: automation_tick(cur, stop_when_disabled=True)) \
        if for_automation else automation_tick
    return M.daemon(us, reload_users=reload_users, tick=tick)


# ---------------------------------------------------------------- report
def do_report(us, rtype, dry=False, custom=None):
    for u in us:
        hr("=")
        out("账号 %s" % u.get("name"))
        try:
            s = M.session(u)
            pid = M.ensure_plan(u, s)
            text, meta = RG.build(u, s, pid, rtype, custom=custom)
            out("标题: %s" % meta["title"])
            out("字数: %d" % len(text))
            hr("-")
            out(text)
            hr("-")
            if dry:
                continue
            ans = input("提交这份%s? [y/N] " % {"week": "周报", "day": "日报", "month": "月报"}[rtype]).strip().lower()
            if ans != "y":
                fp = os.path.join(BASE, "report_%s_%s.txt" % (rtype, meta["title"].replace("/", "-")))
                open(fp, "w", encoding="utf-8").write(text)
                out("[i] 未提交，已存 %s" % fp)
                continue
            r = G.paper_save(s["token"], s["userId"], pid, rtype, meta["title"], text,
                             start_time=meta["startTime"], end_time=meta["endTime"],
                             weeks_str=meta.get("weeks"), yearmonth=meta.get("yearmonth"),
                             rolekey=u.get("rolekey", "student"))
            out("[%s] %s %s" % (r.get("code"), r.get("msg"), ""))
        except Exception as e:
            out("[!!] %s: %s" % (type(e).__name__, e))


# ---------------------------------------------------------------- account editor
def ask(prompt, default=""):
    v = input("%s%s: " % (prompt, (" [%s]" % default) if default != "" else "")).strip()
    return v if v else default


def confirm(prompt):
    return input("%s [y/N]: " % prompt).strip().lower() in ("y", "yes")


def ask_int(prompt, default, lo=0, hi=100000):
    while True:
        raw = ask(prompt, str(default))
        try:
            value = int(raw)
        except ValueError:
            out("[!] 请输入整数")
            continue
        if not lo <= value <= hi:
            out("[!] 范围应在 %d-%d 之间" % (lo, hi))
            continue
        return value


def ask_time(prompt, default):
    while True:
        raw = ask(prompt, default).replace("：", ":")
        parts = raw.split(":")
        try:
            h, m = int(parts[0]), int(parts[1])
            if len(parts) != 2 or not (0 <= h <= 23 and 0 <= m <= 59):
                raise ValueError
        except (ValueError, IndexError):
            out("[!] 时间格式应为 HH:MM，例如 08:30")
            continue
        return "%02d:%02d" % (h, m)


def ask_days(default):
    while True:
        raw = ask("打卡星期 1-7 逗号分隔 (1=周一)", ",".join(str(x) for x in default))
        try:
            days = sorted({int(x) for x in raw.replace("，", ",").split(",") if x.strip()})
        except ValueError:
            days = []
        if days and all(1 <= d <= 7 for d in days):
            return days
        out("[!] 星期只能填 1-7，例如 1,2,3,4,5")


def ask_coord(prompt, default, lo, hi):
    while True:
        raw = ask(prompt, str(default or ""))
        if raw == "":
            return ""
        try:
            value = float(raw)
        except ValueError:
            out("[!] 请输入数字坐标")
            continue
        if not lo <= value <= hi:
            out("[!] 坐标超出范围 %s 到 %s" % (lo, hi))
            continue
        return raw


def mask_phone(phone):
    phone = str(phone or "")
    return phone[:3] + "****" + phone[-4:] if len(phone) >= 8 else (phone or "-")


def edit_user(u):
    out("")
    out("--- 账号 ---")
    u["name"] = ask("代号", u.get("name") or "user1")
    u["phone"] = ask("手机号", u.get("phone", ""))
    try:
        pwd = getpass.getpass("密码（回车不改，不回显）: ").strip()
    except (EOFError, KeyboardInterrupt):
        pwd = ""
    if pwd:
        u["password"] = pwd
        M.clear_session(u)
    loc = u.setdefault("location", {})
    out("--- 打卡地点 ---")
    loc["address"] = ask("打卡地址（显示用）", loc.get("address", ""))
    loc["latitude"] = ask_coord("纬度", loc.get("latitude", ""), -90, 90)
    loc["longitude"] = ask_coord("经度", loc.get("longitude", ""), -180, 180)
    loc["province"] = ask("省", loc.get("province", ""))
    loc["city"] = ask("市", loc.get("city", ""))
    loc["lastDetailAddress"] = ask("门牌/楼栋", loc.get("lastDetailAddress", ""))
    sc = u.setdefault("schedule", {})
    out("--- 作息 ---")
    sc["in_time"] = ask_time("上班时间 HH:MM", sc.get("in_time", "08:30"))
    sc["out_time"] = ask_time("下班时间 HH:MM", sc.get("out_time", "17:30"))
    sc["days"] = ask_days(sc.get("days", [1, 2, 3, 4, 5, 6, 7]))
    sc["in_jitter_min"] = ask_int("上班随机浮动分钟", sc.get("in_jitter_min", 5), 0, 120)
    sc["out_jitter_min"] = ask_int("下班随机浮动分钟", sc.get("out_jitter_min", 5), 0, 120)
    sc["catch_up_min"] = ask_int("迟到补打窗口分钟", sc.get("catch_up_min", 180), 0, 1440)
    u["enabled"] = ask("启用? y/n", "y" if u.get("enabled", True) else "n").lower().startswith("y")
    u.setdefault("captcha", {"enable": True, "max_try": 2, "min_score": 0.42})
    u.setdefault("report", {"style": "template", "min_len": 300,
                            "llm": {"url": "", "key": "", "model": "gpt-4o-mini"}})
    u["rolekey"] = u.get("rolekey") or "student"
    u["planId"] = u.get("planId", "")
    return u


def show_users(c):
    users = c.get("users", [])
    if not users:
        out("（暂无账号）")
    for i, u in enumerate(users, 1):
        sc = u.get("schedule") or {}
        try:
            logged = bool(M.sess_get(u))
        except Exception:
            logged = False
        out("%2d. %-12s %-13s %s / %s  %s-%s" % (
            i, u.get("name"), mask_phone(u.get("phone")),
            "启用" if u.get("enabled", True) else "停用",
            "已登录" if logged else "未登录",
            sc.get("in_time") or "-", sc.get("out_time") or "-"))
    ai = c.get("ai") or {}
    out("AI 报告: %s%s" % ("开" if ai.get("enable") else "关",
                           ("（%s）" % ai.get("model")) if ai.get("enable") else ""))


def _pick_index(c, action):
    raw = input("要%s的账号序号（回车取消）: " % action).strip()
    if not raw:
        return None
    if raw.isdigit() and 1 <= int(raw) <= len(c.get("users", [])):
        return int(raw) - 1
    out("[!] 序号无效")
    return None


def menu_accounts(c):
    while True:
        hr("-")
        out("账号管理")
        show_users(c)
        hr("-")
        out(" 1 新增账号    2 编辑账号    3 启用/停用    4 删除账号    0 返回")
        k = input("选择: ").strip()
        if k == "1":
            u = edit_user(json.loads(json.dumps(USER_TPL)))
            c.setdefault("users", []).append(u)
            save_cfg(c)
            out("[i] 已保存账号 %s" % u.get("name"))
        elif k == "2":
            idx = _pick_index(c, "编辑")
            if idx is not None:
                edit_user(c["users"][idx])
                save_cfg(c)
                out("[i] 已保存")
        elif k == "3":
            idx = _pick_index(c, "启用/停用")
            if idx is not None:
                u = c["users"][idx]
                u["enabled"] = not u.get("enabled", True)
                save_cfg(c)
                out("[i] %s 已%s" % (u.get("name"), "启用" if u["enabled"] else "停用"))
        elif k == "4":
            idx = _pick_index(c, "删除")
            if idx is not None:
                u = c["users"][idx]
                if confirm("确定删除账号 %s（%s）? 此操作不可恢复"
                           % (u.get("name"), mask_phone(u.get("phone")))):
                    M.clear_session(u)
                    c["users"].pop(idx)
                    save_cfg(c)
                    out("[i] 已删除")
                else:
                    out("[i] 已取消")
        elif k == "0":
            return
        else:
            out("[?] 无此选项，请输入 0-4")



def _check(prompt, current):
    return ask("%s? y/n" % prompt, "y" if current else "n").lower().startswith("y")


def menu_automation(c):
    auto = automation_cfg(c)
    hr("-")
    out("自动任务设置")
    if auto.get("enable"):
        out("当前: 已开启，%s 至 %s（%s 天）" % (
            auto.get("start_date"), auto.get("end_date"), auto.get("days")))
        out("勾选: 上班打卡=%s 下班打卡=%s 日报=%s 周报=%s 月报=%s" % tuple(
            "是" if auto.get(k) else "否" for k in
            ("punch_in", "punch_out", "daily_report", "weekly_report", "monthly_report")))
        out("报告提交时间 %s，周报在星期%s" % (auto.get("report_time"), auto.get("weekly_day")))
        if confirm("关闭自动任务?"):
            auto["enable"] = False
            c["automation"] = auto
            save_cfg(c)
            out("[i] 自动任务已关闭")
            return
        if not confirm("重新设置?"):
            return
    else:
        out("当前: 未开启。设置后由常驻守护按天数自动执行勾选的项目。")
    days = ask_int("自动运行天数（从今天算起）", auto.get("days") or 30, 1, 365)
    punch_in = _check("上班打卡", auto.get("punch_in", True))
    punch_out = _check("下班打卡", auto.get("punch_out", True))
    daily = _check("自动提交日报", auto.get("daily_report", False))
    weekly = _check("自动提交周报", auto.get("weekly_report", True))
    monthly = _check("自动提交月报", auto.get("monthly_report", True))
    report_time = ask_time("报告提交时间 HH:MM", auto.get("report_time") or "18:30")
    weekly_day = ask_int("周报在星期几提交（1=周一）", auto.get("weekly_day") or 5, 1, 7)
    if not (punch_in or punch_out or daily or weekly or monthly):
        out("[!] 至少勾选一项，已取消")
        return
    auto = set_automation(c, days, punch_in, punch_out, daily, weekly, monthly,
                          report_time, weekly_day)
    save_cfg(c)
    apply_cfg(c)
    out("[i] 已保存：%s 至 %s，共 %d 天" % (auto["start_date"], auto["end_date"], days))
    out("    上班=%s 下班=%s 日报=%s 周报=%s 月报=%s，报告 %s 提交" % (
        "是" if punch_in else "否", "是" if punch_out else "否",
        "是" if daily else "否", "是" if weekly else "否",
        "是" if monthly else "否", report_time))
    out("    周报在星期%d，月报在每月最后一天，同一周期只提交一次" % weekly_day)
    out("[i] 开始按要求定时执行，窗口需保持打开；Ctrl+C 可停止（设置保留）")
    do_daemon(M.users(None), for_automation=True)

def menu_ai(c):
    ai = c.setdefault("ai", json.loads(json.dumps(AI_TPL)))
    hr("-")
    out("AI 大模型设置")
    out("当前: %s  model=%s  url=%s  key=%s" % (
        "开" if ai.get("enable") else "关", ai.get("model"), ai.get("url") or "-",
        ("***" + str(ai.get("key"))[-4:]) if ai.get("key") else "未设置"))
    out("兼容 OpenAI 的 /chat/completions 接口，url 填到 /v1 这一层")
    out("例: https://api.openai.com/v1   或   https://xxx.cn/v1")
    ai["url"] = ask("base url", ai.get("url", ""))
    if ai["url"].startswith("http://"):
        out("[!] 注意：http 地址会明文发送 API Key，建议改用 https")
    try:
        key = getpass.getpass("api key（回车不改，不回显）: ").strip()
    except (EOFError, KeyboardInterrupt):
        key = ""
    if key:
        ai["key"] = key
    ai["model"] = ask("模型名", ai.get("model", "gpt-4o-mini"))
    ai["enable"] = ask("启用 AI 生成报告? y/n", "y" if ai.get("enable") else "n").lower().startswith("y")
    save_cfg(c)
    apply_cfg(c)
    out("[i] 已保存，报告生成时%s" % ("走大模型" if ai["enable"] else "走内置模板"))


def audit(u, val, src="cli"):
    line = "[audit] %s %s enabled=%s src=%s" % (u.get("name"), u.get("phone"), val, src)
    try:
        with open(M.LOG_PATH, "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (time.strftime("%m-%d %H:%M:%S"), line))
        M._chmod_private(M.LOG_PATH)
    except Exception:
        pass
    out("  " + line)


def set_enabled(c, keys, val, src="cli"):
    hit = 0
    for u in c.get("users", []):
        if not keys or u.get("name") in keys or str(u.get("phone")) in keys:
            u["enabled"] = val
            audit(u, val, src)
            hit += 1
    if hit:
        save_cfg(c)
    out("[i] %d account(s) -> enabled=%s" % (hit, val))
    return hit


def syncaddr(us, write=True):
    c = load_cfg()
    by_name = {u.get("name"): u for u in c.get("users", [])}
    for u in us:
        out("--- %s" % u.get("name"))
        try:
            s = M.session(u)
            pid = M.ensure_plan(u, s)
            rows = (G.record(s["token"], s["userId"], pid,
                             u.get("rolekey", "student")) or {}).get("data") or []
        except Exception as e:
            out("  [!!] %s: %s" % (type(e).__name__, e))
            continue
        if not rows:
            out("  no record this month, cannot derive real coords")
            continue
        pick = None
        for r in rows:
            if str(r.get("latitude") or "").strip() and str(r.get("longitude") or "").strip():
                pick = r
                break
        if not pick:
            out("  records carry no latitude/longitude")
            continue
        loc = by_name.get(u.get("name"), {}).setdefault("location", {})
        before = json.dumps(loc, ensure_ascii=False)
        loc["address"] = pick.get("address") or loc.get("address") or ""
        loc["latitude"] = str(pick.get("latitude"))
        loc["longitude"] = str(pick.get("longitude"))
        loc["province"] = pick.get("province") or loc.get("province") or ""
        loc["city"] = pick.get("city") or loc.get("city") or ""
        loc["country"] = pick.get("country") or loc.get("country") or "中国"
        loc["lastDetailAddress"] = pick.get("lastDetailAddress") or loc.get("lastDetailAddress") or ""
        after = json.dumps(loc, ensure_ascii=False)
        out("  %s  %s" % (pick.get("createTime"), pick.get("type")))
        out("  old %s" % before)
        out("  new %s" % after)
    if write:
        save_cfg(c)
        out("[i] config.json updated -> %s" % CFG_PATH)
    else:
        out("[i] dry-run, config untouched")


def cleanup(ask_confirm=False):
    if ask_confirm and not confirm(
            "将删除登录态、日志和报告草稿（不删 config.json），确定?"):
        out("[i] 已取消")
        return
    n = 0
    for f in ("state.json", "run.log"):
        p = os.path.join(BASE, f)
        if os.path.exists(p):
            try:
                os.remove(p)
                n += 1
            except Exception:
                pass
    for d in ("__pycache__",):
        p = os.path.join(BASE, d)
        if os.path.isdir(p):
            for fn in os.listdir(p):
                try:
                    os.remove(os.path.join(p, fn))
                except Exception:
                    pass
            try:
                os.rmdir(p)
                n += 1
            except Exception:
                pass
    for f in os.listdir(BASE):
        if f.startswith("report_") and f.endswith(".txt"):
            try:
                os.remove(os.path.join(BASE, f))
                n += 1
            except Exception:
                pass
    out("[i] 清理 %d 项（登录态/日志/报告草稿）" % n)


# ---------------------------------------------------------------- menu
def diag():
    hr("=")
    out("version   %s" % VERSION)
    out("frozen   %s" % FROZEN)
    out("base      %s" % BASE)
    out("python    %s" % sys.version.split()[0])
    mods = ["numpy", "PIL", "onnxruntime", "Crypto"]
    for m in mods:
        try:
            mod = __import__(m)
            out("  %-12s %s" % (m, getattr(mod, "__version__", "ok")))
        except Exception as e:
            out("  %-12s FAIL %s" % (m, e))
    try:
        import captcha_solver as CS
        import ddddocr
        out("  ddddocr      %s (det+ocr, no cv2)" % getattr(ddddocr, "__version__", "ok"))
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (310, 155), (255, 255, 255)).save(buf, format="PNG")
        r = CS.det().detection(buf.getvalue())
        out("  ddddocr detect ok, boxes=%s" % (len(r) if isinstance(r, list) else r))
        out("  ddddocr ocr ok, text=%r" % CS.ocr().classification(buf.getvalue()))
    except Exception as e:
        out("  ddddocr backend off: %s: %s" % (type(e).__name__, e))
        try:
            import captcha_stdlib as CL
            out("  captcha_stdlib ok (pure stdlib fallback, solve=%s)" % hasattr(CL, "solve"))
        except Exception as e2:
            out("  captcha_stdlib FAIL %s: %s" % (type(e2).__name__, e2))
    try:
        import captcha_runner as CR
        st = CR.selftest()
        out("  backends  %s" % ",".join(st.get("backends") or []))
    except Exception as e:
        out("  backends  FAIL %s" % e)
    out("  group     %s" % GROUP)
    out("  contact   %s" % MAIL)
    for f in ("mgd_auto.py", "gxy_v6.py", "report_gen.py"):
        out("  bundle %-14s %s" % (f, os.path.exists(os.path.join(BASE, f))))
    try:
        job = {"office": "工程部", "compTeaName": "带教师傅", "jobName": "电气运行",
               "jobContent": "配电柜巡检与接线检查",
               "practiceCompanyEntity": {"companyName": "样例单位"}}
        ctx = RG._ctx({"phone": "00000000000"}, job, {"planName": "样例计划"})
        t = RG.gen_week(ctx, "diag-seed")
        out("  report_gen ok, %d chars" % len(t))
        out("  sample: %s" % t.replace("\n", " ")[:70])
    except Exception as e:
        out("  report_gen FAIL %s: %s" % (type(e).__name__, e))
    hr("=")


def web_console(host="127.0.0.1", port=8765, token=None):
    try:
        import web_server
    except Exception as e:
        out("[!] web module missing: %s" % e)
        return
    out("[i] Ctrl+C to stop")
    try:
        web_server.serve(host, port, token=token)
    except KeyboardInterrupt:
        out("\n[i] web console stopped")
    except Exception as e:
        out("[!] web console failed: %s: %s" % (type(e).__name__, e))


def media_captcha():
    out("离线验证码测试：输入图片路径与词列表（如 河,报,拿），空行返回")
    while True:
        try:
            path = input("image path: ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if not path:
            return
        if not os.path.exists(path):
            out("[!] file not found: %s" % path)
            continue
        try:
            import captcha_runner as CR
            b64 = base64.b64encode(open(path, "rb").read()).decode()
        except Exception as e:
            out("[!] read failed: %s" % e)
            continue
        words = input("words (comma): ").strip()
        r = CR.locate(b64, words.split(","))
        out("  ok=%s backend=%s score=%.2f %dms" % (r["ok"], r["backend"], r["score"], r["ms"]))
        out("  points=%s" % r["points"])
        if r.get("error"):
            out("  error=%s" % r["error"])


def clear_screen():
    if sys.stdout.isatty() and not os.environ.get("GXY_NO_CLEAR"):
        os.system("cls" if os.name == "nt" else "clear")


def pause():
    try:
        input("\n按回车返回菜单...")
    except (EOFError, KeyboardInterrupt):
        pass


def account_summary(c):
    users = c.get("users", [])
    enabled = [u for u in users if u.get("enabled", True)]
    logged = 0
    for u in enabled:
        try:
            if M.sess_get(u):
                logged += 1
        except Exception:
            pass
    return len(users), len(enabled), logged


def print_menu(c):
    total, enabled, logged = account_summary(c)
    ai_on = bool((c.get("ai") or {}).get("enable"))
    hr("=")
    out("工学云 / 蘑菇丁 助手  v%s" % VERSION)
    out("账号 %d 个（启用 %d，已登录 %d）   AI 报告 %s   %s" % (
        total, enabled, logged, "开" if ai_on else "关",
        time.strftime("%Y-%m-%d %H:%M")))
    out("配置 %s" % CFG_PATH)
    hr("-")
    out("账号与数据")
    out("   1  登录              2  获取数据          8  账号管理")
    out("  10  同步真实坐标")
    out("打卡")
    out("   3  自动打卡（上班 / 下班 / 按排程 / 常驻守护 / 只判定）")
    out("报告")
    out("   4  周报              5  日报              6  月报")
    out("系统")
    out("   7  AI 大模型设置     9  清理运行残留     11  Web 控制台")
    out("  12  验证码测试       13  自检诊断         14  自动任务设置")
    hr("-")
    out("   0  退出")
    auto = automation_cfg(c)
    if auto.get("enable"):
        out("自动任务: %s 至 %s（%s 天） 上班=%s 下班=%s 日报=%s 周报=%s 月报=%s" % (
            auto.get("start_date"), auto.get("end_date"), auto.get("days"),
            "是" if auto.get("punch_in") else "否",
            "是" if auto.get("punch_out") else "否",
            "是" if auto.get("daily_report") else "否",
            "是" if auto.get("weekly_report") else "否",
            "是" if auto.get("monthly_report") else "否"))
    if enabled == 0:
        out("[!] 还没有启用的账号，先选 8 新增并启用账号")


def menu_punch(us):
    hr("-")
    out("自动打卡")
    out("  1 上班打卡    2 下班打卡    3 按排程判定一次")
    out("  4 常驻守护（每分钟检查，Ctrl+C 停止）")
    out("  5 只判定不提交（预演）    0 返回")
    m = input("选择: ").strip()
    if m == "1":
        do_punch(us, "in")
    elif m == "2":
        do_punch(us, "out")
    elif m == "3":
        do_punch(us, "auto")
    elif m == "4":
        do_daemon(us)
        return False
    elif m == "5":
        do_punch(us, "auto", dry=True)
    elif m == "0":
        return False
    else:
        out("[?] 无此选项，请输入 0-5")
    return True


def menu():
    c = load_cfg()
    apply_cfg(c)
    while True:
        clear_screen()
        print_menu(c)
        try:
            k = input("选择: ").strip()
        except (EOFError, KeyboardInterrupt):
            out("")
            return
        if k == "0":
            return
        us = M.users(None)
        need_pause = True
        try:
            if k in ("1", "2", "3", "4", "5", "6", "10") and not us:
                out("[!] 没有启用账号，先选 8 新增并启用账号")
            elif k == "1":
                do_login(us)
            elif k == "2":
                do_data(us)
            elif k == "3":
                need_pause = menu_punch(us)
            elif k in ("4", "5", "6"):
                do_report(us, {"4": "week", "5": "day", "6": "month"}[k])
            elif k == "7":
                menu_ai(c)
            elif k == "8":
                menu_accounts(c)
                save_cfg(c)
                need_pause = False
            elif k == "9":
                cleanup(ask_confirm=True)
            elif k == "10":
                syncaddr(us, write=True)
            elif k == "11":
                web_console()
                need_pause = False
            elif k == "12":
                media_captcha()
            elif k == "13":
                diag()
            elif k == "14":
                menu_automation(c)
            else:
                out("[?] 无此选项，请输入菜单里的数字")
        except KeyboardInterrupt:
            out("\n[i] 已取消当前操作")
        except EOFError:
            return
        if need_pause:
            pause()
        # Pick up edits made in submenus or by other processes.
        c = load_cfg()
        apply_cfg(c)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace") if hasattr(sys.stdout, "reconfigure") else None
    ap = argparse.ArgumentParser(description="attendance assistant - menu or cli",
                                 epilog="group: %s   contact: %s" % (GROUP, MAIL))
    ap.add_argument("cmd", nargs="?", default=None,
                    choices=[None, "login", "users", "state", "in", "out", "auto", "daemon",
                             "paper", "data", "addr", "syncaddr", "enable", "disable",
                             "captcha", "web", "clean", "diag"])
    ap.add_argument("--user", default=None)
    ap.add_argument("--rtype", default="week")
    ap.add_argument("--content", default=None)
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--image", default=None)
    ap.add_argument("--words", default=None)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--web-token", default=None,
                    help="required when --host is not a loopback address; "
                         "prefer the GXY_WEB_TOKEN environment variable")
    a = ap.parse_args()

    c = load_cfg()
    apply_cfg(c)

    if a.cmd is None:
        try:
            menu()
        except (KeyboardInterrupt, EOFError):
            out("")
        return

    if a.cmd in ("enable", "disable"):
        keys = [x.strip() for x in str(a.user).split(",")] if a.user else []
        set_enabled(c, keys, a.cmd == "enable")
        return

    if a.cmd == "web":
        web_console(a.host, a.port, token=a.web_token)
        return

    us = pick_users(M.users(None), a.user)
    if a.cmd == "captcha":
        M.test_captcha(a.image, a.words)
        return
    if a.cmd == "diag":
        diag()
        return
    if a.cmd == "clean":
        cleanup()
        return
    if a.cmd == "daemon":
        if not us:
            out("[i] no enabled account yet; daemon will reload config every minute")
        do_daemon(us)
        return
    if not us:
        out("[!] 没有启用账号（config.json 里 enabled / --user）")
        return
    if a.cmd == "login":
        do_login(us)
    elif a.cmd == "users":
        for u in us:
            s = M.sess_get(u)
            out("%-10s %-13s %-16s cooldown=%s" % (
                u.get("name"), u.get("phone"),
                ("uid=%s" % s["userId"]) if s else "offline", M.cooldown_left(u) or "-"))
    elif a.cmd == "state":
        for u in us:
            try:
                s = M.session(u)
                M.show_state(u, s, M.ensure_plan(u, s))
            except Exception as e:
                out("[!!] %s: %s" % (type(e).__name__, e))
    elif a.cmd in ("in", "out", "auto"):
        do_punch(us, a.cmd, a.dry)
    elif a.cmd == "data":
        do_data(us)
    elif a.cmd == "addr":
        do_addr(us)
    elif a.cmd == "syncaddr":
        syncaddr(us, write=not a.dry)
    elif a.cmd == "paper":
        do_report(us, a.rtype, dry=True if a.dry else False, custom=a.content)


if __name__ == "__main__":
    main()
