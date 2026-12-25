"""The code has to run on Python 3.11, which is stricter about quotes inside f-strings than newer versions."""
import io, sys, tokenize, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@unittest.skipIf(sys.version_info < (3, 12), "Python 3.11 finds these by itself")
class Old(unittest.TestCase):
    def test_quotes_in_f_strings(self):
        bad = []
        for f in [*ROOT.glob("tool/*.py"), *ROOT.glob("scripts/*.py"), *ROOT.glob("tests/*.py")]:
            open_ = []
            for t in tokenize.generate_tokens(io.StringIO(f.read_text("utf-8")).readline):
                if t.type == tokenize.FSTRING_START: q = t.string.lstrip("rRfFbB"); bad += [f"{f.name}:{t.start[0]}"] * any(q[0] == o[0] and len(o) == 1 for o in open_); open_.append(q)
                elif t.type == tokenize.FSTRING_END: open_.pop()
                elif open_ and t.type == tokenize.STRING and any(o in t.string for o in open_): bad.append(f"{f.name}:{t.start[0]}")
                elif open_ and t.type != tokenize.FSTRING_MIDDLE and "\\" in t.string: bad.append(f"{f.name}:{t.start[0]}")
        self.assertEqual(bad, [])


if __name__ == "__main__": unittest.main()
