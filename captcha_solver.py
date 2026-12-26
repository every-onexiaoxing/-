#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import io, json, math, itertools, base64, sys, time
import cv2, numpy as np
from PIL import Image, ImageDraw, ImageFont
import ddddocr

import gxy_v6 as g

FONTS = [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf",
         r"C:\Windows\Fonts\simsun.ttc", r"C:\Windows\Fonts\simkai.ttf",
         r"C:\Windows\Fonts\msyhbd.ttc"]
N = 48
ANGLES = range(-30, 31, 6)

_det = None
def det():
    global _det
    if _det is None:
        _det = ddddocr.DdddOcr(det=True, show_ad=False)
    return _det


_tpl_cache = {}
def tpl(ch):
    if ch in _tpl_cache:
        return _tpl_cache[ch]
    out = []
    for fp in FONTS:
        for size in (28, 32, 36, 40):
            try:
                f = ImageFont.truetype(fp, size)
            except Exception:
                continue
            bb = f.getbbox(ch)
            w, h = bb[2] - bb[0], bb[3] - bb[1]
            if w < 4 or h < 4:
                continue
            canvas = Image.new("L", (w + 8, h + 8), 0)
            ImageDraw.Draw(canvas).text((4 - bb[0], 4 - bb[1]), ch, fill=255, font=f)
            a = np.array(canvas)
            a = norm(a)
            out.append(a)
    _tpl_cache[ch] = out
    return out

def norm(gray):

    ys, xs = np.where(gray > 40)
    if not len(ys):
        return None
    a = gray[ys.min():ys.max()+1, xs.min():xs.max()+1]
    h, w = a.shape
    m = max(h, w)
    top = (m - h) // 2; left = (m - w) // 2
    a = np.pad(a, ((top, m - h - top), (left, m - w - left)), mode="constant")
    a = cv2.resize(a, (N, N), interpolation=cv2.INTER_AREA)
    b = (a > 60).astype(np.uint8)
    dt = cv2.distanceTransform((1 - b).astype(np.uint8), cv2.DIST_L2, 3)
    return b, dt

def chamfer(a, b):

    ma, da = a; mb, db = b
    if ma.sum() == 0 or mb.sum() == 0:
        return 0.0
    d1 = da[mb > 0].mean()
    d2 = db[ma > 0].mean()
    return 1.0 / (1.0 + (d1 + d2) / 2.0)

def rotate_mask(mask, ang):
    h, w = mask.shape
    M = cv2.getRotationMatrix2D((w / 2, h / 2), ang, 1.0)
    r = cv2.warpAffine((mask * 255).astype(np.uint8), M, (w, h),
                       flags=cv2.INTER_NEAREST, borderValue=0)
    return norm(r.astype(np.float32))


def _det_multi(img_bgr):
    out = []
    for sc in (1.0, 1.5, 2.0):
        im = img_bgr if sc == 1.0 else cv2.resize(img_bgr, None, fx=sc, fy=sc,
                                                  interpolation=cv2.INTER_CUBIC)
        ok, buf = cv2.imencode(".png", im)
        for x1, y1, x2, y2 in det().detection(buf.tobytes()):
            out.append((int(x1 / sc), int(y1 / sc), int(x2 / sc), int(y2 / sc)))
    keep = []
    for b in sorted(out, key=lambda t: -(t[2]-t[0])*(t[3]-t[1])):
        dup = False
        for k in keep:
            ix = max(0, min(b[2], k[2]) - max(b[0], k[0]))
            iy = max(0, min(b[3], k[3]) - max(b[1], k[1]))
            inter = ix * iy
            a1 = (b[2]-b[0])*(b[3]-b[1]); a2 = (k[2]-k[0])*(k[3]-k[1])
            if inter / max(1, min(a1, a2)) > 0.5:
                dup = True; break
        if not dup:
            keep.append(b)
    return keep

def candidates(img_bgr):
    boxes = _det_multi(img_bgr)
    H, W = img_bgr.shape[:2]
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    sat = hsv[:, :, 1]
    out = []
    for x1, y1, x2, y2 in boxes:
        w, h = x2 - x1, y2 - y1
        if not (12 <= w <= 72 and 12 <= h <= 72):
            continue
        if x1 < 2 or y1 < 2 or x2 > W - 2 or y2 > H - 26:
            continue
        pad = 2
        sub = img_bgr[max(0, y1-pad):y2+pad, max(0, x1-pad):x2+pad]
        subsat = sat[max(0, y1-pad):y2+pad, max(0, x1-pad):x2+pad]
        gray = subsat.astype(np.float32)
        if gray.max() < 60:
            gray = cv2.cvtColor(sub, cv2.COLOR_BGR2GRAY).astype(np.float32)
        g2 = norm(gray)
        if g2 is None:
            continue
        out.append({"box": (x1, y1, x2, y2),
                    "center": ((x1 + x2) // 2, (y1 + y2) // 2),
                    "feat": g2})
    return out


def solve(img_bgr, words):
    cands = candidates(img_bgr)
    if len(cands) < len(words):
        return None, cands, {}

    score = np.zeros((len(words), len(cands)))
    for wi, w in enumerate(words):
        tl = tpl(w)
        for ci, c in enumerate(cands):
            best = 0.0
            for ang in ANGLES:
                f = rotate_mask(c["feat"][0], ang)
                if f is None:
                    continue
                for t in tl:
                    s = chamfer(f, t)
                    if s > best:
                        best = s
            score[wi, ci] = best

    best_assign, best_sum = None, -1
    idx = range(len(cands))
    for combo in itertools.permutations(idx, len(words)):
        s = sum(score[wi, combo[wi]] for wi in range(len(words)))
        if s > best_sum:
            best_sum, best_assign = s, combo
    pts = [cands[best_assign[wi]]["center"] for wi in range(len(words))]
    detail = {words[wi]: {"center": pts[wi],
                          "score": round(float(score[wi, best_assign[wi]]), 3)}
              for wi in range(len(words))}
    return pts, cands, detail


def crack(token, uid, plan_id, rolekey="student", tries=8, verbose=True):
    for i in range(tries):
        r = g.post("/attendence/clock/v1/get", {"planId": plan_id, "t": g.ts()},
                   token, uid, rolekey)
        if "验证失败数过多" in str(r.get("msg", "")):
            print("[!] fail counter tripped, cooldown needed: %s" % r)
            open("captcha_cooldown.txt", "w").write(time.strftime("%Y-%m-%d %H:%M:%S"))
            return {"blocked": r}
        d = r.get("data") or {}
        if not d.get("secretKey"):
            raise RuntimeError("fetch challenge failed: %s" % r)
        words = d.get("wordList") or []
        raw = base64.b64decode(d["originalImageBase64"])
        open("cap/cur.png", "wb").write(raw)
        img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)

        pts, cands, detail = solve(img, words)
        if verbose:
            print("[%d] words=%s cands=%d pts=%s" % (i + 1, words, len(cands), pts))
            for k, v in (detail or {}).items():
                print("     %s %s" % (k, v))
        if not pts:
            continue
        res = g.clock_check(pts, d["secretKey"], d.get("token"), "clickWord",
                            token=token, uid=uid, rolekey=rolekey)
        ok = res.get("code") == 200 and (res.get("data") or {}).get("result") is True
        if verbose:
            print("     ->", json.dumps(res, ensure_ascii=False)[:160])
        if ok:
            return {"attempt": i + 1, "words": words, "points": pts,
                    "resp": res, "detail": detail}
    return None

if __name__ == "__main__":
    s = json.load(open("session.json", encoding="utf-8"))
    P = sys.argv[1] if len(sys.argv) > 1 else ""
    if not P:
        raise SystemExit("usage: pass planId as the first argument")
    out = crack(s["token"], s["userId"], P, s.get("roleKey", "student"))
    print("\nRESULT:", json.dumps(out, ensure_ascii=False)[:600] if out else "all failed")
