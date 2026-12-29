"""Checks waves.py on a made-up character."""
import math, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tool")); sys.path.insert(0, str(Path(__file__).resolve().parent))
import rules as RU, sim, waves
from test_sim import POOL, part, skill

LOOP = dict(waves=True, packs=5, seconds=1e5, boss=False, steps=["Orb"], walk=1, normal=5, magic=0, rare_every=99, life_magic=2.5, life_rare=8, spread=1, speed=25, start_distance=45, body=4)


def make(dps, area=None, base=100, p={}, rules={}, **loop):
    S = {"Orb": skill(part(part="Orb", Speed=1, TotalDPS=dps, **p), melee=False)}; ask = lambda keys, only: [dict(skills=S, pools={"1": POOL, "2": POOL}, lines=[]) for _ in keys]
    R = RU.Rules([RU.paths.ROOT / "rules"]); R.skills["Orb"] = dict(skill="Orb", confidence="looked up", **({"area": area} if area else {}), **rules); L = {**LOOP, **loop}; return waves.Waves(sim.Kit(None, L, R, ask), L, 0, base)


def run(*a, **kw): return make(*a, **kw).run()
def hit(area, foes, p={}, dps=1000, **kw):
    """Which of these enemies one use kills."""
    f = make(dps, area, p=p, **kw); f.foes = [waves.foe(x=x, y=y, life=1, n=i) for i, (x, y) in enumerate(foes)]; f.hit("Orb", f.k.part(f, "Orb")); return sorted(set(range(len(foes))) - {e["n"] for e in f.foes})


BALL = dict(shape="circle", at="crowd", radius=20)


class Rules(unittest.TestCase):
    def test_overkill_does_not_clear_faster(self): self.assertEqual(set(run(1000, BALL).casts), {1}); self.assertEqual(run(1000, BALL).times, run(9000, BALL).times)
    def test_two_hits_when_one_is_too_weak(self): self.assertEqual(set(run(100, BALL, base=120).casts), {2})   # damage 75 to 125, life 96 to 144
    def test_small_area_needs_more_uses(self): self.assertGreater(sum(run(1000, {**BALL, "radius": 3}, spread=40, speed=0).casts), sum(run(1000, {**BALL, "radius": 30}, spread=40, speed=0).casts))
    def test_balls_that_may_not_overlap(self): B = dict(shape="bounce", radius=20, count=3, angle=0, first=8, overlap=False); self.assertGreater(sum(run(60, B).casts), sum(run(60, {**B, "overlap": True}).casts))
    def test_every_build_meets_the_same_packs(self): a, b = run(100, BALL), run(900, BALL); a.spawn(0); b.spawn(0); self.assertEqual([(e["x"], e["life"]) for e in a.foes], [(e["x"], e["life"]) for e in b.foes])

    # enemies are 4 wide, so a radius of 10 reaches those whose middle is within 14
    def test_circle(self): self.assertEqual(hit(dict(shape="circle", at="you", radius=10), [(13, 0), (0, -13), (15, 0)]), [0, 1])
    def test_cone(self): self.assertEqual(hit(dict(shape="cone", angle=90, length=30), [(20, 0), (20, 1), (20, 2), (-20, 0), (40, 0)]), [0, 1, 2])
    def test_line(self): self.assertEqual(hit(dict(shape="line", width=4, length=50), [(20, 0), (40, 0), (50, 3), (20, 20), (-10, 0)]), [0, 1, 2])
    def test_one(self): self.assertEqual(len(hit(dict(shape="one"), [(20, 0), (21, 0)])), 1)
    def test_fan(self):
        row = [(20, 0), (30, 0), (40, 0), (20, 60)]; self.assertEqual(hit(dict(shape="fan"), row), [0]); self.assertEqual(hit(dict(shape="fan"), row, dict(PierceCount=1)), [0, 1]); self.assertEqual(hit(dict(shape="fan"), row, dict(ChainMax=2)), [0, 1, 2])
        self.assertEqual(hit(dict(shape="fan", radius=8), row), [0, 1])

    def test_area_grows_by_the_square_root(self): self.assertEqual(hit(dict(shape="circle", at="you", radius=10, grows=True), [(23, 0), (25, 0)], dict(AreaOfEffectMod=4)), [0])
    def test_melee_steps_up(self): f = make(1000, BALL); f.k.skills["Orb"]["melee"] = True; f.run(); self.assertEqual(set(f.casts), {1}); f = make(1000, BALL, speed=0); f.k.skills["Orb"]["melee"] = True; f.run(); self.assertFalse(f.failed)   # reach is 16, and some stop at 18 or never come
    def test_too_weak(self): f = run(1, BALL); self.assertTrue(f.failed); self.assertEqual(len(f.times), 1)
    def test_kills_give_corpses(self): f = make(1000, BALL, rules=dict(spends=[dict(counter="Corpse", amount=99)])); f.spawn(0); f.n["Corpse"] = 0; [f.advance(.1) for _ in range(5)]; f.hit("Orb", f.k.part(f, "Orb")); self.assertEqual(f.n["Corpse"], 5)


    # ---- one enemy at a time
    def field(self, *at, skills={}, life=100, **kw):
        f = make(0, BALL, **kw); f.foes = [waves.foe(x=x, y=y, life=life, n=i) for i, (x, y) in enumerate(at)]; return f

    def test_a_killed_shocked_enemy_arms_the_next_hits(self):
        """The bolts (50 damage, 1 metre) strike the next 2 enemies that are hit, never the one whose death armed them."""
        f = self.field((20, 0), (60, 0), (90, 0), (120, 0)); f.k.arms = ["Herald"]; f.k.skills["Herald"] = dict(f.k.skills["Orb"], parts=[part(part="Bolt", const={"n": 2})]); f.k.rules["Herald"] = dict(arms={"when": "kill", "if": "shocked", "from": "attacks", "hits": "n", "part": "Bolt"})
        bolt = sim.ready(part(part="Bolt", TotalDPS=0, AverageDamage=50, AreaOfEffectRadius=10)); f.k.part = lambda *a, **k: bolt; big, small = (sim.ready(part(Speed=1, TotalDPS=x)) for x in (1000, 1))
        f.strike("Orb", big, f.foes[:1]); self.assertEqual(f.armed, {}); f.foes[0].update(life=100, shock=9); f.strike("Orb", big, f.foes[:1]); self.assertEqual((f.armed, f.bolts), ({"Herald": 2}, 0)); f.strike("Orb", small, f.foes[1:]); self.assertEqual((f.armed["Herald"], f.bolts), (0, 2)); self.assertLess(f.foes[1]["life"], 70); self.assertGreater(f.foes[3]["life"], 90)

    def test_contagion_spreads_and_takes_others_along(self):
        """10 per second, doubled for everyone within 17 when its enemy dies, tripled the time after, and no further than 3x."""
        f = self.field((20, 0), (30, 0), (45, 0), (99, 0), life=1000); f.k.rules["Orb"] = dict(spreads=dict(radius=17, more=1, most=2, carries=["Drain"])); f.debuff("Orb", {}, 50, 10, {}); a, b, c, d = f.foes; a["debuffs"]["Drain"] = [(8, 7)]
        a["life"] = 0; f.bury("Orb"); self.assertEqual(b["debuffs"], {"Orb": [(50, 20)], "Drain": [(8, 7)]}); self.assertEqual(c["debuffs"], {}); b["life"] = 0; f.bury("Orb"); self.assertEqual(c["debuffs"]["Orb"], [(50, 30)]); self.assertEqual(d["debuffs"], {}); f.advance(1); self.assertAlmostEqual(c["life"], 1000 - 30 - 7)

    def test_big_monsters_are_harder_to_shock(self):
        f = self.field(*[(20, 0)] * 400, life=1e9); [e.update(tough=8) for e in f.foes[200:]]; f.strike("Orb", sim.ready(part(TotalDPS=2, ShockChanceOnHit=80, ShockChanceOnCrit=100)), f.foes); n = [sum(e["shock"] > 0 for e in L) for L in (f.foes[:200], f.foes[200:])]; self.assertAlmostEqual(n[0], 160, delta=25); self.assertAlmostEqual(n[1], 20, delta=14)

    def test_shocked_enemies_take_more(self): f = self.field(*[(20, 0)] * 300, life=1e6); f.k.rolls = True; f.loop["shock_more"] = 1.2; [e.update(shock=9) for e in f.foes]; q = sim.ready(part(Speed=1, TotalDPS=100)); f.strike("Orb", q, f.foes); self.assertAlmostEqual(f.damage / 300, 120, delta=4)
    def test_a_minion_hits_the_closest(self): f = self.field((20, 0), (70, 0)); f.ally("Dog", sim.ready(part(Speed=1, TotalDPS=1000))); self.assertEqual([e["n"] for e in f.foes], [1])
    def test_misses(self): f = self.field(*[(20, 0)] * 400, life=1e6); self.assertAlmostEqual(f.strike("Orb", sim.ready(part(Speed=1, TotalDPS=50, HitChance=50)), f.foes), 200, delta=35); self.assertAlmostEqual(f.damage / 400, 50, delta=8)


if __name__ == "__main__": unittest.main()
