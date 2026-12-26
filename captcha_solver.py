#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ddddocr 点选验证码识别（检测 + OCR 分类），不依赖 OpenCV。

流程（参考 https://github.com/sml2h3/ddddocr ）：
  1. DdddOcr(det=True) 多尺度检测图中所有汉字候选框；
  2. 每个候选框裁剪后用 DdddOcr(ocr=True) 分类，取概率分布，
     并尝试多个旋转角（点选字常带旋转），记录每个目标字在该框的最高概率；
  3. 全排列指派，使目标字与候选框的总概率最大。

ddddocr 的检测引擎内部只用 cv2 做 imdecode/resize，这里在 cv2 缺失时
注入一个基于 PIL/numpy 的最小垫片，这样 exe 不必打包 OpenCV（约省 50 MB），
只带 ddddocr 的检测+旧版 OCR 两个模型、onnxruntime、numpy、Pillow。
"""

import base64
import io
import itertools
import json
import math
import os
import sys
import time
import types

import numpy as np
from PIL import Image

import gxy_v6 as g

ROTATIONS = (0, -15, 15, -30, 30)
_det = None
_ocr = None


# ---------------------------------------------------------------- cv2 垫片
def _install_cv2_shim():
    """cv2 缺失时注入最小垫片，满足 ddddocr 检测引擎的 imdecode/resize。"""
    try:
        import cv2  # noqa: F401
        return False
    except Exception:
        pass
    if "cv2" in sys.modules and getattr(sys.modules["cv2"], "_gxy_shim", False):
        return True
    shim = types.ModuleType("cv2")
    shim._gxy_shim = True
    shim.IMREAD_COLOR = 1
    shim.IMREAD_ANYCOLOR = -1
    shim.INTER_LINEAR = 1
    shim.INTER_CUBIC = 2
    shim.INTER_AREA = 3
    shim.INTER_NEAREST = 0

    def imdecode(buf, flags=1):
        try:
            img = Image.open(io.BytesIO(bytes(buf))).convert("RGB")
        except Exception:
            return None
        # OpenCV 约定 BGR 通道序，ddddocr 检测模型按此训练
        return np.asarray(img)[:, :, ::-1].copy()

    def resize(src, dsize, fx=None, fy=None, interpolation=1):
        h, w = src.shape[:2]
        if dsize:
            nw, nh = int(dsize[0]), int(dsize[1])
        else:
            nw, nh = int(round(w * (fx or 1))), int(round(h * (fy or 1)))
        mode = Image.BILINEAR if interpolation != 0 else Image.NEAREST
        if src.ndim == 3:
            img = Image.fromarray(src[:, :, ::-1].copy())
            return np.asarray(img.resize((nw, nh), mode))[:, :, ::-1].copy()
        img = Image.fromarray(src)
        return np.asarray(img.resize((nw, nh), mode))

    shim.imdecode = imdecode
    shim.resize = resize
    sys.modules["cv2"] = shim
    return True


# 导入本模块即装好垫片，之后任何地方 import ddddocr 都不会因缺 cv2 报错
_install_cv2_shim()


def _ddddocr():
    _install_cv2_shim()
    import ddddocr
    return ddddocr


def det():
    global _det
    if _det is None:
        _det = _ddddocr().DdddOcr(det=True, ocr=False, show_ad=False)
    return _det


def ocr():
    global _ocr
    if _ocr is None:
        _ocr = _ddddocr().DdddOcr(det=False, ocr=True, show_ad=False)
    return _ocr


def available():
    try:
        _ddddocr()
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- 候选框
def _png_bytes(img):
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _det_multi(img):
    """多尺度检测 + IoU 去重，返回原图坐标的候选框。"""
    out = []
    for sc in (1.0, 1.5, 2.0):
        if sc == 1.0:
            im = img
        else:
            im = img.resize((int(img.width * sc), int(img.height * sc)),
                            Image.BICUBIC)
        for box in det().detection(_png_bytes(im)) or []:
            x1, y1, x2, y2 = [float(v) / sc for v in box[:4]]
            out.append((int(x1), int(y1), int(x2), int(y2)))
    keep = []
    for b in sorted(out, key=lambda t: -(t[2] - t[0]) * (t[3] - t[1])):
        dup = False
        for k in keep:
            ix = max(0, min(b[2], k[2]) - max(b[0], k[0]))
            iy = max(0, min(b[3], k[3]) - max(b[1], k[1]))
            inter = ix * iy
            a1 = (b[2] - b[0]) * (b[3] - b[1])
            a2 = (k[2] - k[0]) * (k[3] - k[1])
            if inter / max(1, min(a1, a2)) > 0.5:
                dup = True
                break
        if not dup:
            keep.append(b)
    return keep


def candidates(img):
    boxes = _det_multi(img)
    W, H = img.size
    out = []
    for x1, y1, x2, y2 in boxes:
        w, h = x2 - x1, y2 - y1
        if not (12 <= w <= 72 and 12 <= h <= 72):
            continue
        if x1 < 0 or y1 < 0 or x2 > W or y2 > H:
            continue
        out.append({"box": (x1, y1, x2, y2),
                    "center": ((x1 + x2) // 2, (y1 + y2) // 2)})
    return out


# ---------------------------------------------------------------- OCR 打分
def _word_probs(result, words):
    """从 ddddocr 分类结果提取每个目标字的概率（兼容新旧返回格式）。"""
    probs = {w: 0.0 for w in words}
    if isinstance(result, str):
        for w in words:
            if w and w in result:
                probs[w] = 0.9
        return probs
    if not isinstance(result, dict):
        return probs
    text = result.get("text") or ""
    charset = result.get("charset") or result.get("charsets") or []
    steps = result.get("probabilities") or result.get("probability") or []
    index = {}
    for i, ch in enumerate(charset):
        if ch in probs and ch not in index:
            index[ch] = i
    for step in steps:
        # 新版每步是 [[p0, p1, ...]]，旧版是 [p0, p1, ...]
        row = step
        while isinstance(row, (list, tuple)) and row and isinstance(row[0], (list, tuple)):
            row = row[0]
        if not isinstance(row, (list, tuple)):
            continue
        for w, i in index.items():
            if i < len(row):
                probs[w] = max(probs[w], float(row[i]))
    if not steps:
        for w in words:
            if w and w in text:
                probs[w] = max(probs[w], float(result.get("confidence") or 0.9))
    return probs


def _crop_scores(img, box, words):
    """候选框在多个旋转角下 OCR，返回 {字: 最高概率} 与最佳识别文本。"""
    x1, y1, x2, y2 = box
    pad = 4
    crop = img.crop((max(0, x1 - pad), max(0, y1 - pad),
                     min(img.width, x2 + pad), min(img.height, y2 + pad)))
    best = {w: 0.0 for w in words}
    best_text = ""
    engine = ocr()
    for ang in ROTATIONS:
        if ang:
            im = crop.rotate(ang, expand=True, fillcolor=(255, 255, 255))
        else:
            im = crop
        try:
            r = engine.classification(_png_bytes(im), probability=True)
        except TypeError:
            r = engine.classification(_png_bytes(im))
        got = _word_probs(r, words)
        for w in words:
            if got[w] > best[w]:
                best[w] = got[w]
        if isinstance(r, dict) and r.get("text"):
            if not best_text or max(got.values() or [0]) > 0.5:
                best_text = r["text"]
        if max(best.values() or [0]) > 0.98:
            break
    return best, best_text


def assign(score, n_words, n_cands):
    """全排列指派：score[字][候选] 概率矩阵，返回最佳候选下标元组。"""
    best_assign, best_sum = None, None
    for combo in itertools.permutations(range(n_cands), n_words):
        s = sum(math.log(max(score[wi][combo[wi]], 1e-9)) for wi in range(n_words))
        if best_sum is None or s > best_sum:
            best_sum, best_assign = s, combo
    return best_assign


def solve(img, words):
    """img: PIL.Image；words: 目标字列表。返回 (points, cands, detail)。"""
    if isinstance(img, (bytes, bytearray)):
        img = Image.open(io.BytesIO(bytes(img))).convert("RGB")
    cands = candidates(img)
    if len(cands) < len(words):
        return None, cands, {}
    score = [[0.0] * len(cands) for _ in words]
    for ci, c in enumerate(cands):
        probs, text = _crop_scores(img, c["box"], words)
        c["text"] = text
        for wi, w in enumerate(words):
            score[wi][ci] = probs.get(w, 0.0)
    best = assign(score, len(words), len(cands))
    if best is None:
        return None, cands, {}
    pts = [cands[best[wi]]["center"] for wi in range(len(words))]
    detail = {words[wi]: {"center": pts[wi],
                          "score": round(float(score[wi][best[wi]]), 3),
                          "text": cands[best[wi]].get("text", "")}
              for wi in range(len(words))}
    return pts, cands, detail


# ---------------------------------------------------------------- 直连打卡链路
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
        os.makedirs("cap", exist_ok=True)
        open("cap/cur.png", "wb").write(raw)
        img = Image.open(io.BytesIO(raw)).convert("RGB")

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
