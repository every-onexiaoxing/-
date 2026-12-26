#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unified click-word captcha pipeline.

Backends are tried in order: ddddocr (detection + OCR classification,
bundled in the exe, no OpenCV needed) then captcha_stdlib (pure stdlib).
Every attempt is bounded, clamped and returns a structured result so callers
(console, web panel, mgd_auto.solve_captcha) never have to parse exceptions.
"""

import base64
import os
import tempfile
import time

IMG_W = 310
IMG_H = 155


def backends():
    out = []
    try:
        import captcha_solver as CS
        if CS.available():
            out.append("ddddocr")
    except Exception:
        pass
    try:
        import captcha_stdlib  # noqa: F401
        out.append("stdlib")
    except Exception:
        pass
    return out


def _clamp(pts, w=IMG_W, h=IMG_H):
    out = []
    for p in pts:
        try:
            x, y = float(p[0]), float(p[1])
        except Exception:
            continue
        x = max(0.0, min(x, w - 1.0))
        y = max(0.0, min(y, h - 1.0))
        out.append((int(round(x)), int(round(y))))
    return out


def _norm_words(words):
    if words is None:
        return []
    if isinstance(words, str):
        words = words.split(",")
    return [str(w).strip() for w in words if str(w).strip()]


def _via_ddddocr(b64, words):
    import io
    import captcha_solver as CS
    from PIL import Image
    raw = base64.b64decode(b64)
    try:
        img = Image.open(io.BytesIO(raw)).convert("RGB")
    except Exception:
        raise RuntimeError("image decode failed")
    pts, cands, detail = CS.solve(img, words)
    if not pts:
        raise RuntimeError("no candidate located (cands=%d)" % len(cands or []))
    detail = detail or {}
    sc = min(float(v.get("score", 0.0)) for v in detail.values()) if detail else 0.0
    pts = _clamp(pts)
    if len(pts) != len(words):
        raise RuntimeError("partial locate %d/%d" % (len(pts), len(words)))
    return pts, sc


def _via_stdlib(b64, words):
    import captcha_stdlib as CL
    fd, path = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        with open(path, "wb") as f:
            f.write(base64.b64decode(b64))
        pts, boxes = CL.solve(words, path)
        if not pts:
            raise RuntimeError("no candidate located (boxes=%d)" % len(boxes or []))
        sc = min(float(x.get("score") or 0.0) for x in pts)
        got = _clamp([(x["x"], x["y"]) for x in pts])
        if len(got) != len(words):
            raise RuntimeError("partial locate %d/%d" % (len(got), len(words)))
        return got, sc
    finally:
        try:
            os.remove(path)
        except Exception:
            pass


RUNNERS = {"ddddocr": _via_ddddocr, "stdlib": _via_stdlib}


def locate(b64, words, prefer=None, min_score=None):
    """Solve one click-word challenge from a base64 PNG.

    Returns dict: ok, points, score, backend, ms, error
    """
    t0 = time.time()
    ws = _norm_words(words)
    res = {"ok": False, "points": [], "score": 0.0, "backend": "none", "ms": 0, "error": ""}
    if not b64:
        res["error"] = "empty image"
        res["ms"] = int((time.time() - t0) * 1000)
        return res
    if not ws:
        res["error"] = "empty word list"
        res["ms"] = int((time.time() - t0) * 1000)
        return res

    avail = backends()
    order = []
    if prefer:
        order.append(prefer)
    for b in ("ddddocr", "stdlib"):
        if b not in order:
            order.append(b)

    errs = []
    for name in order:
        if name not in avail:
            continue
        try:
            pts, sc = RUNNERS[name](b64, ws)
            res.update(ok=True, points=pts, score=round(sc, 4), backend=name, error="")
            break
        except Exception as e:
            errs.append("%s: %s: %s" % (name, type(e).__name__, e))
    if not res["ok"]:
        res["error"] = "; ".join(errs) if errs else "no backend available"
    res["ms"] = int((time.time() - t0) * 1000)
    if res["ok"] and min_score is not None and res["backend"] == "ddddocr" and res["score"] < min_score:
        res.update(ok=False, error="score %.2f below threshold %.2f" % (res["score"], min_score))
    return res


def selftest():
    """Report which backends load, used by diag."""
    info = {"backends": backends()}
    try:
        import captcha_stdlib as CL
        info["stdlib_solve"] = hasattr(CL, "solve")
    except Exception as e:
        info["stdlib_error"] = "%s: %s" % (type(e).__name__, e)
    try:
        import captcha_solver as CS
        info["ddddocr_available"] = CS.available()
    except Exception as e:
        info["ddddocr_error"] = "%s: %s" % (type(e).__name__, e)
    return info


if __name__ == "__main__":
    import json
    import sys
    if len(sys.argv) >= 3:
        print(json.dumps(locate(sys.argv[1], sys.argv[2]), ensure_ascii=False))
    else:
        print(json.dumps(selftest(), ensure_ascii=False, indent=2))
