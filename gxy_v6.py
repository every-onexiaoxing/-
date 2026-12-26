#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import sys, json, time, uuid, hashlib, argparse, urllib.request, urllib.error

HOST = "https://api.moguding.net:9000"
AES_KEY = b"23DbtQHR2UMbH6mJ"
SALT = "3478cbbc33f84bd00d75d7dfa69e0daa"
UA = "Dart/2.17 (dart:io)"
APP_VER = "5.46.6"


def _aes():
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad, unpad
    return AES, pad, unpad

def aes_hex(s: str, key: bytes = AES_KEY) -> str:
    AES, pad, _ = _aes()
    return AES.new(key, AES.MODE_ECB).encrypt(pad(str(s).encode(), 16)).hex()

def aes_unhex(h: str, key: bytes = AES_KEY) -> str:
    AES, _, unpad = _aes()
    return unpad(AES.new(key, AES.MODE_ECB).decrypt(bytes.fromhex(h)), 16).decode()

def aes_b64(s: str, key: bytes) -> str:

    import base64
    AES, pad, _ = _aes()
    return base64.b64encode(AES.new(key, AES.MODE_ECB).encrypt(pad(str(s).encode(), 16))).decode()

def sign(*args) -> str:
    return hashlib.md5(("".join(str(a) for a in args) + SALT).encode()).hexdigest()

def ts() -> str:
    return aes_hex(int(time.time() * 1000))

# ---------------------------------------------------------------- HTTP
def post(path, body, token=None, uid=None, rolekey=None, sg=None, timeout=15):
    req = urllib.request.Request(HOST + path, data=json.dumps(body).encode(), method="POST")
    req.add_header("Content-Type", "application/json; charset=utf-8")
    req.add_header("User-Agent", UA)
    req.add_header("Accept-Encoding", "gzip")
    if token:   req.add_header("authorization", token)
    if uid:     req.add_header("userid", str(uid))
    if rolekey: req.add_header("rolekey", rolekey)
    if sg:      req.add_header("sign", sg)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            txt = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        txt = e.read().decode("utf-8", "replace")
    try:
        return json.loads(txt)
    except Exception:
        return {"_raw": txt}


def _edge_map(gray):
    """Sobel 梯度幅值，替代 cv2.Canny 做滑块边缘匹配。"""
    import numpy as np
    gx = np.zeros_like(gray)
    gy = np.zeros_like(gray)
    gx[:, 1:-1] = gray[:, 2:] - gray[:, :-2]
    gy[1:-1, :] = gray[2:, :] - gray[:-2, :]
    return np.hypot(gx, gy)


def _ncc_match(bg, tpl):
    """归一化互相关模板匹配（FFT 卷积 + 积分图），返回 (x, y, score)。"""
    import numpy as np
    H, W = bg.shape
    h, w = tpl.shape
    if h > H or w > W:
        return None
    t = tpl - tpl.mean()
    t_norm = np.sqrt((t * t).sum())
    if t_norm == 0:
        return None
    fh, fw = H + h, W + w
    corr = np.fft.irfft2(
        np.fft.rfft2(bg, (fh, fw)) * np.fft.rfft2(t[::-1, ::-1], (fh, fw)),
        (fh, fw))[h - 1:H, w - 1:W]

    def integral(a):
        return np.pad(a.cumsum(0).cumsum(1), ((1, 0), (1, 0)))

    s1 = integral(bg)
    s2 = integral(bg * bg)
    n = float(h * w)
    local_sum = s1[h:, w:] - s1[:-h, w:] - s1[h:, :-w] + s1[:-h, :-w]
    local_sq = s2[h:, w:] - s2[:-h, w:] - s2[h:, :-w] + s2[:-h, :-w]
    var = np.maximum(local_sq - local_sum * local_sum / n, 0.0)
    denom = np.sqrt(var) * t_norm
    score = np.divide(corr, denom, out=np.zeros_like(corr), where=denom > 0)
    y, x = np.unravel_index(int(np.argmax(score)), score.shape)
    return int(x), int(y), float(score[y, x])


def solve_slider(jigsaw_b64, bg_b64):
    """滑块缺口定位：PIL 解码 + 边缘归一化互相关，不依赖 OpenCV。

    exe 已打包 numpy/Pillow，登录滑块可自动识别；依赖缺失时返回 None，
    由调用方回落到手动输入 slider_x。
    """
    import base64, io, struct
    try:
        import numpy as np
        from PIL import Image
    except Exception:
        return None
    try:
        tpl_img = Image.open(io.BytesIO(base64.b64decode(jigsaw_b64))).convert("RGBA")
        bg_img = Image.open(io.BytesIO(base64.b64decode(bg_b64))).convert("RGB")
    except Exception:
        return None
    alpha = np.asarray(tpl_img)[:, :, 3]
    ys, xs = np.where(alpha > 10)
    off_x = 0
    if len(xs) and (xs.max() - xs.min() + 1 < tpl_img.width or
                    ys.max() - ys.min() + 1 < tpl_img.height):
        off_x = int(xs.min())
        tpl_img = tpl_img.crop((int(xs.min()), int(ys.min()),
                                int(xs.max()) + 1, int(ys.max()) + 1))
    tpl = _edge_map(np.asarray(tpl_img.convert("L"), dtype=np.float64))
    bg = _edge_map(np.asarray(bg_img.convert("L"), dtype=np.float64))
    hit = _ncc_match(bg, tpl)
    if hit is None:
        return None
    x, _y, _score = hit
    raw = base64.b64decode(jigsaw_b64)
    png_w = struct.unpack(">I", raw[16:20])[0] if raw[:8] == b"\x89PNG\r\n\x1a\n" else tpl_img.width
    dist = round(float(x - off_x), 1)  # 与旧版公式等价：max_loc + w/2 - png_w/2，w==png_w
    return json.dumps({"x": dist, "y": 5}, separators=(",", ":"))


def _ask_slider():
    import sys
    msg = ("slider auto-solve unavailable: open the slider image, read the gap x in pixels "
           "(image width 310), or put captcha.slider_x into config.json")
    if not sys.stdin or not sys.stdin.isatty():
        raise RuntimeError(msg)
    print(msg)
    while True:
        v = input("slider x: ").strip()
        try:
            return float(v)
        except Exception:
            print("number only")


def captcha(token_get=None, manual_x=None):

    info = post("/session/captcha/v1/get",
                {"clientUid": uuid.uuid4().hex, "captchaType": "blockPuzzle"})
    if info.get("code") != 200:
        raise RuntimeError("captcha fetch failed: %s" % info)
    d = info["data"]
    sk = d["secretKey"]
    if manual_x is not None:
        point = json.dumps({"x": float(manual_x), "y": 5}, separators=(",", ":"))
    else:
        point = solve_slider(d["jigsawImageBase64"], d["originalImageBase64"])
        if point is None:
            manual_x = _ask_slider()
            point = json.dumps({"x": float(manual_x), "y": 5}, separators=(",", ":"))
    chk = post("/session/captcha/v1/check", {
        "pointJson": aes_b64(point, sk.encode()),
        "token": d["token"],
        "captchaType": "blockPuzzle",
    })

    if not (chk.get("code") == 200 and chk.get("data", {}).get("result") is True):
        raise RuntimeError("slider check failed: %s" % chk)
    return aes_b64(d["token"] + "---" + point, sk.encode())


def login(phone, password, manual_x=None, retries=3):

    cap = captcha(manual_x=manual_x)
    body = {
        "phone": aes_hex(phone),
        "password": aes_hex(password),
        "captcha": cap,
        "loginType": "android",
        "uuid": uuid.uuid4().hex,
        "device": "android",
        "version": APP_VER,
        "t": ts(),
    }
    r = post("/session/user/v6/login", body)
    if r.get("code") != 200:
        raise RuntimeError("login failed: %s" % r)
    return json.loads(aes_unhex(r["data"]))

def plan(token, uid, rolekey="student"):
    r = post("/practice/plan/v3/getPlanByStu",
             {"pageSize": 999999, "t": ts()},
             token, uid, rolekey, sign(uid, rolekey))
    return r

def job(token, uid, plan_id, rolekey="student"):
    return post("/practice/job/v4/infoByStu", {"planId": plan_id, "t": ts()},
                token, uid, rolekey, sign(uid, rolekey))

def clock(token, uid, plan_id, ctype="START", device="android", loc=None,
          desc="", rolekey="student"):

    loc = loc or {}
    address = loc.get("address", "")
    data = {
        "distance": None, "content": None, "lastAddress": None,
        "lastDetailAddress": loc.get("lastDetailAddress"),
        "attendanceId": None, "country": loc.get("country", "中国"),
        "createBy": None,
        "createTime": time.strftime("%Y-%m-%d %H:%M:%S"),
        "description": desc or None, "device": device,
        "images": None, "isDeleted": None, "isReplace": None,
        "modifiedBy": None, "modifiedTime": None, "schoolId": None,
        "state": "NORMAL", "teacherId": None, "teacherNumber": None,
        "type": ctype, "stuId": None, "planId": plan_id,
        "attendanceType": None, "username": None,
        "attachments": None, "userId": uid,
        "isSYN": None, "studentId": None, "applyState": None,
        "studentNumber": None, "memberNumber": None, "headImg": None,
        "attendenceTime": None, "depName": None, "majorName": None,
        "className": None, "logDtoList": None, "isBeyondFence": None,
        "practiceAddress": None, "tpJobId": None, "t": ts(),
        "address": address,
        "latitude": loc.get("latitude"),
        "longitude": loc.get("longitude"),
        "province": loc.get("province"),
        "city": loc.get("city"),
    }
    sg = sign(device, ctype, plan_id, uid, address)
    return post("/attendence/clock/v6/save", data, token, uid, rolekey, sg)

def record(token, uid, plan_id, rolekey="student"):

    m = time.strftime("%Y-%m")
    return post("/attendence/clock/v2/listSynchro", {
        "planId": plan_id,
        "startTime": m + "-01 00:00:00",
        "endTime": time.strftime("%Y-%m-%d") + " 23:59:59",
        "t": ts(),
    }, token, uid, rolekey)

def weeks(token, uid, plan_id, rolekey="student"):
    return post("/practice/paper/v3/getWeeks1", {"planId": plan_id, "t": ts()},
                token, uid, rolekey)

def paper_form(token, uid, form_type, rolekey="student"):

    r = post("/practice/paper/v2/info", {"formType": form_type, "t": ts()},
             token, uid, rolekey)
    return r.get("data", {}).get("formFieldDtoList", [])

def paper_count(token, uid, plan_id, rtype="week", rolekey="student"):
    r = post("/practice/paper/v2/listByStu", {
        "currPage": 1, "pageSize": 10, "reportType": rtype,
        "planId": plan_id, "t": ts(),
    }, token, uid, rolekey, sign(uid, rolekey, rtype))
    return r

def paper_save(token, uid, plan_id, rtype="week", title="", content="",
               start_time=None, end_time=None, weeks_str=None, yearmonth=None,
               form_fields=None, images=None, rolekey="student", job_id=""):

    fields = form_fields or []
    data = {
        "address": None, "applyId": None, "applyName": None,
        "attachmentList": None, "commentNum": None, "commentContent": None,
        "content": content, "createBy": None, "createTime": None,
        "depName": None, "reject": None,
        "endTime": end_time, "headImg": None,
        "yearmonth": yearmonth, "imageList": images, "isFine": None,
        "latitude": None, "gpmsSchoolYear": None, "longitude": None,
        "planId": plan_id, "planName": None, "reportId": None,
        "reportType": rtype, "reportTime": None, "isOnTime": None,
        "schoolId": None, "startTime": start_time, "state": None,
        "studentId": None, "studentNumber": None, "supportNum": None,
        "title": title, "url": None, "username": None,
        "weeks": weeks_str, "videoUrl": None, "videoTitle": None,
        "attachments": "", "companyName": None, "jobName": None,
        "jobId": job_id, "score": None, "tpJobId": None, "starNum": None,
        "confirmDays": None, "isApply": None, "compStarNum": None,
        "compScore": None, "compComment": None, "compState": None,
        "apply": None, "levelEntity": None,
        "formFieldDtoList": fields, "fieldEntityList": [],
        "feedback": None, "handleWay": None,
        "isWarning": 0, "warningType": None, "t": ts(),
    }
    sg = sign(uid, rtype, plan_id, title)
    return post("/practice/paper/v7/save", data, token, uid, rolekey, sg)


def paper_rule(token, uid, plan_id, rolekey="student"):

    return post("/practice/paper/v1/subRuleStuSubNum",
                {"planId": plan_id, "t": ts()}, token, uid, rolekey)


def clock_captcha(token, uid, plan_id, rolekey="student"):

    r = post("/attendence/clock/v1/get", {"planId": plan_id, "t": ts()},
             token, uid, rolekey)
    d = r.get("data") or {}
    sk, tk = d.get("secretKey"), d.get("token")
    if not sk:
        return None
    if d.get("jigsawImageBase64"):
        point = solve_slider(d["jigsawImageBase64"], d["originalImageBase64"])
        if point is None:
            raise RuntimeError("slider auto-solve failed (numpy/Pillow missing)")
        return {"type": "blockPuzzle", "secretKey": sk, "token": tk,
                "pointJson": aes_b64(point, sk.encode()), "point": point}
    if d.get("wordList"):
        import base64
        open("clock_captcha.png", "wb").write(base64.b64decode(d["originalImageBase64"]))
        return {"type": "clickWord", "secretKey": sk, "token": tk,
                "wordList": d["wordList"], "image": "clock_captcha.png"}
    return {"type": "unknown", "raw": d}

def clock_check(points, secret_key, captcha_token, captcha_type="clickWord",
               token=None, uid=None, rolekey="student"):

    if captcha_type == "clickWord":
        arr = [{"x": x, "y": y} for x, y in points]
        point = json.dumps(arr, separators=(",", ":"))
    else:
        x, y = points[0]
        point = json.dumps({"x": x, "y": y}, separators=(",", ":"))
    return post("/attendence/clock/v1/check", {
        "pointJson": aes_b64(point, secret_key.encode()),
        "token": captcha_token, "captchaType": captcha_type,
    }, token, uid, rolekey)


def today_records(token, uid, plan_id, rolekey="student"):

    d = time.strftime("%Y-%m-%d")
    r = post("/attendence/clock/v1/list", {
        "planId": plan_id, "currPage": 1, "pageSize": 10,
        "startTime": d + " 00:00:00", "endTime": d + " 23:59:59", "t": ts(),
    }, token, uid, rolekey)
    return r.get("data") or []

def today_state(token, uid, plan_id, rolekey="student"):

    recs = today_records(token, uid, plan_id, rolekey)
    types = [x.get("type") for x in recs]
    if "START" in types and "END" in types:
        return "DONE", recs
    if "START" in types:
        return "IN", recs
    return "NONE", recs

def clock_auto(token, uid, plan_id, loc, device="android", rolekey="student",
               in_time="08:30", out_time="17:30", force=None, desc_in="", desc_out=""):

    st, recs = today_state(token, uid, plan_id, rolekey)
    now = time.strftime("%H:%M")
    if force:
        return force, clock(token, uid, plan_id, force, device, loc,
                            desc_in if force == "START" else desc_out, rolekey)
    if st == "NONE":
        if in_time <= now <= out_time:
            return "START", clock(token, uid, plan_id, "START", device, loc,
                                  desc_in, rolekey)
        return None, {"skip": "outside clock-in window, now %s, window %s-%s" % (now, in_time, out_time)}
    if st == "IN":
        if now >= out_time:
            return "END", clock(token, uid, plan_id, "END", device, loc,
                                desc_out, rolekey)
        return None, {"skip": "clocked in, before clock-out (%s)" % out_time}
    return None, {"skip": "both punches already done today"}


# ---------------------------------------------------------------- CLI
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["login", "plan", "job", "clock", "record",
                                    "paper", "weeks", "form", "state", "auto"])
    ap.add_argument("--phone"), ap.add_argument("--pwd")
    ap.add_argument("--token"), ap.add_argument("--uid")
    ap.add_argument("--rolekey", default="student")
    ap.add_argument("--plan")
    ap.add_argument("--type", default="START")
    ap.add_argument("--addr", default="")
    ap.add_argument("--lat", default="")
    ap.add_argument("--lng", default="")
    ap.add_argument("--province", default="")
    ap.add_argument("--city", default="")
    ap.add_argument("--rtype", default="week")
    ap.add_argument("--title", default="")
    ap.add_argument("--content", default="")
    ap.add_argument("--weeks", default="")
    ap.add_argument("--formtype", type=int, default=8)
    ap.add_argument("--x", type=float, help="manual slider distance, skip auto solve")
    ap.add_argument("--in-time", default="08:30")
    ap.add_argument("--out-time", default="17:30")
    a = ap.parse_args()

    if a.cmd == "login":
        u = login(a.phone, a.pwd, manual_x=a.x)
        print(json.dumps(u, ensure_ascii=False, indent=2))
        print("\n# reuse: --token %s --uid %s --rolekey %s" %
              (u.get("token"), u.get("userId"), u.get("roleKey", "student")))
        return

    if a.cmd == "plan":
        print(json.dumps(plan(a.token, a.uid, a.rolekey), ensure_ascii=False, indent=2)[:5000]); return
    if a.cmd == "job":
        print(json.dumps(job(a.token, a.uid, a.plan, a.rolekey), ensure_ascii=False, indent=2)[:3000]); return
    if a.cmd == "clock":
        loc = {"address": a.addr, "latitude": a.lat, "longitude": a.lng,
               "province": a.province, "city": a.city}
        print(json.dumps(clock(a.token, a.uid, a.plan, a.type, loc=loc,
                               rolekey=a.rolekey), ensure_ascii=False, indent=2)); return
    if a.cmd == "state":
        st, recs = today_state(a.token, a.uid, a.plan, a.rolekey)
        print("today state:", st)
        print(json.dumps(recs, ensure_ascii=False, indent=2)[:1500]); return
    if a.cmd == "auto":
        loc = {"address": a.addr, "latitude": a.lat, "longitude": a.lng,
               "province": a.province, "city": a.city}
        t, r = clock_auto(a.token, a.uid, a.plan, loc, rolekey=a.rolekey,
                          in_time=a.in_time, out_time=a.out_time)
        print("action:", t)
        print(json.dumps(r, ensure_ascii=False, indent=2)[:800]); return
    if a.cmd == "record":
        print(json.dumps(record(a.token, a.uid, a.plan, a.rolekey), ensure_ascii=False, indent=2)[:3000]); return
    if a.cmd == "weeks":
        print(json.dumps(weeks(a.token, a.uid, a.plan, a.rolekey), ensure_ascii=False, indent=2)[:3000]); return
    if a.cmd == "form":
        print(json.dumps(paper_form(a.token, a.uid, a.formtype, a.rolekey), ensure_ascii=False, indent=2)); return
    if a.cmd == "paper":
        print(json.dumps(paper_save(a.token, a.uid, a.plan, a.rtype, a.title,
                                    a.content, weeks_str=a.weeks or None,
                                    rolekey=a.rolekey), ensure_ascii=False, indent=2)); return

if __name__ == "__main__":
    main()
