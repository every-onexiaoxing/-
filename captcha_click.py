#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""点选验证码独立入口（薄封装，识别逻辑在 captcha_solver.py）。

用法: python captcha_click.py <planId>
读取同目录 session.json 的 token/userId，取题后用 ddddocr 检测+OCR
识别并提交。旧版的 cv2 模板匹配实现已移除。
"""

import json
import sys

import captcha_solver as CS


def main():
    plan_id = sys.argv[1] if len(sys.argv) > 1 else ""
    if not plan_id:
        raise SystemExit("usage: python captcha_click.py <planId>")
    s = json.load(open("session.json", encoding="utf-8"))
    out = CS.crack(s["token"], s["userId"], plan_id, s.get("roleKey", "student"))
    print("\nRESULT:", json.dumps(out, ensure_ascii=False)[:600] if out else "all failed")


if __name__ == "__main__":
    main()
