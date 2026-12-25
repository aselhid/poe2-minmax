"""Checks waves.py on a made-up character. Run: python3 -m unittest discover tests"""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tool")); sys.path.insert(0, str(Path(__file__).resolve().parent))
import waves
from test_sim import kit, part, skill, RULE

LOOP = dict(waves=True, packs=5, seconds=1e5, boss=False, steps=["Rolling Magma"], walk=1, normal=5, magic=0, rare_every=99, life_magic=2.5, life_rare=8, spread=1, speed=25, start_distance=45, body=4, magma_angle=0, magma_overlap=True, rend_radius=20)


def run(dps, radius=20, balls=1, chains=0, base=100, **loop):
    m = skill(part(part="Rolling Magma", Speed=1, TotalDPS=dps, AreaOfEffectRadius=radius, ProjectileCount=balls, ChainMax=chains, const={"magma_orb_base_bounce_range": 10, "magma_orb_target_distance_absolute_minimum": 8}), ws=2, melee=False)
    k = kit()
    for r in k["R"].values(): r["skills"] = {"Rolling Magma": m}
    k["skills"] = {"Rolling Magma": m}
    return waves.Waves(k, {**LOOP, **loop}, RULE, 0, base).run()


class Rules(unittest.TestCase):
    def test_overkill_does_not_clear_faster(self): self.assertEqual(set(run(1000).casts), {1}); self.assertEqual(run(1000).times, run(9000).times)
    def test_two_hits_when_one_is_too_weak(self): self.assertEqual(set(run(100, base=120).casts), {2})   # damage 75 to 125, life 96 to 144
    def test_small_area_needs_more_throws(self): self.assertGreater(sum(run(1000, 3, spread=40, speed=0).casts), sum(run(1000, 30, spread=40, speed=0).casts))
    def test_balls_that_may_not_overlap(self): self.assertGreater(sum(run(60, balls=3, base=100, magma_overlap=False).casts), sum(run(60, balls=3, base=100).casts))
    def test_every_build_meets_the_same_packs(self):
        a, b = run(100), run(900); a.spawn(0); b.spawn(0); self.assertEqual([(e["x"], e["life"]) for e in a.foes], [(e["x"], e["life"]) for e in b.foes])


if __name__ == "__main__": unittest.main()
