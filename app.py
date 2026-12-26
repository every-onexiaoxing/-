#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import base64
import json
import os
import sys
import time
import datetime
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

VERSION = "1.2.1"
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


def do_daemon(us):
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
    return M.daemon(us, reload_users=reload_users)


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


def edit_user(u):
    u["name"] = ask("代号", u.get("name") or "user1")
    u["phone"] = ask("手机号", u.get("phone", ""))
    try:
        pwd = getpass.getpass("密码(回车不改): ").strip()
    except (EOFError, KeyboardInterrupt):
        pwd = ""
    if pwd:
        u["password"] = pwd
        M.clear_session(u)
    loc = u.setdefault("location", {})
    loc["address"] = ask("打卡地址(显示用)", loc.get("address", ""))
    loc["latitude"] = ask("纬度", loc.get("latitude", ""))
    loc["longitude"] = ask("经度", loc.get("longitude", ""))
    loc["province"] = ask("省", loc.get("province", ""))
    loc["city"] = ask("市", loc.get("city", ""))
    loc["lastDetailAddress"] = ask("门牌/楼栋", loc.get("lastDetailAddress", ""))
    sc = u.setdefault("schedule", {})
    sc["in_time"] = ask("上班时间 HH:MM", sc.get("in_time", "08:30"))
    sc["out_time"] = ask("下班时间 HH:MM", sc.get("out_time", "17:30"))
    days = ask("打卡星期 1-7 逗号分隔 (1=周一)", ",".join(str(x) for x in sc.get("days", [1, 2, 3, 4, 5, 6, 7])))
    try:
        sc["days"] = [int(x) for x in days.replace("，", ",").split(",") if x.strip()]
    except Exception:
        pass
    sc["in_jitter_min"] = int(ask("上班随机浮动分钟", str(sc.get("in_jitter_min", 5))) or 5)
    sc["out_jitter_min"] = int(ask("下班随机浮动分钟", str(sc.get("out_jitter_min", 5))) or 5)
    sc["catch_up_min"] = int(ask("迟到补打窗口分钟", str(sc.get("catch_up_min", 180))) or 180)
    u["enabled"] = ask("启用? y/n", "y" if u.get("enabled", True) else "n").lower().startswith("y")
    u.setdefault("captcha", {"enable": True, "max_try": 2, "min_score": 0.42})
    u.setdefault("report", {"style": "template", "min_len": 300,
                            "llm": {"url": "", "key": "", "model": "gpt-4o-mini"}})
    u["rolekey"] = u.get("rolekey") or "student"
    u["planId"] = u.get("planId", "")
    return u


def show_users(c):
    hr("=")
    for i, u in enumerate(c.get("users", []), 1):
        out("%d) %-10s %-13s %s  上班 %s 下班 %s" % (
            i, u.get("name"), u.get("phone"), "启用" if u.get("enabled", True) else "停用",
            (u.get("schedule") or {}).get("in_time"), (u.get("schedule") or {}).get("out_time")))
    ai = c.get("ai") or {}
    out("AI: %s  %s  %s" % ("开" if ai.get("enable") else "关", ai.get("model"), ai.get("url")))
    hr("=")


def menu_accounts(c):
    while True:
        show_users(c)
        out("1 新增账号  2 编辑账号  3 启用/停用  4 删除账号  0 返回")
        k = input("选择: ").strip()
        if k == "1":
            u = edit_user(json.loads(json.dumps(USER_TPL)))
            c["users"].append(u)
            save_cfg(c)
            out("[i] 已保存")
        elif k == "2":
            idx = input("序号: ").strip()
            if idx.isdigit() and 1 <= int(idx) <= len(c["users"]):
                edit_user(c["users"][int(idx) - 1])
                save_cfg(c)
                out("[i] 已保存")
        elif k == "3":
            idx = input("序号: ").strip()
            if idx.isdigit() and 1 <= int(idx) <= len(c["users"]):
                u = c["users"][int(idx) - 1]
                u["enabled"] = not u.get("enabled", True)
                save_cfg(c)
        elif k == "4":
            idx = input("序号: ").strip()
            if idx.isdigit() and 1 <= int(idx) <= len(c["users"]):
                c["users"].pop(int(idx) - 1)
                save_cfg(c)
        elif k == "0":
            return


def menu_ai(c):
    ai = c.setdefault("ai", json.loads(json.dumps(AI_TPL)))
    hr("=")
    out("当前: %s  model=%s  url=%s  key=%s" % (
        "开" if ai.get("enable") else "关", ai.get("model"), ai.get("url"),
        ("***" + str(ai.get("key"))[-4:]) if ai.get("key") else ""))
    out("兼容 OpenAI 的 /chat/completions 接口，url 填到 /v1 这一层")
    out("例: https://api.openai.com/v1   或   https://xxx.cn/v1")
    ai["url"] = ask("base url", ai.get("url", ""))
    try:
        key = getpass.getpass("api key(回车不改): ").strip()
    except (EOFError, KeyboardInterrupt):
        key = ""
    if key:
        ai["key"] = key
    ai["model"] = ask("模型名", ai.get("model", "gpt-4o-mini"))
    ai["enable"] = ask("启用 AI 生成报告? y/n", "y" if ai.get("enable") else "n").lower().startswith("y")
    save_cfg(c)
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


def cleanup():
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
    mods = ["cv2", "numpy", "PIL", "ddddocr", "onnxruntime", "Crypto"]
    for m in mods:
        try:
            mod = __import__(m)
            out("  %-12s %s" % (m, getattr(mod, "__version__", "ok")))
        except Exception as e:
            out("  %-12s FAIL %s" % (m, e))
    try:
        import captcha_solver as CS
        out("  captcha_solver ok, fonts=%d" % len(CS.FONTS))
        for f in CS.FONTS:
            out("    %s %s" % (os.path.exists(f), f))
        d = CS.det()
        import numpy as np
        img = np.full((155, 310, 3), 255, dtype=np.uint8)
        r = d.detection(img)
        out("  ddddocr detect ok, boxes=%s" % (len(r.get("boxes") or []) if isinstance(r, dict) else r))
    except Exception as e:
        out("  ddddocr backend off: %s" % type(e).__name__)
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


def menu():
    c = load_cfg()
    apply_cfg(c)
    while True:
        hr("=")
        out("  工学云 / 蘑菇丁 助手  v%s" % VERSION)
        out("  配置 %s" % CFG_PATH)
        out("  交流群 %s" % GROUP)
        out("  联系   %s" % MAIL)
        hr("=")
        out("  1  登录（全部启用账号）")
        out("  2  获取数据（计划/岗位/今日记录/报告规则/地址）")
        out("  3  自动打卡")
        out("  4  周报")
        out("  5  日报")
        out("  6  月报")
        out("  7  AI 大模型设置")
        out("  8  账号管理")
        out("  9  清理运行残留")
        out(" 10  同步真实坐标（从本月打卡记录回填 config.json）")
        out(" 11  Web 控制台（本机浏览器 http://127.0.0.1:8765）")
        out(" 12  验证码测试（离线识图）")
        out("  0  退出")
        hr("=")
        k = input("选择: ").strip()
        us = M.users(None)
        if k == "1":
            if not us:
                out("[!] 没有启用账号，先到 8 账号管理")
                continue
            do_login(us)
        elif k == "2":
            if not us:
                out("[!] 没有启用账号")
                continue
            do_data(us)
        elif k == "3":
            if not us:
                out("[!] 没有启用账号")
                continue
            out("1 上班  2 下班  3 按排程判定一次  4 常驻守护  5 只判定不提交")
            m = input("选择: ").strip()
            if m == "1":
                do_punch(us, "in")
            elif m == "2":
                do_punch(us, "out")
            elif m == "3":
                do_punch(us, "auto")
            elif m == "4":
                do_daemon(us)
            elif m == "5":
                do_punch(us, "auto", dry=True)
        elif k in ("4", "5", "6"):
            if not us:
                out("[!] 没有启用账号")
                continue
            rt = {"4": "week", "5": "day", "6": "month"}[k]
            do_report(us, rt)
        elif k == "7":
            menu_ai(c)
        elif k == "8":
            menu_accounts(c)
            save_cfg(c)
        elif k == "10":
            if not us:
                out("[!] 没有启用账号")
                continue
            syncaddr(us, write=True)
        elif k == "11":
            web_console()
        elif k == "12":
            media_captcha()
        elif k == "9":
            cleanup()
        elif k == "0":
            return
        else:
            out("[?] 无此选项")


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
