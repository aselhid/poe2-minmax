"""The full set search, on numbers that can be checked by trying every set."""
import itertools, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tool"))
import fullset
fullset.STARTS = 2   # enough for a handful of items

STATS = dict(TotalEHP=1000, Life=500, EnergyShield=0, EffectiveMovementSpeedMod=1, SpiritUnreserved=0, CharmLimit=1, LifeRegenRecovery=5, Str=20, Dex=20, Int=20, ReqStr=10, ReqDex=10, ReqInt=10, FireResist=75, ColdResist=75, LightningResist=75)


class Fake:
    """Damage is multiplied per item, and items named after an attribute take some away. "pair" items only work together."""
    goals = {"boss": dict(w=.5, floor=None), "pack": dict(w=.5, floor=None)}
    def __init__(self, sets=(1,)): self.sets = sets
    def limits(self, now, s=None): return {"TotalEHP": 1000}
    def wear(self, t, sets):
        out = []
        for w in sets:
            d, st = 100., dict(STATS); L = [x.split() for x in w.values()]
            for n, dmg, ehp, attr in L: d *= float(dmg); st["TotalEHP"] += float(ehp); st["Str"] -= float(attr)
            if sum(x[0] == "pair" for x in L) == 2: d *= 1.6
            out.append(dict(goal=dict(boss=d, pack=d), stats={k: dict(st) for k in self.sets}))
        return out


def cand(slot, k, text, price): return dict(id=f"{slot}{k}", name=f"{slot}{k}", price=price, text=text)
def search(C, pr=None, **kw): p = pr or Fake(); return fullset.Search(None, p, C, p.wear(None, [{}])[0], {}, **kw)


class Sets(unittest.TestCase):
    C = {s: [cand(s, k, f"x {1 + .03 * ((k * 7 + i * 3) % 9)} {((k * 5 + i) % 7 - 2) * 20} {(k * 3 + i) % 6}", (k * 4 + i) % 9 + 1) for k in range(6)] for i, s in enumerate(("Helmet", "Gloves", "Boots", "Belt"))}

    def test_same_as_trying_every_set(self):
        for budget in (4, 10, 25):
            S = search(self.C); r = S.best(budget); every = max((x for c in itertools.product(*(S.C[s] for s in S.S)) for x in [dict(zip(S.S, c))] if S.legal(x, budget)), key=lambda x: S.exact([x])[0]["value"])
            self.assertAlmostEqual(r["value"], S.exact([every])[0]["value"], 3); self.assertTrue(r["met"]); self.assertLessEqual(r["cost"], budget)

    def test_never_less_health_than_the_limit(self): r = search({"Helmet": [cand("h", 1, "x 2 -100 0", 1), cand("h", 2, "x 1.1 0 0", 1)]}).best(5); self.assertEqual(r["set"]["Helmet"]["name"], "h2")
    def test_enough_attributes(self): r = search({"Helmet": [cand("h", 1, "x 2 0 11", 1), cand("h", 2, "x 1.1 0 10", 1)]}).best(5); self.assertEqual(r["set"]["Helmet"]["name"], "h2")
    def test_nothing_better(self): r = search({"Helmet": [cand("h", 1, "x .9 0 0", 1)]}).best(5); self.assertIsNone(r["set"]["Helmet"]["text"])

    def test_one_ring_is_worn_once(self):
        ring = cand("r", 1, "x 1.5 0 0", 1); r = search({"Ring 1": [ring], "Ring 2": [ring]}).best(5); self.assertEqual(sum(bool(c["text"]) for c in r["set"].values()), 1)

    def test_one_weapon_for_two_sets(self):
        bow = cand("w", 1, "x 1.5 0 0", 3); C = {"Weapon 1": [bow], "Weapon 1 Swap": [bow]}
        r = search(C, Fake((1, 2)), weapon="one").best(3); self.assertEqual(sum(bool(c["text"]) for c in r["set"].values()), 1); self.assertEqual(r["cost"], 3)
        r = search(C, Fake((1, 2)), weapon="shared").best(3); self.assertEqual(sum(bool(c["text"]) for c in r["set"].values()), 2); self.assertEqual(r["cost"], 3)


if __name__ == "__main__": unittest.main()
