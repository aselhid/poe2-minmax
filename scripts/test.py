#!/usr/bin/env python3
"""Runs all tests, in parts that run side by side: the quick ones, the classes two by two, and every trade test."""
import os, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; T = ROOT / "tests"
names = sorted(p.stem for p in (T / "builds").glob("*.xml")); quick = [f"tests.{p.stem}" for p in sorted(T.glob("test_*.py")) if p.stem != "test_classes"]
groups = [["sorceress", "monk"], ["huntress", "duelist"], ["witch", "shadow"]]; rest = [n for n in names if not any(n in g for g in groups)]; groups += [rest[::2], rest[1::2]]
parts = {"quick": quick, **{f"classes {i}": [f"tests.test_classes.Classes.test_{n}" for n in g] for i, g in enumerate(groups, 1)},
         **{f"trade {n}": [f"tests.test_classes.Classes.test_{n}_trade"] for n in ("ranger", "sorceress", "huntress")}, "builds": ["-k", "test_there_can", "-k", "test_only", "-k", "test_what", "-k", "test_mistakes", "-k", "test_nothing", "tests.test_classes"],
         "starting": ["-k", "test_there_is", "-k", "test_an_", "-k", "test_a_", "-k", "test_the_", "tests.test_classes"]}
env = dict(os.environ, MINMAX_WORKERS=str(1 if (os.cpu_count() or 1) < 12 else 2), PYTHONUTF8="1")
P = {k: subprocess.Popen([sys.executable, "-W", "ignore", "-m", "unittest", *v], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8") for k, v in parts.items()}; bad = 0
for k, p in P.items():
    out = p.communicate()[0]; bad += p.returncode != 0; print(f"{k}: " + (out.strip().splitlines()[-3] if not p.returncode else "FAILED\n" + out), flush=True)
sys.exit(bad and 1)
