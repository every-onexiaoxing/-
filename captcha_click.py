#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import io, sys, json, base64
import cv2, numpy as np
from PIL import Image, ImageDraw, ImageFont
import ddddocr

import gxy_v6 as g

FONTS = [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf",
         r"C:\Windows\Fonts\simsun.ttc"]
IMG = "clock_captcha.png"
STATE = "captcha_state.json"

_det = None
_rec = None
def ocr():
    global _det, _rec
    if _det is None:
        _det = ddddocr.DdddOcr(det=True, show_ad=False)
        _rec = ddddocr.DdddOcr(show_ad=False)
    return _det, _rec


def get_challenge(token, uid, plan_id, rolekey="student"):
    r = g.post("/attendence/clock/v1/get", {"planId": plan_id, "t": g.ts()},
               token, uid, rolekey)
    d = r.get("data") or {}
    if not d.get("secretKey"):
        raise RuntimeError("no captcha issued: %s" % r)
    raw = base64.b64decode(d["originalImageBase64"])
    open(IMG, "wb").write(raw)
    st = {"secretKey": d["secretKey"], "token": d.get("token"),
          "wordList": d.get("wordList"), "captchaType": "clickWord"}
    json.dump(st, open(STATE, "w", encoding="utf-8"), ensure_ascii=False)
    return st


def _render_set(ch, n=48):
    outs = []
    for fp in FONTS:
        try:
            f = ImageFont.truetype(fp, n)
        except Exception:
            continue
        bb = f.getbbox(ch)
        w, h = bb[2] - bb[0], bb[3] - bb[1]
        if w < 3 or h < 3:
            continue
        c = Image.new("L", (w + 6, h + 6), 0)
        ImageDraw.Draw(c).text((3 - bb[0], 3 - bb[1]), ch, fill=255, font=f)
        a = np.array(c)
        ys, xs = np.where(a > 128)
        if not len(ys):
            continue
        a = a[ys.min():ys.max()+1, xs.min():xs.max()+1]
        a = cv2.resize(a, (n, n), interpolation=cv2.INTER_AREA)
        outs.append((a > 110).astype(np.uint8))
    return outs

def _box_mask(img, box, sat):
    x1, y1, x2, y2 = box
    x1, y1 = max(0, x1 - 2), max(0, y1 - 2)
    x2, y2 = min(img.shape[1], x2 + 2), min(img.shape[0], y2 + 2)
    m = (sat[y1:y2, x1:x2] > 90).astype(np.uint8) * 255
    if m.sum() < 200:
        m = cv2.Canny(img[y1:y2, x1:x2], 80, 160)
    ys, xs = np.where(m > 0)
    if not len(ys):
        return None
    m = m[ys.min():ys.max()+1, xs.min():xs.max()+1]
    m = cv2.resize(m, (48, 48), interpolation=cv2.INTER_AREA)
    return (m > 90).astype(np.uint8)

def solve_points(words):
    raw = open(IMG, "rb").read()
    img = cv2.imread(IMG)
    sat = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)[:, :, 1]
    det, rec = ocr()
    boxes = det.detection(raw)


    cands = []
    for b in boxes:
        x1, y1, x2, y2 = b
        crop = Image.open(io.BytesIO(raw)).convert("RGB").crop((x1, y1, x2, y2))
        buf = io.BytesIO(); crop.save(buf, format="PNG")
        ch = rec.classification(buf.getvalue())
        cands.append((((x1 + x2) // 2, (y1 + y2) // 2), ch, b))


    tpl = {w: _render_set(w) for w in words}
    scored = []
    for c, ch, b in cands:
        m = _box_mask(img, b, sat)
        if m is None:
            continue
        sc = {}
        for w, tl in tpl.items():
            sc[w] = max(((m & t).sum() / max(1, (m | t).sum())) for t in tl)
        scored.append({"center": c, "ocr": ch, "box": b, "iou": sc})

    picked = {}

    for s in scored:
        if s["ocr"] in words and s["ocr"] not in picked:
            picked[s["ocr"]] = s

    for w in words:
        if w in picked:
            continue
        best = max(scored, key=lambda s: s["iou"].get(w, 0), default=None)
        if best and best["iou"].get(w, 0) > 0.25 and best["center"] not in [p["center"] for p in picked.values()]:
            picked[w] = best
    missing = [w for w in words if w not in picked]
    return picked, missing, scored

def submit(points, st=None, sess=None):
    st = st or json.load(open(STATE, encoding="utf-8"))
    sess = sess or json.load(open("session.json", encoding="utf-8"))
    return g.clock_check(points, st["secretKey"], st["token"], "clickWord",
                         token=sess["token"], uid=sess["userId"],
                         rolekey=sess.get("roleKey", "student"))

# ---------------------------------------------------------------- CLI
def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "solve"
    s = json.load(open("session.json", encoding="utf-8"))
    T, U, R = s["token"], s["userId"], s.get("roleKey", "student")
    P = sys.argv[2] if len(sys.argv) > 2 else ""
    if not P:
        raise SystemExit("usage: pass planId as the second argument")

    if cmd == "get":
        print(json.dumps(get_challenge(T, U, P, R), ensure_ascii=False, indent=2))
        return

    if cmd == "submit":
        pts = [tuple(map(int, p.split(","))) for p in sys.argv[2].split(";")]
        print(json.dumps(submit(pts), ensure_ascii=False)); return

    if cmd == "solve":
        st = get_challenge(T, U, P, R)
        words = st["wordList"]
        picked, missing, scored = solve_points(words)
        for w in words:
            if w in picked:
                x, y = picked[w]["center"]
                print("%s -> (%d,%d)  ocr=%s  iou=%.2f" %
                      (w, x, y, picked[w]["ocr"], picked[w]["iou"].get(w, 0)))
            else:
                print("%s -> not located" % w)
        if missing:
            print("\nmissing:", missing, "\nrun after visual check: python captcha_click.py submit \"x1,y1;x2,y2;x3,y3\"")
            return
        pts = [picked[w]["center"] for w in words]
        print("\npoints:", pts)
        print("submit:", json.dumps(submit(pts), ensure_ascii=False))

if __name__ == "__main__":
    main()
