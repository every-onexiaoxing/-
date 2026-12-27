#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""构建精简版 exe（内置 ddddocr 识别，不打包 OpenCV）。

用法: python scripts/build_exe.py [--name gongxueyun_lite]

体积优化要点：
  - 只带 ddddocr 的 common_det.onnx（检测）+ common_old.onnx（OCR），
    不带 54 MB 的 beta 模型 common.onnx；
  - 不打包 cv2（ddddocr 检测内部的 imdecode/resize 由 captcha_solver
    里的 PIL/numpy 垫片提供），滑块匹配同样走 numpy；
  - 排除 scipy/tkinter/matplotlib/PyQt5/ddddocr.api 等无关模块。

构建前需安装: pyinstaller pycryptodome numpy pillow onnxruntime，
以及 ddddocr（建议 pip install --no-deps ddddocr，避免拉入 opencv）。
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    name = "gongxueyun_lite"
    if "--name" in sys.argv:
        name = sys.argv[sys.argv.index("--name") + 1]
    # 只定位包目录不真正 import：ddddocr 顶层 import 会因缺 cv2 打印中文报错，
    # 在 Windows 非 UTF-8 控制台上还会二次崩溃
    import importlib.util
    spec = importlib.util.find_spec("ddddocr")
    if spec is None or not spec.submodule_search_locations:
        raise SystemExit("ddddocr not installed: pip install --no-deps ddddocr "
                         "onnxruntime numpy pillow pycryptodome pyinstaller")
    dd_dir = os.path.abspath(spec.submodule_search_locations[0])
    sep = os.pathsep
    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--console",
        "--name", name,
        "--add-data", os.path.join(dd_dir, "common_det.onnx") + sep + "ddddocr",
        "--add-data", os.path.join(dd_dir, "common_old.onnx") + sep + "ddddocr",
        "--hidden-import", "Crypto.Cipher.AES",
        "--hidden-import", "Crypto.Util.Padding",
        "--hidden-import", "ddddocr",
        "--collect-submodules", "ddddocr.core",
        "--collect-submodules", "ddddocr.models",
        "--collect-submodules", "ddddocr.preprocessing",
        "--collect-submodules", "ddddocr.utils",
        "--collect-submodules", "ddddocr.compat",
    ]
    for mod in ("cv2", "scipy", "tkinter", "matplotlib", "PyQt5",
                "ddddocr.api", "fastapi", "uvicorn", "onnxruntime.quantization",
                "onnxruntime.tools", "numpy.tests", "PIL.tests"):
        args += ["--exclude-module", mod]
    args.append(os.path.join(ROOT, "app.py"))
    print("+", " ".join(args))
    subprocess.check_call(args, cwd=ROOT)
    out = os.path.join(ROOT, "dist", name + (".exe" if os.name == "nt" else ""))
    if os.path.exists(out):
        print("built %s (%.2f MB)" % (out, os.path.getsize(out) / 1024 / 1024))


if __name__ == "__main__":
    main()
