"""Checks the simulator on a made-up character whose answers can be worked out by hand."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tool"))
import rules as RU, sim


def part(**kw): return {"part": "x", "const": {}, "Speed": 2, "HitChance": 100, "ManaCost": 0, "TotalDPS": 200, "HeavyStunBuildupAvg": 10, **kw}
def skill(*parts, ws=1, melee=True, attack=True, sup=()): return dict(parts=list(parts), supports=dict(sup), names=[], level=1, melee=melee, attack=attack, area=False, projectile=False, set1=ws == 1, set2=ws == 2)


def skills(rage):
    return {"Claw": skill(part(TotalDPS=200 * (1 + rage))), "Fire": skill(part(ManaCost=100, Speed=1), melee=False),
            "Wing Blast": skill(part(Speed=1, const={"wing_blast_chance_to_gain_power_charge_on_stun_%": 15}), part(part="Shockwave", Speed=1, TotalDPS=1000)),
            "Devour": skill(part(const={"wyvern_devour_max_extra_corpses_to_consume": 2})), "Rend": skill(part(part="Normal Strikes", Duration=10, Speed=1), part(part="Lightning-Charged", Duration=10, Speed=1, TotalDPS=300)),
            "Oil Barrage": skill(part(part="Empowered", ManaPerSecondCost=20, Speed=10, const={"electric_spit_empowered_channel_consume_power_charge_per_X_ms": 1500}), melee=False),
            "Savage Fury": skill(part(Speed=0, TotalDPS=0, const={"wild_beast_energy_per_hit": 1, "wild_beast_maximum_energy": 20, "base_skill_effect_duration": 500, "wild_beast_life_lost_%_per_minute_nonlethal": 180}), attack=False),
            "Leap": skill(part(Cooldown=5, TotalDPS=0, AverageDamage=50)), "Totem": skill(part(TotalDPS=30, Duration=4, Speed=1), melee=False), "Dragon": skill(part(TotalDPS=0, minion=70), attack=False)}


POOL = {"part": "x", "const": {}, "Mana": 500, "Life": 1000, "MaximumRage": 30, "PowerChargesMax": 3, "PowerChargesDuration": 15, "ManaRegenRecovery": 0, "LifeRegenRecovery": 0}
def world(pool={}, lines=()):
    """Stands in for PoB. Full Rage doubles the damage of Claw, a buff whose line says so doubles everything."""
    def ask(keys, only):
        out = []
        for full, on, stun in keys:
            S = skills(full == "Rage")
            if any("double" in l for _, L, _ in on for l in L):
                for g in S.values():
                    for p in g["parts"]: p["TotalDPS"] *= 2
            out.append(dict(skills=S, pools={"1": {**POOL, **pool}, "2": {**POOL, **pool}}, lines=[dict(text=x, set=0, **{"from": "a ring"}) for x in lines]))
        return out
    return ask


def fight(steps, seconds=60, pool={}, lines=(), rules=None, **loop):
    kw = {n: loop.pop(n) for n in ("flask", "free") if n in loop}; R = RU.Rules([RU.paths.ROOT / "rules"]); R.skills.update(rules or {})
    for n, r in (rules or {}).items(): R.files[n] = RU.paths.ROOT / "rules/x.toml"; R.counters.update(r.get("counter", {}))
    loop = dict(seconds=seconds, steps=steps, filler="Claw", **loop); return sim.Fight(sim.Kit(None, loop, R, world(pool, lines)), loop, 0, **kw)


RAGE = ["Gain 3 Rage on Melee Hit"]


class Fights(unittest.TestCase):
    def test_rage_comes_once_per_half_second(self):
        self.assertAlmostEqual(fight(["Claw"], 3, lines=RAGE).run().n["Rage"], 18); self.assertAlmostEqual(fight(["Claw"], 3, lines=["Gain 1 Rage on Melee Hit"]).run().n["Rage"], 6)
        self.assertAlmostEqual(fight(["Claw"], 3, lines=RAGE + ["Gain 1 Rage on Melee Hit"]).run().n["Rage"], 24)   # two lines are one gain

    def test_rage_waits_four_seconds_then_drops_five_per_second(self):
        f = fight(["wait 1 s"], start=dict(Rage=30)); f.gained["Rage"] = 0; f.advance(4); self.assertAlmostEqual(f.n["Rage"], 30, delta=.6); f.advance(2); self.assertAlmostEqual(f.n["Rage"], 20, delta=.6); f.advance(9); self.assertEqual(f.n["Rage"], 0)

    def test_damage_between_no_rage_and_full(self): f = fight(["Claw"], start=dict(Rage=15)); self.assertAlmostEqual(f.k.part(f, "Claw")["hit"], 150)
    def test_mana_runs_out(self): f = fight(["Fire"], 20).run(); self.assertAlmostEqual(f.short, 5, delta=.01); self.assertEqual(f.spent["Fire"], 500)
    def test_regeneration_covers_it(self): self.assertIsNone(fight(["Fire"], 60, dict(ManaRegenRecovery=101)).run().short)
    def test_flask(self): f = fight(["Fire"], 14, flask=dict(amount=500, seconds=3, uses=1)).run(); self.assertEqual(f.drinks, 1); self.assertAlmostEqual(f.short, 10, delta=.01)

    def test_channel_burns_charges(self):
        f = fight(["Oil Barrage until empty"], start={"Power Charge": 3}); f.channel("Oil Barrage"); self.assertAlmostEqual(f.t, 4.5); self.assertAlmostEqual(f.mana, 410); self.assertEqual(f.n["Power Charge"], 0); self.assertAlmostEqual(f.damage, 900)
        f = fight(["Oil Barrage until 1 left"], start={"Power Charge": 3}); f.channel("Oil Barrage", 1); self.assertEqual(f.n["Power Charge"], 1)

    def test_charges_run_out_of_time(self): f = fight(["Oil Barrage"], start={"Power Charge": 3}); f.advance(14.8); self.assertEqual(f.n["Power Charge"], 3); f.advance(.5); self.assertEqual(f.n["Power Charge"], 0)
    def test_devour_takes_three_corpses(self): f = fight(["Devour"]); f.n["Corpse"] = 5; f.use("Devour"); self.assertEqual((f.n["Power Charge"], f.n["Corpse"]), (3, 2))
    def test_devour_takes_what_there_is(self): f = fight(["Devour"]); f.n["Corpse"] = 1; f.use("Devour"); self.assertEqual((f.n["Power Charge"], f.n["Corpse"]), (1, 0))

    def test_stun(self):
        """7 hits of 10% prime it. A unique boss gives 15% x 20 = 3 charges, the shockwave hits for 1000, and the bar stays empty while it is down."""
        f = fight(["Claw", "Wing Blast"], power=20, stun_seconds=6)
        for _ in range(7): f.use("Claw")
        self.assertTrue(f.primed()); d = f.damage; f.use("Wing Blast"); self.assertEqual(f.n["Power Charge"], 3); self.assertAlmostEqual(f.damage - d, 200 + 1000); f.use("Claw"); self.assertEqual(f.bars["stun"], 0)
        f.advance(6); f.use("Claw"); self.assertLess(f.bars["stun"], 3); f.advance(12); b = f.bars["stun"]; f.use("Claw"); self.assertAlmostEqual(f.bars["stun"] - b, 10)

    def test_not_primed_gives_nothing(self): f = fight(["Wing Blast"], power=20); f.use("Wing Blast"); self.assertEqual((f.n["Power Charge"], f.stunned), (0, 0))
    def test_a_full_bar_stuns_by_itself(self): f = fight(["Claw"], 5).run(); self.assertAlmostEqual(f.last_stun, 5)

    def test_rend_buff_costs_a_charge(self):
        f = fight(["Rend"], start={"Power Charge": 2}); f.use("Rend"); self.assertEqual(f.n["Power Charge"], 1); self.assertAlmostEqual(f.buffs["Rend"], 11); self.assertAlmostEqual(f.damage, 200)
        f.use("Rend"); self.assertEqual(f.n["Power Charge"], 1); self.assertAlmostEqual(f.damage, 500)   # the other part while the buff runs, and no second charge
        f.advance(9); self.assertTrue(f.is_("no Rend"))

    def test_fury(self):
        """20 Fury give 10 seconds that cost 3% of 1000 life each, and no Fury comes in meanwhile."""
        f = fight(["Claw", "Savage Fury if full Fury"]); [f.use("Claw") for _ in range(25)]; self.assertEqual(f.n["Fury"], 20); f.use("Savage Fury"); self.assertEqual(f.n["Fury"], 0); f.use("Claw"); self.assertEqual(f.n["Fury"], 0); f.advance(20); self.assertAlmostEqual(f.life, 700, delta=4)

    def test_cooldown(self): f = fight(["Leap"], 20).run(); self.assertAlmostEqual(f.damage, 4 * 50); self.assertGreater(f.idle, 15)

    def test_only_what_a_fight_reaches_is_calculated(self): f = fight(["Claw"], 5, boss=False).run(); self.assertEqual(len(f.k.asked), 1)

    # ---- rules as other classes need them
    def test_combo(self):
        """5 hits of another melee skill for one big hit."""
        r = {"Fire": dict(skill="Fire", confidence="looked up", counter={"Fire Combo": dict(max=5)}, needs={"Fire Combo": 5}, spends=[dict(counter="Fire Combo", amount=5)], gives=[{"counter": "Fire Combo", "when": "hit", "from": "other melee"}])}
        f = fight(["Fire", "Claw"], 10, dict(ManaRegenRecovery=100), rules=r, boss=False).run(); self.assertEqual(round(f.spent["Fire"] / 100), 3)   # 2.5 s of claws and 1 s of Fire, so it starts at 2.5, 6 and 9.5 s

    def test_spent_counter_changes_the_hit(self):
        r = {"Fire": dict(skill="Fire", confidence="looked up", spends=[dict(counter="Power Charge", amount=1, lines=["double {spent}"])])}
        f = fight(["Fire"], rules=r, start={"Power Charge": 1}, boss=False); f.use("Fire"); self.assertAlmostEqual(f.damage, 400); f.use("Fire"); self.assertAlmostEqual(f.damage, 600)

    def test_totem_keeps_shooting(self):
        r = {"Totem": dict(skill="Totem", confidence="looked up", time=.5, lasts=dict(seconds="Duration", limit=2))}
        f = fight(["Totem"], rules=r, boss=False); f.use("Totem"); self.assertEqual(f.damage, 0); f.advance(2); self.assertAlmostEqual(f.damage, 60); f.use("Totem"); f.use("Totem"); self.assertEqual(len(f.things), 2); f.advance(10); self.assertEqual(len(f.things), 0)

    def test_minions_fight_all_the_time(self): self.assertAlmostEqual(fight(["wait 1 s"], 10, always=["Dragon"], boss=False).run().damage, 700)

    def test_trigger(self):
        """Fires on a melee hit, at most once per second, for free."""
        r = {"Fire": dict(skill="Fire", confidence="looked up", trigger={"when": "hit", "from": "melee", "every": 1})}
        f = fight(["Claw"], 10, rules=r, boss=False).run(); self.assertAlmostEqual(f.damage, 20 * 100 + 10 * 200); self.assertEqual(f.mana, 500)

    def test_extra_parts_of_a_use(self):
        """The shockwave (1000) comes along with every use that spends a charge, twice, and never on a lone boss when it needs a pack."""
        r = lambda c: {"Wing Blast": dict(skill="Wing Blast", confidence="looked up", spends=[dict(counter="Power Charge")], extra=[{"when": "use", "part": "Shockwave", "hits": 2, "if": c}])}
        f = fight(["Wing Blast"], rules=r("Power Charge"), start={"Power Charge": 1}, boss=False); f.use("Wing Blast"); self.assertAlmostEqual(f.damage, 200 + 2000); f.use("Wing Blast"); self.assertAlmostEqual(f.damage, 200 + 2000 + 200)
        f = fight(["Wing Blast"], rules=r("pack")); f.use("Wing Blast"); self.assertAlmostEqual(f.damage, 200)

    def test_ailments_need_their_chance(self):
        """PoB's ignite is for nonstop use: 40 per second is 0.5 ignites at a time, so one is 80. Poison stacks, at most 2 of 10 each."""
        def dots(kind, uses, **p):
            f = fight(["wait 1 s"], boss=False); q = dict(part="x", const={}, hit=1, HitChance=100, **{kind + k: v for k, v in p.items()}); [f.hit("Claw", q) for _ in range(uses)]; f.damage = 0; f.advance(1); return f.damage
        self.assertAlmostEqual(dots("Ignite", 1, DPS=40, Duration=4, Chance=100, StackPotential=.5, StacksMax=1), 80); self.assertAlmostEqual(dots("Ignite", 1, DPS=40, Duration=4, Chance=0, StackPotential=.5, StacksMax=1), 0)
        self.assertAlmostEqual(dots("Poison", 1, DPS=20, Duration=4, Chance=100, StackPotential=3, StacksMax=2), 10); self.assertAlmostEqual(dots("Poison", 5, DPS=20, Duration=4, Chance=100, StackPotential=3, StacksMax=2), 20)

    def test_hits_for_every_charge_spent(self):
        r = {"Fire": dict(skill="Fire", confidence="looked up", spends=[dict(counter="Power Charge", amount="all")], hits="3 * spent", time="spent / 10")}
        f = fight(["Fire"], rules=r, start={"Power Charge": 2}, boss=False); f.use("Fire"); self.assertAlmostEqual(f.damage, 6 * 200); self.assertAlmostEqual(f.t, .2)

    def test_something_that_answers_your_hits(self):
        """A bell for 6 seconds: each hit of another skill sets it off (30 damage), at most every second and 3 times."""
        r = {"Totem": dict(skill="Totem", confidence="looked up", time=0, lasts={"seconds": 6, "on": "hit", "from": "melee", "every": 1, "times": 3})}
        f = fight(["Claw"], rules=r, boss=False); f.k.only.append("Totem"); f.use("Totem"); [f.use("Claw") for _ in range(4)]; self.assertAlmostEqual(f.damage, 4 * 100 + 2 * 30); [f.use("Claw") for _ in range(6)]; self.assertAlmostEqual(f.damage, 10 * 100 + 3 * 30)

    def test_a_buff_for_the_next_attacks(self):
        r = lambda **k: {"Savage Fury": dict(skill="Savage Fury", confidence="looked up", time=0, buff={"name": "Cry", "seconds": 8, "uses": "power / 10", "from": "melee", "lines": ["double"], **k})}
        f = fight(["Claw"], rules=r(), boss=False, power=20); f.use("Savage Fury"); [f.use("Claw") for _ in range(3)]; self.assertAlmostEqual(f.damage, 200 + 200 + 100)
        f = fight(["Claw"], rules=r(**{"if": "frozen"}), power=20); f.use("Savage Fury"); self.assertEqual(f.mods, {}); f.ill["freeze"] = 4; f.use("Savage Fury"); self.assertEqual(list(f.mods), ["Cry"])

    def test_gains_that_come_later_or_seldom(self):
        r = {"Claw": dict(skill="Claw", confidence="looked up", gives=[dict(counter="Cold Infusion", after=4), {"counter": "Frenzy Charge", "when": "hit", "every": 6}])}
        f = fight(["Claw"], rules=r, pool={"FrenzyChargesMax": 3, "FrenzyChargesDuration": 15}, boss=False); f.use("Claw"); f.advance(3); self.assertEqual((f.n["Cold Infusion"], f.n["Frenzy Charge"]), (0, 1)); f.use("Claw"); self.assertEqual(f.n["Frenzy Charge"], 1); f.advance(1); self.assertEqual(f.n["Cold Infusion"], 1); f.advance(3); f.use("Claw"); self.assertEqual(f.n["Frenzy Charge"], 2)

    def test_glory_from_rage_that_doesnt_fit(self):
        r = {"Fire": dict(skill="Fire", confidence="looked up", counter={"Glory": dict(max=50)}, needs={"Glory": 50}, gives=[{"counter": "Glory", "when": "excess", "per": "Rage", "from": "any"}])}
        f = fight(["Fire", "Claw"], rules=r, lines=["Gain 3 Rage on Melee Hit"], start=dict(Rage=29), boss=False); f.gained["Rage"] = 0; f.use("Claw"); self.assertEqual((f.n["Rage"], f.n["Glory"]), (30, 2)); f.use("Claw"); self.assertEqual(f.n["Glory"], 5)

    def test_steps(self):
        self.assertEqual(sim.step("Rend if Power Charge and no Rend"), ("Rend", "once", 1, ["Power Charge", "no Rend"])); self.assertEqual(sim.step("Oil Barrage until 1 left")[:3], ("Oil Barrage", "left", 1)); self.assertEqual(sim.step("Claw until 5 Combo")[:3], ("Claw", "until", "5 Combo"))
        self.assertEqual(sim.step("Rolling Magma 3 times")[:3], ("Rolling Magma", "times", 3)); self.assertEqual(sim.step("Shred 1.5 s")[:3], ("Shred", "seconds", 1.5))
        with self.assertRaises(SystemExit): fight(["Claw if tuesday"], 5).run()
        with self.assertRaises(SystemExit): fight(["Sword"], 5)


class Files(unittest.TestCase):
    def test_rules_in_the_repo_are_sound(self): self.assertEqual(RU.Rules([RU.paths.ROOT / "rules"]).bad, [])

    def test_mistakes_are_refused(self):
        def bad(d): L = []; RU.check(d, RU.SCHEMA, "x", L); RU.sourced(d, "x", L); return " ".join(L)
        ok = dict(skill="A", source="a page", confidence="looked up"); self.assertEqual(bad(ok), ""); self.assertIn("unknown field 'spend'", bad({**ok, "spend": 1})); self.assertIn("no source", bad(dict(skill="A", confidence="looked up"))); self.assertIn("confidence", bad({**ok, "confidence": "sure"}))
        self.assertIn("when = 'sometimes'", bad({**ok, "gives": [dict(counter="Rage", when="sometimes")]})); self.assertIn("unknown field 'amonut'", bad({**ok, "gives": [dict(counter="Rage", amonut=2)]})); self.assertIn("can't be", bad({**ok, "reach": [1]}))

    def test_formulas(self):
        self.assertEqual(RU.value("1 + a_%", {"a_%": 2}), 3); self.assertEqual(RU.value("a / 1000", {"a": 1500}), 1.5); self.assertEqual(RU.value("nothing", {}), 0); self.assertEqual(RU.words("1 + a_+%_final * 2"), ["a_+%_final"]); self.assertEqual(RU.fill("Gain {a / 2}% more", {"a": 25}), "Gain 12.5% more")


if __name__ == "__main__": unittest.main()
