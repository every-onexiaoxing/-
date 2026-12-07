#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import json, random, time, urllib.request, datetime

import gxy_v6 as G


OPENING = [
    "本周在{dept}继续跟随{teacher}师傅参与{job}相关的现场作业，整体节奏稳定。",
    "这一周主要围绕{job}展开，岗位工作已逐步进入熟练状态。",
    "本周在{company}{dept}参与{job}工作，出勤正常，任务按计划推进。",
]
BODY = [
    "具体完成了{task1}，并按师傅要求做好过程记录与工具清点。",
    "协助完成{task2}，过程中重点注意了电气安全规范与作业票制度。",
    "参与了{task3}，对设备的结构和接线方式有了更直观的认识。",
    "配合班组完成日常巡检，记录了{task4}等异常情况并及时上报。",
    "整理并归档了本周的{task5}，便于后续查阅和交接。",
]
TASKS = [
    "配电柜内断路器与接触器的装配", "电缆桥架的敷设与线号标识",
    "电动机控制回路的接线检查", "现场配电箱的清洁与紧固",
    "照明回路的故障排查", "电表与互感器的安装辅助",
    "设备接地电阻的测量配合", "施工图纸的识读与现场比对",
    "工具与备件的出入库登记", "安全工器具的定期检查",
]
GAIN = [
    "通过本周的实践，对{job}的作业流程理解更清晰，能独立完成简单工序。",
    "在师傅指导下纠正了{weak}方面的操作习惯，规范性明显提高。",
    "学会了用万用表判断{measure}，比课堂上更直观。",
    "对现场安全管理的要求有了切身体会，进现场前会主动检查防护用品。",
]
WEAK = [
    "图纸识读速度偏慢", "接线工艺不够规整", "工具使用熟练度不足",
    "对部分设备型号不熟悉", "作业记录书写不够完整",
]
NEXT = [
    "下周计划继续跟进{task_next}，争取在师傅监督下独立完成一次完整工序。",
    "下周准备重点练习{weak}，并补充记录设备铭牌参数以便对照学习。",
    "下周将配合班组完成{task_next}，同时整理本月的工作照片与台账。",
]
MEASURE = ["线路通断", "线圈好坏", "电压是否正常", "接触器吸合情况"]

DAILY_OPEN = [
    "今日在{dept}跟随{teacher}师傅完成{job}相关作业，出勤正常。",
    "今天的主要任务是{job}的现场配合，整体进展顺利。",
]
DAILY_BODY = [
    "上午参与{task1}，下午协助{task2}，两个环节都按要求做了安全确认。",
    "全天配合班组进行{task1}，中间处理了一次{task3}的小问题。",
    "上午整理{task1}，下午跟师傅到现场学习{task2}的实际操作。",
]
DAILY_END = [
    "今日收获是对{job}的具体工序有了更清楚的认识。",
    "今天发现自己对{weak}还不够熟练，明天注意加强。",
    "收工前完成了工具清点与场地清理，未发生安全问题。",
]

MONTH_OPEN = [
    "本月在{company}{dept}实习，岗位为{job}，累计出勤{workdays}天。",
    "本月整体围绕{job}展开，从生疏到能配合师傅完成常规作业。",
]
MONTH_BODY = [
    "月初主要熟悉现场环境与安全规程，完成{task1}等基础工作；",
    "月中开始参与{task2}，在师傅指导下逐步承担更具体的工序；",
    "月末配合完成{task3}，并对本月的工作记录与台账做了整理。",
]
MONTH_END = [
    "本月最大的进步是{weak}方面有所改善，但仍需继续练习。",
    "下月计划在{job}的独立操作上多下功夫，同时准备实习阶段总结材料。",
]


def _pick(bank, seed):
    r = random.Random(seed)
    return r.choice(bank)


def _ctx(u, job, plan):
    jc = (job or {}).get("jobContent") or ""

    r = random.Random((u.get("phone", "") + jc)[:40])
    pool = TASKS[:]
    r.shuffle(pool)
    t1, t2, t3, t4, t5, tn = pool[:6]
    return {
        "dept": (job or {}).get("office") or "工程部",
        "teacher": (job or {}).get("compTeaName") or "带教师傅",
        "job": ((job or {}).get("jobName") or "所在") + "岗位",
        "company": ((job or {}).get("practiceCompanyEntity") or {}).get("companyName") or "实习单位",
        "plan": (plan or {}).get("planName") or "",
        "workdays": "22",
        "task1": t1, "task2": t2, "task3": t3,
        "task4": t4, "task5": t5, "task_next": tn,
        "weak": _pick(WEAK, (jc or "") + "w"),
        "measure": _pick(MEASURE, (jc or "") + "m"),
        "jobContent": jc[:80],
    }


def _fill(bank, ctx, seed, n):
    out = []
    r = random.Random(seed)
    pool = bank[:]
    r.shuffle(pool)
    for t in pool[:n]:
        try:
            out.append(t.format(**ctx))
        except KeyError:
            out.append(t)
    return out


def gen_week(ctx, seed):
    parts = [_pick(OPENING, seed + "o").format(**ctx)]
    parts += _fill(BODY, ctx, seed + "b", 3)
    parts.append(_pick(GAIN, seed + "g").format(**ctx))
    parts += _fill(NEXT, ctx, seed + "n", 1)
    head = "本周实习周报\n\n"
    body = "\n".join(parts)
    tail = "\n\n下周将继续严格遵守实习单位的安全管理规定，按时完成师傅安排的各项任务。"
    return head + body + tail


def gen_day(ctx, seed):
    parts = [_pick(DAILY_OPEN, seed + "o").format(**ctx)]
    parts += _fill(DAILY_BODY, ctx, seed + "b", 2)
    parts.append(_pick(DAILY_END, seed + "e").format(**ctx))
    return "今日实习日报\n\n" + "\n".join(parts)


def gen_month(ctx, seed):
    parts = [_pick(MONTH_OPEN, seed + "o").format(**ctx)]
    parts += _fill(MONTH_BODY, ctx, seed + "b", 2)
    parts.append(_pick(MONTH_END, seed + "e").format(**ctx))
    return "本月实习月报\n\n" + "\n".join(parts)


GEN = {"week": gen_week, "day": gen_day, "month": gen_month}


# ---------------------------------------------------------------- LLM
def gen_llm(ctx, rtype, cfg):
    llm = (cfg.get("report") or {}).get("llm") or {}
    if not llm.get("url") or not llm.get("key"):
        return None
    label = {"week": "周报", "day": "日报", "month": "月报"}[rtype]
    prompt = ("你是高职院校实习学生，请写一篇%s。岗位：%s，单位：%s，部门：%s，"
              "主要工作：%s。要求 400~600 字，分工作内容、学习收获、存在问题、"
              "下一步计划四部分，语气朴实，不要标题以外的格式标记。"
              % (label, ctx["job"], ctx["company"], ctx["dept"], ctx["jobContent"]))
    body = json.dumps({
        "model": llm.get("model", "gpt-4o-mini"),
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.8,
    }).encode()
    req = urllib.request.Request(llm["url"].rstrip("/") + "/chat/completions",
                                 data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", "Bearer " + llm["key"])
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            j = json.loads(r.read().decode())
        return j["choices"][0]["message"]["content"].strip()
    except Exception:
        return None


def period(rtype, sess, uid, pid, rolekey):
    d = datetime.date.today()
    if rtype == "week":
        ws = G.weeks(sess["token"], uid, pid, rolekey).get("data") or []
        if ws:
            cur = ws[0]
            return {"title": cur["weeks"], "weeks": cur["weeks"],
                    "startTime": cur["startTime"], "endTime": cur["endTime"]}
        start = d - datetime.timedelta(days=d.weekday())
        return {"title": "第1周", "weeks": "第1周",
                "startTime": start.strftime("%Y-%m-%d 00:00:00"),
                "endTime": (start + datetime.timedelta(days=6)).strftime("%Y-%m-%d 23:59:59")}
    if rtype == "day":
        return {"title": d.strftime("%Y年%m月%d日"), "weeks": None,
                "startTime": d.strftime("%Y-%m-%d 00:00:00"),
                "endTime": d.strftime("%Y-%m-%d 23:59:59")}
    # month
    first = d.replace(day=1)
    nxt = (first + datetime.timedelta(days=32)).replace(day=1)
    last = nxt - datetime.timedelta(days=1)
    return {"title": first.strftime("%Y年%m月"), "weeks": None,
            "yearmonth": first.strftime("%Y-%m"),
            "startTime": first.strftime("%Y-%m-%d 00:00:00"),
            "endTime": last.strftime("%Y-%m-%d 23:59:59")}


def build(u, sess, pid, rtype="week", custom=None):
    rolekey = u.get("rolekey", "student")
    job = (G.job(sess["token"], sess["userId"], pid, rolekey).get("data") or {})
    plan = {}
    try:
        ps = G.plan(sess["token"], sess["userId"], rolekey).get("data") or []
        plan = ps[0] if ps else {}
    except Exception:
        pass
    ctx = _ctx(u, job, plan)
    per = period(rtype, sess, uid=sess["userId"], pid=pid, rolekey=rolekey)
    seed = "%s|%s|%s" % (u.get("phone", ""), rtype, per.get("title", ""))

    text = None
    if custom:
        text = custom
    else:
        if (u.get("report") or {}).get("style") == "llm":
            text = gen_llm(ctx, rtype, u)
        if not text:
            text = GEN[rtype](ctx, seed)


    min_len = (u.get("report") or {}).get("min_len", 300)
    pads = [
        "\n\n以上为本周工作记录，如有不足之处请老师指正。",
        "\n\n实习期间将持续按要求记录工作过程，配合学校与企业的检查。",
        "\n\n后续会继续加强安全规范学习，保证实习期间不发生违章操作。",
    ]
    i = 0
    while len(text) < min_len and i < len(pads):
        text += pads[i]; i += 1

    meta = {"title": per["title"], "startTime": per["startTime"],
            "endTime": per["endTime"], "weeks": per.get("weeks"),
            "yearmonth": per.get("yearmonth")}
    return text, meta


def fill_form(token, uid, pid, rtype, rolekey="student"):

    ft = {"day": 7, "week": 8, "month": 9}[rtype]
    fields = G.paper_form(token, uid, ft, rolekey) or []
    out = []
    for f in fields:
        g = dict(f)
        opts = g.get("options") or g.get("formFieldOptions") or []
        if opts:
            g["value"] = opts[0].get("value") if isinstance(opts[0], dict) else opts[0]
        else:
            g["value"] = g.get("value") or "b"
        out.append(g)
    return out


if __name__ == "__main__":
    import sys
    import mgd_auto as MA
    u = MA.users()[0]
    s = MA.session(u)
    pid = MA.ensure_plan(u, s)
    t, m = build(u, s, pid, sys.argv[1] if len(sys.argv) > 1 else "week")
    print(m)
    print(t)
