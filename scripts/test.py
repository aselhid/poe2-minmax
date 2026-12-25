#!/usr/bin/env python3
"""Runs all tests, in parts that run side by side: the quick ones, and the class tests split in two."""
import os, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; T = ROOT / "tests"
names = sorted(p.stem for p in (T / "builds").glob("*.xml")); quick = [f"tests.{p.stem}" for p in sorted(T.glob("test_*.py")) if p.stem != "test_classes"]
heavy = ["sorceress", "huntress", "witch"]; rest = [n for n in names if n not in heavy]
parts = {"quick": quick, "classes 1": [f"tests.test_classes.Classes.test_{n}" for n in heavy], "classes 2": [f"tests.test_classes.Classes.test_{n}" for n in rest],
         "trade": ["-k", "_trade", "tests.test_classes"], "builds": ["-k", "test_there_can", "-k", "test_only", "-k", "test_what", "-k", "test_mistakes", "-k", "test_nothing", "tests.test_classes"],
         "starting": ["-k", "test_there_is", "-k", "test_an_", "-k", "test_a_", "-k", "test_the_", "tests.test_classes"]}
env = dict(os.environ, MINMAX_WORKERS=str(max(1, min(3, (os.cpu_count() or 2) // 3))), PYTHONUTF8="1")
P = {k: subprocess.Popen([sys.executable, "-W", "ignore", "-m", "unittest", *v], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8") for k, v in parts.items()}; bad = 0
for k, p in P.items():
    out = p.communicate()[0]; bad += p.returncode != 0; print(f"{k}: " + (out.strip().splitlines()[-3] if not p.returncode else "FAILED\n" + out), flush=True)
sys.exit(bad and 1)
