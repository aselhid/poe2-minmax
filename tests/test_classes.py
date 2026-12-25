"""Runs the commands a player needs on one made-up character per class, with one warm copy of the engine. Set MINMAX_SHOW to a folder to keep what they printed."""
import argparse, contextlib, io, os, subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; BUILDS = ROOT / "tests/builds"
sys.path.insert(0, str(ROOT / "tool"))
import minmax as M, paths

CORE = [["show"], ["try", "custom 20% increased Damage", "ring 1 mod +30 to maximum Life"], ["next", "--points", "3"], ["uniques", "--slot", "amulet", "--top", "3"], ["goals"]]
MORE = {"huntress": [["tree", "--moves", "6", "--quiet"]], "sorceress": [["together", "--moves", "4", "--quiet"]], "witch": [["tree", "--moves", "4", "--quiet"]]}


class Classes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory(); my = Path(cls.dir.name); cls.keep = {k: getattr(paths, k) for k in ("MY", "CACHE", "LOOKUPS", "ACTIVE")}
        paths.MY, paths.CACHE, paths.LOOKUPS, paths.ACTIVE = my, my / "cache", my / "lookups.json", my / "active.txt"
        cls.cache, M.CACHE = M.CACHE, my / "cache"; cls.tool = M.Tool(argparse.Namespace(workers=int(os.environ.get("MINMAX_WORKERS") or min(4, os.cpu_count() or 1)), no_cache=False))

    @classmethod
    def tearDownClass(cls):
        cls.tool.pool.close(); M.CACHE = cls.cache
        for k, v in cls.keep.items(): setattr(paths, k, v)
        cls.dir.cleanup()

    def play(self, *argv):
        """(exit code, what it printed)"""
        out = io.StringIO(); code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try: M.main(list(argv), self.tool)
            except SystemExit as e: code = e.code if isinstance(e.code, int) else 1; print(e.code or "")
        return code, out.getvalue()

    def test_there_is_a_build_for_every_class(self): self.assertEqual(len(list(BUILDS.glob("*.xml"))), 10)

    def test_a_link_is_not_a_code(self): code, text = self.play("start", "https://pobb.in/abc"); self.assertEqual(code, 1); self.assertIn("copy the Path of Building code", text)

    def test_a_newer_tree_is_explained(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "b.xml"; f.write_text((BUILDS / "monk.xml").read_text("utf-8").replace('treeVersion="', 'treeVersion="9'), "utf-8"); code, text = self.play("start", str(f)); self.assertEqual(code, 1); self.assertIn("newer than the Path of Building", text)

    def test_a_new_export_keeps_goals_and_ideas(self):
        f = str(BUILDS / "ranger.xml"); self.play("start", f, "--name", "again"); self.play("goals", "--boss", "Snipe", "--boss-weight", "80"); self.play("idea", "Better ring", "--try", "ring 1 mod +30 to maximum Life")
        code, text = self.play("import", f); self.assertEqual(code, 0, text); self.assertIn("updated", text)
        self.assertIn('gem = "Snipe"\nweight = 80', (paths.MY / "again/profile.toml").read_text("utf-8")); self.assertIn("Better ring", (paths.MY / "again/character.toml").read_text("utf-8"))

    def test_the_launcher_starts(self):
        r = subprocess.run([sys.executable, str(ROOT / "tool/minmax.py"), "help"], capture_output=True, text=True, encoding="utf-8"); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("start", r.stdout)


def case(name):
    def test(self):
        log = []
        for c in [["start", str(BUILDS / f"{name}.xml")], *CORE, *MORE.get(name, [])]:
            code, text = self.play(*c); log.append(f"##### {' '.join(c)}  (exit {code})\n{text}")
            with self.subTest(command=c[0]): self.assertEqual(code, 0, text[-1500:]); self.assertNotIn("nan", text.lower().split())
        if os.environ.get("MINMAX_SHOW"): p = Path(os.environ["MINMAX_SHOW"]); p.mkdir(parents=True, exist_ok=True); (p / f"{name}.txt").write_text("\n".join(log), "utf-8")
    return test


for b in sorted(BUILDS.glob("*.xml")): setattr(Classes, f"test_{b.stem}", case(b.stem))

if __name__ == "__main__": unittest.main()
