"""Checks the rules in sim.py on a made-up character whose answers can be worked out by hand. Run: python3 -m unittest discover tests"""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tool"))
import sim

RULE = dict(rage_every=.5, rage_pause=4, rage_loss=5, fury_max=20, fury_seconds=.5, fury_life=3, primed=70, stun_harder=5, stun_recovery=16.5, flask_below=.35)


def part(**kw): return {"part": "x", "const": {}, "Speed": 2, "HitChance": 100, "ManaCost": 0, "TotalDPS": 200, "HeavyStunBuildupAvg": 10, **kw}
def skill(*parts, ws=1, melee=True, sup=()): return dict(parts=list(parts), supports=dict(sup), melee=melee, attack=True, set1=ws == 1, set2=ws == 2)


def kit(scale=lambda full: 1, **kw):
    def skills(f):
        return {"Claw": skill(part(TotalDPS=200 * scale(f))), "Fire": skill(part(ManaCost=100, Speed=1), melee=False),
                "Wing Blast": skill(part(const={"wing_blast_chance_to_gain_power_charge_on_stun_%": 15}, Speed=1)),
                "Devour": skill(part(const={"wyvern_devour_max_extra_corpses_to_consume": 2})),
                "Rend": skill(part(Duration=10, Speed=1)), "Laser": skill(part(part="Empowered", ManaPerSecondCost=20, Speed=10, const={"electric_spit_empowered_channel_consume_power_charge_per_X_ms": 1500}), melee=False)}
    R = {(f, r, u, s): dict(skills=skills(f)) for f in (0, 1) for r in (0, 1) for u in (0, 1) for s in (0, 1)}
    return {**dict(R=R, mana=500, life=1000, rage=30, charges=3, skills=skills(1), regen={1: 0, 2: 0}, liferegen={1: (0, 0), 2: (0, 0)}, hold={1: 15, 2: 15}, more={1: 0, 2: 0}, onhit={1: 3, 2: 3}, combo={}, odd=[]), **kw}


def fight(steps, seconds=60, k=None, **loop):
    kw = {n: loop.pop(n) for n in ("flask", "free") if n in loop}
    return sim.Fight(k or kit(), dict(seconds=seconds, steps=steps, filler="Claw", **loop), RULE, 0, **kw)


class Rules(unittest.TestCase):
    def test_rage_comes_once_per_half_second(self):
        f = fight(["Claw"], 3).run(); self.assertAlmostEqual(f.rage, 18); f = fight(["Claw"], 3, kit(onhit={1: 1, 2: 1})).run(); self.assertAlmostEqual(f.rage, 6)

    def test_rage_waits_four_seconds_then_drops_five_per_second(self):
        f = fight(["wait 1 s"], start=dict(rage=30)); f.gained = 0; f.advance(4); self.assertAlmostEqual(f.rage, 30, delta=.6); f.advance(2); self.assertAlmostEqual(f.rage, 20, delta=.6); f.advance(9); self.assertEqual(f.rage, 0)

    def test_damage_between_no_rage_and_full(self):
        f = fight(["Claw"], k=kit(lambda full: 1 + full), start=dict(rage=15)); self.assertAlmostEqual(f.part("Claw")["hit"], 150)

    def test_mana_runs_out(self):
        f = fight(["Fire"], 20).run(); self.assertAlmostEqual(f.short, 5, delta=.01); self.assertEqual(f.spent["Fire"], 500)

    def test_regeneration_covers_it(self):
        self.assertIsNone(fight(["Fire"], 60, kit(regen={1: 101, 2: 101})).run().short)

    def test_flask(self):
        f = fight(["Fire"], 14, flask=dict(amount=500, seconds=3, uses=1)).run(); self.assertEqual(f.drinks, 1); self.assertAlmostEqual(f.short, 10, delta=.01)

    def test_charges(self):
        f = fight(["Laser until empty"], start=dict(charges=3)); f.channel("Laser", 0); self.assertAlmostEqual(f.t, 4.5); self.assertAlmostEqual(f.mana, 410); self.assertEqual(f.charges, 0)
        f = fight(["Laser until 1 left"], start=dict(charges=3)); f.channel("Laser", 1); self.assertEqual(f.charges, 1)

    def test_charges_run_out_of_time(self):
        f = fight(["wait 1 s"], start=dict(charges=3)); f.advance(14.8); self.assertEqual(f.charges, 3); f.advance(.5); self.assertEqual(f.charges, 0)

    def test_devour_takes_three_corpses(self):
        f = fight(["Devour"]); f.corpses = 5; f.attack("Devour"); self.assertEqual((f.charges, f.corpses), (3, 2))

    def test_stun(self):
        """7 hits of 10% prime it. A unique boss gives 15% x 20 = 3 charges, and the bar stays empty while it is down."""
        f = fight(["Claw"], power=20, stun_seconds=6)
        for _ in range(7): f.attack("Claw")
        self.assertTrue(f.primed()); f.attack("Wing Blast"); self.assertEqual(f.charges, 3); f.attack("Claw"); self.assertEqual(f.bar, 0)
        f.advance(6); f.attack("Claw"); self.assertLess(f.bar, 3); f.advance(12); b = f.bar; f.attack("Claw"); self.assertAlmostEqual(f.bar - b, 10)

    def test_not_primed_gives_nothing(self):
        f = fight(["Claw"], power=20); f.attack("Wing Blast"); self.assertEqual((f.charges, f.stunned), (0, 0))

    def test_rend_buff_costs_a_charge(self):
        f = fight(["Rend"], start=dict(charges=1)); f.attack("Rend"); self.assertEqual(f.charges, 0); self.assertAlmostEqual(f.rend, 11)

    def test_steps(self):
        self.assertEqual(sim.step("Rend if charge and no buff"), ("Rend", "once", 1, ["charge", "no buff"])); self.assertEqual(sim.step("Oil Barrage until 1 left")[:3], ("Oil Barrage", "left", 1))
        self.assertEqual(sim.step("Rolling Magma 3 times")[:3], ("Rolling Magma", "times", 3)); self.assertEqual(sim.step("Shred 1.5 s")[:3], ("Shred", "seconds", 1.5))
        with self.assertRaises(SystemExit): sim.step("Rend if tuesday")


if __name__ == "__main__": unittest.main()
