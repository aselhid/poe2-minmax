"""The small rules every class depends on: which slot an item fits, how a gain is written, and which skill is suggested as a goal."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tool"))
import character as C, start


def skill(gem, boss, pack=None, area=False, basic=False, minion=False):
    return dict(gem=gem, level=1, set=1, area=area, basic=basic, parts=[dict(part=None, boss=boss, pack=pack or boss, hit=boss, minion=minion)])


class Text(unittest.TestCase):
    def test_slots(self):
        self.assertEqual(C.fits("Bow"), ["Weapon 1", "Weapon 1 Swap"]); self.assertEqual(C.fits("Quiver"), ["Weapon 2", "Weapon 2 Swap"]); self.assertEqual(C.fits("Targe"), ["Weapon 2", "Weapon 2 Swap"])
        self.assertEqual(C.fits("Ring"), ["Ring 1", "Ring 2"]); self.assertEqual(C.fits("Helmet"), ["Helmet"]); self.assertEqual(C.fits("Jewel"), [])

    def test_ratio(self): self.assertEqual(C.ratio(3, 2), "1.50x"); self.assertEqual(C.ratio(3, 0), "-")


class Goals(unittest.TestCase):
    def test_most_damage_for_bosses_and_area_for_packs(self): self.assertEqual(start.suggest([skill("Snipe", 300), skill("Lightning Arrow", 100, 120, area=True)]), (("Snipe", None), ("Lightning Arrow", None)))
    def test_a_plain_attack_is_not_a_goal(self): self.assertEqual(start.suggest([skill("Bow Shot", 180, basic=True), skill("Lightning Arrow", 120, area=True)]), (("Lightning Arrow", None), ("Lightning Arrow", None)))
    def test_only_a_plain_attack(self): self.assertEqual(start.suggest([skill("Bow Shot", 180, basic=True)]), (("Bow Shot", None), ("Bow Shot", None)))
    def test_only_minions(self): self.assertEqual(start.suggest([skill("Skeletal Arsonist", 12, minion=True)]), (("Skeletal Arsonist", None), ("Skeletal Arsonist", None)))
    def test_a_trap_counts_with_what_it_sets_off(self):
        trap = dict(gem="Null Trap", area=True, parts=[dict(part="Throw", boss=0, pack=0, minion=False), dict(part="Null Trap", boss=50, pack=60, minion=False)]); self.assertEqual(start.suggest([trap]), (("Null Trap", "Null Trap"), ("Null Trap", "Null Trap"))); self.assertEqual(start.pick([trap], "null trap"), ("Null Trap", "Null Trap"))
    def test_no_damage(self): self.assertEqual(start.suggest([skill("Frost Bomb", 0)]), (None, None))
    def test_part_by_name(self):
        S = [dict(gem="Spark", parts=[dict(part="Base"), dict(part="Cold-Infused")])]
        self.assertEqual(start.pick(S, "spark/cold-infused"), ("Spark", "Cold-Infused")); self.assertEqual(start.pick(S, "Spark"), ("Spark", None))
        with self.assertRaises(SystemExit): start.pick(S, "Arc")


class Start(unittest.TestCase):
    def test_resistance_penalty(self):
        """From the export when it says so, otherwise from the level."""
        self.assertEqual([start.penalty("", l) for l in (5, 40, 70, 95)], ["0", "-30", "-60", "-60"]); self.assertEqual(start.penalty('<Input name="resistancePenalty" number="-20"/>', 90), "-20")


class Profile(unittest.TestCase):
    def test_support_sockets(self):
        import minmax as M; p = M.Profile.__new__(M.Profile); p.p = {"supports": {"sockets": {"Spark": 4}}}
        self.assertEqual((p.sockets("Arc", []), p.sockets("Spark", ["a"]), p.sockets("Arc", ["a", "b", "c"])), (2, 4, 3))

    def test_new_goals_leave_the_rest_of_the_file_alone(self):
        x = "# mine\n# >>> goals, x\nold\n# <<< goals\n[floors]\nA = 1\n"; y = start.block(x, "goals", start.goal_lines(("Spark", None), ("Arc", "Beam"), 70))
        self.assertIn("# mine", y); self.assertIn("A = 1", y); self.assertNotIn("old", y)
        import tomllib; g = tomllib.loads(y)["goals"]; self.assertEqual((g["boss"]["gem"], g["boss"]["weight"], g["pack"]["parts"][0]["part"]), ("Spark", 70, "Beam"))


if __name__ == "__main__": unittest.main()
