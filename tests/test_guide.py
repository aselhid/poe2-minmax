"""The guide for agents must name every command, and only commands and files that exist."""
import contextlib, io, re, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT / "tool"))
import minmax as M


class Guide(unittest.TestCase):
    def setUp(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit): M.main(["-h"])
        self.commands = set(re.search(r"\{([a-z,]+)\}", out.getvalue())[1].split(","))

    def test_every_command_is_in_the_guide(self): self.assertEqual(self.commands - set(re.findall(r"\./minmax ([a-z]+)", (ROOT / "AGENTS.md").read_text("utf-8"))), set())

    def test_no_made_up_commands(self):
        for f in ("AGENTS.md", "README.md"): self.assertEqual(set(re.findall(r"\./minmax ([a-z]+)", (ROOT / f).read_text("utf-8"))) - self.commands - {"help"}, set(), f)

    def test_claude_reads_the_same_guide(self): self.assertIn("AGENTS.md", (ROOT / "CLAUDE.md").read_text("utf-8"))

    def test_required_notice(self): self.assertIn("This product isn't affiliated with or endorsed by Grinding Gear Games in any way.", (ROOT / "README.md").read_text("utf-8"))


if __name__ == "__main__": unittest.main()
