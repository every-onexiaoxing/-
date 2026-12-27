#!/usr/bin/env python3
"""构建新 exe 后同步 release 元数据：大小、SHA256、版本号与标题。

用法: python scripts/update_release_meta.py release/gongxueyun_lite.exe
版本号从 app.py 的 VERSION 读取；构建信息（PyInstaller/Python 版本）
从当前环境读取，供 GitHub Actions 的 Windows runner 调用。
"""
import hashlib
import os
import sys as _sys
try:
    _sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    _sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
import re
import sys

TITLE = "工学云 / 蘑菇丁 助手"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def write(rel, text):
    with open(os.path.join(ROOT, rel), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def sub(pattern, repl, text, flags=0):
    new, n = re.subn(pattern, repl, text, flags=flags)
    if n == 0:
        print("[warn] pattern not found: %s" % pattern)
    return new


def main():
    exe_rel = sys.argv[1] if len(sys.argv) > 1 else "release/gongxueyun_lite.exe"
    exe_path = os.path.join(ROOT, exe_rel)
    data = open(exe_path, "rb").read()
    size = len(data)
    sha = hashlib.sha256(data).hexdigest()
    md5 = hashlib.md5(data).hexdigest()
    mb = size / 1024 / 1024

    m = re.search(r'^VERSION\s*=\s*"([^"]+)"', read("app.py"), re.M)
    version = m.group(1) if m else "0.0.0"
    try:
        import PyInstaller
        builder = "PyInstaller %s / Python %s / GitHub Actions (windows-latest)" % (
            PyInstaller.__version__, sys.version.split()[0])
    except Exception:
        builder = "Python %s / GitHub Actions (windows-latest)" % sys.version.split()[0]

    # release/SHA256SUMS.txt
    write("release/SHA256SUMS.txt", "%s  gongxueyun_lite.exe\n" % sha)

    # release/README.md
    t = read("release/README.md")
    t = sub(r"^# .*$", "# %s v%s（release）" % (TITLE, version), t, re.M)
    t = sub(r"\| 大小 \| [^|]*\|", "| 大小 | %d 字节（%.2f MB） |" % (size, mb), t)
    t = sub(r"\| SHA256 \| `[^`]*` \|", "| SHA256 | `%s` |" % sha, t)
    t = sub(r"\| MD5 \| `[^`]*` \|", "| MD5 | `%s` |" % md5, t)
    t = sub(r"\| 构建 \| [^|]*\|", "| 构建 | %s |" % builder, t)
    write("release/README.md", t)

    # README.md
    t = read("README.md")
    t = sub(r"^# .*$", "# %s" % TITLE, t, re.M)
    t = sub(r"^当前版本 .*$",
            "当前版本 **v%s**（源码与 release 目录的 exe 同步，exe 由 GitHub Actions 在 Windows 上构建）" % version,
            t, re.M)
    t = sub(r"(\[`release/gongxueyun_lite\.exe`\]\(release/gongxueyun_lite\.exe\)（)[^）]*(）)",
            r"\g<1>%.2f MB\g<2>" % mb, t)
    t = sub(r"^`[0-9a-f]{64}`$", "`%s`" % sha, t, re.M)
    t = sub(r"\| 体积 \| [^|]*\|",
            "| 体积 | %s B（%.2f MB） |" % (format(size, ","), mb), t)
    write("README.md", t)

    # RELEASE_v<version>.md（存在才更新）
    rel_notes = "RELEASE_v%s.md" % version
    if os.path.exists(os.path.join(ROOT, rel_notes)):
        t = read(rel_notes)
        t = sub(r"^# .*$", "# %s v%s" % (TITLE, version), t, re.M)
        t = sub(r"^> release 目录中的.*(?:\n> .*)*\n",
                "> release 目录中的 `gongxueyun_lite.exe` 已同步更新为 v%s"
                "（%.2f MB，SHA256 `%s`）。\n" % (version, mb, sha), t, re.M)
        write(rel_notes, t)

    # release/使用说明.txt
    t = read("release/使用说明.txt")
    t = sub(r"^[^\n]*精简版[^\n]*$", "%s · 精简版 v%s（%.1f MB）" % (TITLE, version, mb), t, re.M)
    t = sub(r"gongxueyun_lite\.exe\s+[\d,]+ B ≈ [\d.]+ MB",
            "gongxueyun_lite.exe   %s B ≈ %.1f MB" % (format(size, ","), mb), t)
    t = sub(r"\| 体积 \| [\d.]+ MB \|", "| 体积 | %.1f MB |" % mb, t)
    if "14  自动任务设置" not in t:
        t = t.replace(
            "  9  清理运行残留   0  退出",
            "  9  清理运行残留        10  同步真实坐标\n"
            "  11  Web 控制台         12  验证码测试\n"
            "  13  自检诊断           14  自动任务设置\n"
            "  0  退出")
    t = t.replace("1. 双击  启动.bat", "1. 双击  gongxueyun_lite.exe")
    write("release/使用说明.txt", t)

    print("version=%s size=%d sha256=%s" % (version, size, sha))
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write("version=%s\nsize=%d\nsha256=%s\n" % (version, size, sha))


if __name__ == "__main__":
    main()
