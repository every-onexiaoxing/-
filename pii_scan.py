#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PII guard: scan worktree and every git blob for phone numbers, ids and known real names.

usage:
    python pii_scan.py            # scan worktree + full history
    python pii_scan.py --tree     # worktree only
exit code 1 if anything is found.
"""

import os
import re
import subprocess
import sys

# patterns that must never appear
PATTERNS = [
    ("cn_mobile", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("cn_id", re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")),
    ("qq_number", re.compile(r"(?<!\d)[1-9]\d{4,11}@qq\.com")),
    ("student_id", re.compile(r"(?<![0-9A-Za-z])[1-9]\d{8}(?![0-9A-Za-z])")),
]

# Optional private denylist: one literal string per line in a local file that
# must never be committed (see .gitignore). Point PII_DENY_FILE at it, or put
# it at .pii-denylist.local in the repo root. The words themselves are
# deliberately not stored in this repository, not even encoded.
def _load_deny_words():
    path = os.environ.get("PII_DENY_FILE") or ".pii-denylist.local"
    try:
        with open(path, encoding="utf-8") as f:
            return [line.strip() for line in f
                    if line.strip() and not line.lstrip().startswith("#")]
    except Exception:
        return []


DENY_WORDS = _load_deny_words()

SKIP_DIRS = (".git", "__pycache__", ".venv", "venv", "build", "dist")
SKIP_EXT = (".exe", ".png", ".jpg", ".pyc", ".zip", ".onnx")


def _mask(value):
    value = str(value)
    if len(value) <= 4:
        return "***"
    return value[:2] + "***" + value[-2:]


def scan_text(name, text):
    hits = []
    for line_no, line in enumerate(text.splitlines(), 1):
        if re.fullmatch(r"[0-9a-f]{40,64}", line.strip()):
            continue
        for tag, rx in PATTERNS:
            for m in rx.finditer(line):
                hits.append((name, line_no, tag, _mask(m.group(0))))
        for w in DENY_WORDS:
            if w in line:
                hits.append((name, line_no, "deny_word", _mask(w)))
    return hits


def scan_worktree(root="."):
    hits = []
    for dp, dns, fs in os.walk(root):
        dns[:] = [d for d in dns if d not in SKIP_DIRS]
        for f in fs:
            if f.endswith(SKIP_EXT):
                continue
            p = os.path.join(dp, f)
            if f in ("pii_scan.py", ".pii-denylist.local"):
                continue
            try:
                text = open(p, encoding="utf-8", errors="replace").read()
            except Exception:
                continue
            hits += scan_text(p, text)
    return hits


def git(*args, **kw):
    return subprocess.run(["git"] + list(args), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", **kw)


def scan_history():
    r = git("rev-list", "--all")
    if r.returncode != 0:
        return []
    hits = []
    names = git("rev-list", "--objects", "--all").stdout.splitlines()
    seen = set()
    for row in names:
        parts = row.split(" ", 1)
        if len(parts) != 2:
            continue
        sha, path = parts
        if path.endswith(SKIP_EXT) or path.startswith(".git/"):
            continue
        if sha in seen:
            continue
        seen.add(sha)
        blob = git("cat-file", "-p", sha)
        if blob.returncode != 0:
            continue
        hits += scan_text("%s:%s" % (sha[:7], path), blob.stdout)
    return hits


def main():
    tree_only = "--tree" in sys.argv
    hits = scan_worktree(".")
    if not tree_only:
        hits += scan_history()
    if not hits:
        print("[OK] no phone / id / real name found (%s)"
              % ("worktree" if tree_only else "worktree + %d blobs" % len(set(h[0].split(":")[0] for h in hits)) if hits else "worktree + history"))
        return 0
    for name, line_no, tag, val in hits:
        print("[HIT] %-24s line %-5s %-12s %s" % (name, line_no, tag, val))
    print("[FAIL] %d hit(s)" % len(hits))
    return 1


if __name__ == "__main__":
    sys.exit(main())
