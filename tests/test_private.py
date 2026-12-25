"""The check that keeps a player's own data out of the repo."""
import base64, os, sys, unittest, zlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import check_private as P


class Private(unittest.TestCase):
    def hits(self, text, words=()): return [why for _, why in P.find(text, words)]

    def test_plain_code_is_fine(self): self.assertEqual(self.hits("x = 1\nhttps://github.com/LuaJIT/LuaJIT\nnoreply@users.noreply.github.com"), [])
    def test_home_folders(self):
        self.assertEqual(self.hits("open('/Us" "ers/sam/x')"), ["home folder"]); self.assertEqual(self.hits("C:\\Us" "ers\\sam\\x"), ["home folder"]); self.assertEqual(self.hits("/ho" "me/sam/x"), ["home folder"])
    def test_email(self): self.assertEqual(self.hits("sam" "@" "mail.com"), ["email address"])
    def test_public_account_name_is_allowed(self): self.assertEqual(self.hits("Copyright aselhid", ["lhid"]), []); self.assertEqual(self.hits("by lhid", ["lhid"]), ["private word"])
    def test_build_code(self): self.assertEqual(self.hits(base64.urlsafe_b64encode(zlib.compress(os.urandom(400), 9)).decode()), ["Path of Building code"])
    def test_private_words_ignore_case(self): self.assertEqual(self.hits("made for Sam Smith", ["sam smith"]), ["private word"])
    def test_line_numbers(self): self.assertEqual(P.find("ok\nsam" "@" "mail.com", ())[0][0], 2)
    def test_player_folder_is_never_tracked(self): self.assertTrue(P.forbidden("my/druid/character.toml")); self.assertTrue(P.forbidden("vendor/pob/x")); self.assertFalse(P.forbidden("tool/my.py"))


if __name__ == "__main__": unittest.main()
