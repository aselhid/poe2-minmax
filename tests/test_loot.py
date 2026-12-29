"""Checks how ./minmax loot sorts items, without Path of Building."""
import datetime as dt, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tool"))
import loot

BOOTS = "Item Class: Boots\nRarity: Rare\nVictory Track\nRawhide Boots\n--------\nItem Level: 70\n--------\n+100 to maximum Life"
RING = "Item Class: Rings\nRarity: Rare\nDull Loop\nSapphire Ring\n--------\nItem Level: 30\n--------\n+10 to maximum Life"


class P: p = {}


def item(**kw): return {**dict(name="Victory Track", base="Rawhide Boots", type="Boots", rarity="RARE", level=30, item_level=70, sockets=0, quality=0, corrupted=False, fractured=False, gear=True, mods=["+100 to maximum Life", "+30% to Cold Resistance"], keep=[], review=[]), **kw}
def listed(life, cost, name="Boots", **kw): return {**dict(name=name, text=f"{life}", cost=cost, day=dt.date(2026, 1, 2), corrupted=False, quality=0, sockets=0, rolls=loot.rolls([f"+{life} to maximum Life", "+30% to Cold Resistance"])), **kw}


class Loot(unittest.TestCase):
    def setUp(self): self.c = loot.settings(P)

    def test_items_are_kept_whole(self):
        for between in ("\n", "\n---\n", "\r\n---\r\n"): self.assertEqual(loot.blocks(BOOTS + between + RING), [BOOTS, RING])
        self.assertEqual(loot.blocks("\n"), [])

    def test_a_price_needs_enough_listings_like_it(self):
        L = [listed(98, 4), listed(102, 5), listed(105, 6), listed(50, 1), listed(100, 2, corrupted=True), listed(100, 2, sockets=1)]; self.assertEqual(loot.price(item(), {"Rawhide Boots": L}, self.c)[0], 4); self.assertIn("3 listings", loot.price(item(), {"Rawhide Boots": L}, self.c)[1])
        self.assertIsNone(loot.price(item(), {"Rawhide Boots": L[:2] + [L[0]]}, self.c)); self.assertIsNone(loot.price(item(fractured=True), {"Rawhide Boots": L}, self.c)); self.assertIsNone(loot.price(item(mods=["+100 to maximum Life"]), {"Rawhide Boots": L}, self.c))

    def test_what_to_do(self):
        v = lambda ask=None, **kw: loot.verdict(item(**kw), ask, self.c)[0]
        self.assertEqual(v(), "VENDOR"); self.assertEqual(v((5, "")), "SELL TO PLAYER"); self.assertEqual(v((1, "")), "VENDOR"); self.assertEqual(v(sockets=1), "SCRAP"); self.assertEqual(v(gear=False, quality=9), "VENDOR"); self.assertEqual(v((5, ""), keep=["x"]), "KEEP"); self.assertEqual(v((5, ""), review=["x"]), "REVIEW")
        self.assertEqual(v(rarity="UNIQUE"), "REVIEW"); self.assertEqual(v(item_level=80), "REVIEW"); self.assertEqual(v(mods=["+170 to maximum Life"]), "REVIEW"); self.assertEqual(v((1, ""), rarity="UNIQUE"), "VENDOR")

    def test_targets(self): m = lambda **r: loot.matches(item(), r); self.assertTrue(m(type="boots", mods={"to maximum Life": 100})); self.assertFalse(m(mods={"to maximum Life": 101})); self.assertFalse(m(type="Helmet")); self.assertFalse(m(item_level=71)); self.assertFalse(m(mods={"Movement Speed": 1}))

    def test_settings_with_a_mistake(self):
        for bad in (dict(upgrade_ration=1.1), dict(market_days="3"), dict(trade_signals=[dict(mod={})]), dict(targets={"Alt": [dict(type=3)]}), dict(targets=[1])):
            with self.assertRaises(SystemExit): loot.settings(type("Q", (), dict(p=dict(loot=bad))))

    def test_it_reads_no_clipboard(self): text = Path(loot.__file__).read_text("utf-8"); [self.assertNotIn(x, text) for x in ("pbpaste", "xclip", "Get-Clipboard", "subprocess", "urllib")]


if __name__ == "__main__": unittest.main()
