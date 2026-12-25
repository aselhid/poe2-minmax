#!/usr/bin/env python3
"""Stops a commit that holds a player's own data: home folders, email addresses, Path of Building codes, or words from .plans/private-words.txt
(one per line, never committed). Checks every tracked and staged file. `--install` runs it before each commit and push."""
import re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OWNER = "aselhid"   # the account the repo is published under
RULES = (("home folder", re.compile(r"/(?:Users|home)/(?!runner\b)[\w.-]+/|[A-Za-z]:\\+Users\\+[\w.-]+")),
         ("email address", re.compile(r"[\w.+-]+@(?!users\.noreply\.github\.com)[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}\b(?<!@users\.noreply\.github\.com)")),
         ("Path of Building code", re.compile(r"\beN[A-Za-z0-9_+/=-]{200,}")))


def find(text, words):
    """[(line number, what it looks like)]"""
    out = []
    for n, l in enumerate(text.splitlines(), 1):
        out += [(n, why) for why, rx in RULES if rx.search(l)] + [(n, "private word") for w in words if w.lower() in l.lower().replace(OWNER, "")]
    return out


def forbidden(path): return path.split("/")[0] in ("my", "vendor", ".plans")


def main():
    git = lambda *a: subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, check=True).stdout.decode("utf-8", "replace")
    if "--install" in sys.argv:
        for h in ("pre-commit", "pre-push"):
            f = ROOT / ".git/hooks" / h; f.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$(git rev-parse --show-toplevel)/scripts/check_private.py"\n'); f.chmod(0o755)
        print("installed"); return
    w = ROOT / ".plans/private-words.txt"; words = [x.strip() for x in w.read_text("utf-8").splitlines() if x.strip()] if w.exists() else []; bad = 0
    for p in filter(None, git("ls-files", "-z").split("\0")):
        if forbidden(p): print(f"{p}: this folder must never be committed"); bad += 1; continue
        text = git("show", f":{p}")   # what is staged, not what is on disk
        for n, why in find(text, words) + ([(0, "private word in the file name")] if any(x.lower() in p.lower() for x in words) else []): print(f"{p}:{n}: {why}"); bad += 1
    if bad: sys.exit(f"{bad} problem(s). Nothing was committed or pushed.")


if __name__ == "__main__": main()
