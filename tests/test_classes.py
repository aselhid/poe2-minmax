"""Runs the commands a player needs on one made-up character per class, with one warm copy of the engine. Set MINMAX_SHOW to a folder to keep what they printed."""
import argparse, contextlib, io, os, re, subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; BUILDS = ROOT / "tests/builds"
sys.path.insert(0, str(ROOT / "tool"))
import minmax as M, paths
os.environ["MINMAX_DEBUG"] = "1"   # show the whole error when a command breaks

CORE = [["show"], ["try", "custom 20% increased Damage", "ring 1 mod +30 to maximum Life"], ["next", "--points", "3"], ["uniques", "--slot", "amulet", "--top", "3"], ["goals"], ["rules"], ["sim", "--with", "custom 20% increased Damage"]]
MORE = {"huntress": [["tree", "--moves", "6", "--quiet"]], "sorceress": [["together", "--moves", "4", "--quiet"]], "witch": [["tree", "--moves", "4", "--quiet"]]}


class Classes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory(); my = Path(cls.dir.name); cls.keep = {k: getattr(paths, k) for k in ("MY", "CACHE", "LOOKUPS", "ACTIVE")}
        paths.MY, paths.CACHE, paths.LOOKUPS, paths.ACTIVE = my, my / "cache", my / "lookups.json", my / "active.txt"
        cls.cache, M.CACHE = M.CACHE, my / "cache"; cls.tool = M.Tool(argparse.Namespace(workers=int(os.environ.get("MINMAX_WORKERS") or min(4, os.cpu_count() or 1)), no_cache=False))

    @classmethod
    def tearDownClass(cls):
        cls.tool.close(); M.CACHE = cls.cache
        for k, v in cls.keep.items(): setattr(paths, k, v)
        cls.dir.cleanup()

    def play(self, *argv):
        """(exit code, what it printed)"""
        out = io.StringIO(); code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try: M.main(list(argv), self.tool)
            except SystemExit as e: code = e.code if isinstance(e.code, int) else 1; print(e.code or "")
        return code, out.getvalue()

    def test_there_is_a_build_for_every_class(self): self.assertEqual(len(list(BUILDS.glob("*.xml"))), 10)

    def test_a_link_is_not_a_code(self): code, text = self.play("start", "https://pobb.in/abc"); self.assertEqual(code, 1); self.assertIn("copy the Path of Building code", text)

    def test_a_newer_tree_is_explained(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "b.xml"; f.write_text((BUILDS / "monk.xml").read_text("utf-8").replace('treeVersion="', 'treeVersion="9'), "utf-8"); code, text = self.play("start", str(f)); self.assertEqual(code, 1); self.assertIn("newer than the Path of Building", text)

    def test_a_passive_that_opens_others(self):
        """Oracle's The Unseen Path (5571) makes passives exist that nobody else can take, such as 479."""
        x = (BUILDS / "druid.xml").read_text("utf-8").replace('ascendClassId="0" ascendancyInternalId=""', 'ascendClassId="1" ascendancyInternalId="Druid1"')
        got = [{n["id"] for n in self.tool.ask(M.Context(b, {}, [], {}), "graph", reach=20)["nodes"]} for b in (x, x.replace('nodes="2863', 'nodes="5571,11335,2863'))]
        self.assertFalse(got[0] - got[1]); self.assertGreater(len(got[1] - got[0]), 5)

    def test_an_important_stat_is_in_every_weapon_search(self):
        import searches
        L = searches.mods()
        for kind in ("Quarterstaff", "2HMace", "Spear", "Bow", "Crossbow", "Talisman", "Claw", "Dagger", "1HSword", "1HAxe", "1HMace", "Flail"):
            on = {searches.shape(m["text"]) for m in L if kind in m["on"]}
            for want in ("#% increased physical damage", "adds # to # physical damage", "#% increased attack speed"): self.assertIn(want, on, kind)

    def test_an_item_copied_from_the_game(self):
        """The game puts 8 dashes between the parts of an item and notes in braces. Two items in a row are still two."""
        import character as C
        ring = "Item Class: Rings\nRarity: Rare\nDoom {}\nSapphire Ring\n--------\nRequirements:\nLevel: 30\n--------\nItem Level: 45\n--------\n{{ Implicit Modifier \u2014 Cold }}\n+25(20-30)% to Cold Resistance (implicit)\n--------\n+62(60-69) to maximum Life\n"
        for text in (ring.format("Loop") + ring.format("Band"), ring.format("Loop") + "---\nDoom Band\nSapphire Ring\n+62 to maximum Life"):
            L = C.read_items(self.tool, text); self.assertEqual([(i["name"], i["base"], i["bad"]) for i in L], [("Doom Loop", "Sapphire Ring", []), ("Doom Band", "Sapphire Ring", [])]); self.assertIn("+62 to maximum Life", L[0]["text"])

    def test_an_item_can_be_saved_and_a_skill_added(self):
        """An item idea keeps its own copy of the text, and the simulator takes a skill that only a change adds."""
        self.play("start", str(BUILDS / "monk.xml"), "--name", "np"); f = paths.MY / "ring.txt"; f.write_text("Doom Loop\nSapphire Ring\n+62 to maximum Life", "utf-8")
        code, text = self.play("idea", "Doom ring", "--try", f"item {f}"); self.assertEqual(code, 1); self.assertIn("in ring 1", text)
        code, text = self.play("idea", "Doom ring", "--try", f"item {f} in ring 1"); self.assertEqual(code, 0, text); f.unlink(); code, text = self.play("next"); self.assertIn("Doom ring ", text); self.assertNotIn("no file", text)
        code, text = self.play("try", f"item {f}"); self.assertEqual(code, 1); self.assertIn("there is no file", text)
        with open(paths.MY / "np/profile.toml", "a", encoding="utf-8") as p: p.write('\n[loops.boss]\nseconds = 20\nsteps = ["Tempest Bell if ready", "Ice Strike 3 times"]\n')
        code, text = self.play("sim"); self.assertEqual(code, 1); self.assertIn('--with "add Tempest Bell"', text)
        code, text = self.play("sim", "--with", "add Tempest Bell 9"); self.assertEqual(code, 0, text); self.assertIn("no 'now' to compare", text)

    # ---- builds as people really have them
    def begin(self, name, xml):
        f = paths.MY / f"{name}.xml"; f.write_text(xml, "utf-8"); return self.play("start", str(f), "--name", name)

    def test_there_can_be_several_sets(self):
        """Guides keep one set of skills and items per level range. Only the active ones count, and an item with a variant is still an item."""
        import character as C
        x = (BUILDS / "sorceress.xml").read_text("utf-8"); a, b = M.active(x, "Skill"); skills = x[a:b]; c, d = M.active(x, "Item"); items = x[c:d]
        wand = re.search(r'<Slot[^>]*name="Weapon 1"[^>]*>', items)[0]; n = re.search(r'itemId="(\d+)"', wand)[1]; body = re.search(rf'<Item id="{n}">(.*?)</Item>', x, re.S)
        y = x[:c] + items + items.replace('<ItemSet id="1"', '<ItemSet id="2"').replace(wand, wand.replace(f'itemId="{n}"', 'itemId="99"')) + x[d:]
        y = y.replace(skills, skills + skills.replace('<SkillSet id="1"', '<SkillSet id="2"')); y = y.replace(body[0], f'<Item id="{n}" variant="1">{body[1]}</Item><Item id="99">{body[1]}500% increased Spell Damage\n</Item>')
        code, text = self.begin("sets", y); self.assertEqual(code, 0, text); self.assertIn("Spark", text); self.assertNotIn("left out", text)
        self.assertNotIn("500%", M.worn_items(y)["Weapon 1"]); code, text = self.play("try", "weapon quality 1"); self.assertEqual(code, 0, text); self.assertNotIn("2.", text.split("now ")[1].split("\n")[1][:40])

    def test_only_a_second_import_is_cleaned_up(self):
        import character as C
        g = lambda *L: '<Skills activeSkillSet="1"><SkillSet id="1">' + "".join(f'<Skill enabled="true"><Gem nameSpec="{n}"/></Skill>' for n in L) + "</SkillSet></Skills>"
        self.assertEqual(C.newest_skills(g("Spark", "Arc", "Comet", "Arc")).count("<Skill "), 4)
        with contextlib.redirect_stdout(io.StringIO()): self.assertEqual(C.newest_skills(g("Spark", "Arc", "Spark", "Arc", "Comet")).count("<Skill "), 3)

    def test_what_path_of_building_doesnt_know(self):
        """New skills, other tree versions, misspelled settings and broken files are said out loud."""
        x = (BUILDS / "sorceress.xml").read_text("utf-8")
        code, text = self.begin("new-skill", re.sub(r'<Gem [^>]*nameSpec="Arc"[^>]*>', '<Gem enabled="true" level="9" quality="0" nameSpec="Totally New Skill"/>', x)); self.assertIn("doesn't know Totally New Skill", text)
        self.begin("known", x); old = paths.MY / "old.xml"; old.write_text(re.sub(r'treeVersion="[^"]*"', 'treeVersion="0_1"', x), "utf-8")
        for argv, want in ((["compare", str(old)], "passive tree 0.1"), (["try", "fight usePowerCharge=true"], "usePowerCharges"), (["try", "fight multiplierRage=abc"], "number"), (["mark", "x", "done"], "no idea called 'x'"), (["start", "<PathOfBuilding><Build/></PathOfBuilding>"], "Path of Exile 1"), (["start", x[:5000]], "cut off")):
            code, text = self.play(*argv); self.assertEqual(code, 1, argv); self.assertIn(want, text)

    def test_mistakes_in_the_profile(self):
        self.play("start", str(BUILDS / "sorceress.xml"), "--name", "typos"); p = paths.MY / "typos/profile.toml"; good = p.read_text("utf-8")
        for a, b, cmd, want in (("[fight]", "[fight]\nconditionEnemyShock = true", "show", "conditionEnemyShocked"), ("[floors]", "[floors]\nTotalEPH = 5", "show", "TotalEPH"), ("[fight]", "[fight", "show", "has a mistake"), ("[tree]", "[loops.boss]\nseconds = 9\n[tree]", "sim", "needs steps"), ("[tree]", '[loops.boss]\nseconds = 0\nsteps = ["Arc"]\n[tree]', "sim", "5 or more")):
            p.write_text(good.replace("\n" + a, "\n" + b, 1), "utf-8"); code, text = self.play(cmd); self.assertEqual(code, 1, text); self.assertIn(want, text)

    def test_a_wrong_name_in_a_rule_stops_the_simulation(self):
        import rules
        self.play("start", str(BUILDS / "sorceress.xml"), "--name", "rule"); g = dict(counter="Power Charge")
        for bad in (dict(hits="number_of_hitz"), dict(gives=[dict(g, **{"from": "meelee"})]), dict(gives=[dict(g, per="Powr Charge")]), dict(gives=[dict(g, **{"if": "Powr Charge"})]), dict(area=dict(shape="circle", at="nowhere")), dict(lasts=dict(seconds=1, damage="TotalDopt"))):
            R = rules.Rules(); R.skills["Arc"] = dict(skill="Arc", **bad); self.assertEqual(len(rules.fit(R, self.tool, ["Arc"])), 1, bad)

    def test_a_staff_takes_the_focus_off(self):
        """Ranking a weapon for both hands gives the same numbers as wearing it for real."""
        import character as C, listings
        self.begin("staff", (BUILDS / "sorceress.xml").read_text("utf-8")); pr = M.Profile(paths.home() / "profile.toml"); C.use(self.tool, pr); s = C.State(self.tool, pr); self.assertIn("Weapon 2", s.worn)
        text = "Rarity: RARE\nTest\nAshen Staff\nQuality: 0\nImplicits: 0\n30% increased Spell Damage"; fast = pr.wear(self.tool, [{"Weapon 1": text}])[0]; s.items["Weapon 1"] = text; real = C.score([s])[0]
        self.assertAlmostEqual(M.ehp(fast) / M.ehp(real), 1, delta=.002); self.assertAlmostEqual(fast["goal"]["boss"] / real["goal"]["boss"], 1, delta=.002)

    def test_nothing_in_a_pasted_item_gets_lost(self):
        self.play("start", str(BUILDS / "sorceress.xml"), "--name", "paste"); f = paths.MY / "j.txt"; f.write_text("Bright Eye\nSapphire\n12% increased Spell Damage\n---\nOdd Stick\nAshen Staff\nGrants Skill: Level 9 Whatever\n30% increased Spell Damage", "utf-8")
        code, text = self.play("try", f"item {f}"); self.assertEqual(code, 0, text); self.assertIn("free jewel socket", text); self.assertIn("Grants Skill: Level 9 Whatever", text)

    def test_a_new_export_keeps_goals_and_ideas(self):
        f = str(BUILDS / "ranger.xml"); self.play("start", f, "--name", "again"); self.play("goals", "--boss", "Snipe", "--boss-weight", "80"); self.play("idea", "Better ring", "--try", "ring 1 mod +30 to maximum Life")
        code, text = self.play("import", f); self.assertEqual(code, 0, text); self.assertIn("updated", text)
        self.assertIn('gem = "Snipe"\nweight = 80', (paths.MY / "again/profile.toml").read_text("utf-8")); self.assertIn("Better ring", (paths.MY / "again/character.toml").read_text("utf-8"))

    def test_a_minion_and_a_meta_gem(self):
        """A Witch at level 90 with two frost mages, spells on their death and on crits, and corpses that stand up. Path of Building gives all the numbers."""
        import character as C, rules, sim
        self.begin("allies", re.sub(r'(<Build [^>]*level=")40"', r'\g<1>90"', (BUILDS / "witch.xml").read_text("utf-8"))); pr = M.Profile(paths.home() / "profile.toml"); C.use(self.tool, pr); s = C.State(self.tool, pr); mage = "Skeletal Frost Mage"
        s.changes = {**s.changes, mage: dict(add=True, level=9, count=2), "Unearth": dict(add=True, level=9), "Essence Drain": dict(add=True, level=9), "Cast on Minion Death": dict(add=True, level=8, socketed=[dict(gem="Arc", level=9)]), "Cast on Critical": dict(add=True, level=14, socketed=[dict(gem="Comet", level=12)])}
        loop = dict(seconds=20, steps=["Contagion", "Essence Drain", "Unearth if Corpse"], corpses=2, events=[dict(at=x, type="minion_death", skill=mage, power=5) for x in (3, 4)]); k = sim.Kit(s, loop, rules.Rules()); log = []; f = sim.Fight(k, loop, 0, log=log).run(); text = "\n".join(log)
        self.assertEqual(sorted(k.metas), ["Cast on Critical", "Cast on Minion Death"]); self.assertEqual(sorted(k.minions), ["Skeletal Arsonist", mage]); self.assertEqual(f.energy.casts["Arc"], 2); self.assertEqual(text.count("one died"), 2); self.assertEqual(text.count("one is back"), 2); self.assertTrue(f.minions.live["Unearth"]); self.assertGreater(f.damage, 0)

    def test_a_totem_keeps_slamming(self):
        import character as C, rules, sim
        self.begin("totem", (BUILDS / "warrior.xml").read_text("utf-8")); pr = M.Profile(paths.home() / "profile.toml"); C.use(self.tool, pr); s = C.State(self.tool, pr); loop = dict(seconds=20, steps=["Shockwave Totem", "wait 20 s"]); k = sim.Kit(s, loop, rules.Rules()); f = sim.Fight(k, loop, 0); f.use("Shockwave Totem"); f.advance(5); a = f.damage; self.assertGreater(a, 0); f.advance(20); self.assertAlmostEqual(f.damage / a, 12 / 5, delta=.1)

    def test_a_line_that_lets_lightning_electrocute(self):
        x = self.play("start", str(BUILDS / "sorceress.xml"), "--name", "shock") and (paths.MY / "shock/build.xml").read_text("utf-8"); bar = lambda **kw: max(p.get("ElectrocuteBuildupAvg", 0) for p in self.tool.ask(M.Context(x, kw, {}, {}), "resources", only=["Spark"])["skills"]["Spark"]["parts"])
        self.assertEqual(bar(), 0); self.assertGreater(bar(customMods="Lightning damage from Hits Contributes to Electrocution Buildup"), 0)

    def test_a_pile_of_loot(self):
        """Every character in my/ is asked, and a price comes from the saved pages."""
        for d in list(paths.MY.glob("*/character.toml")): d.unlink()
        self.play("start", str(BUILDS / "ranger.xml"), "--name", "ran"); self.play("start", str(BUILDS / "witch.xml"), "--name", "wit"); (paths.MY / "wit/markets").mkdir(exist_ok=True)
        (paths.MY / "wit/markets/helmet.txt").write_text("".join(f"Hat {n}\nWarrior Greathelm\nItem Level: 30\n+{12 + n} to Strength\n~b/o {4 + n} exalted\n" for n in range(3)), "utf-8"); f = paths.MY / "loot.txt"
        copy = lambda kind, name, base, *mods: "\n".join([f"Item Class: {kind}", "Rarity: Rare", name, base, "--------", "Item Level: 30", "--------", *mods]) + "\n"
        f.write_text(copy("Bows", "Doom Song", "Cultist Bow", "Adds 60 to 120 Physical Damage", "25% increased Attack Speed", "+30 to Dexterity", "+30 to Strength", "+30 to Intelligence") + copy("Helmets", "Old Hat", "Warrior Greathelm", "+13 to Strength") + copy("Rings", "Dull Loop", "Prismatic Ring", "+1 to Dexterity") + "---\njust words\n", "utf-8")
        code, text = self.play("loot", str(f), "--explain"); self.assertEqual(code, 0, text); self.assertIn("Checked for wit (level 40), ran (level 40)", text); self.assertRegex(text, r"KEEP: Doom Song\n    ran: weapon"); self.assertIn("SELL TO PLAYER: Old Hat", text); self.assertIn("ask 4 to 6 Exalted", text); self.assertIn("VENDOR: Dull Loop", text); self.assertIn("REVIEW: just words", text); self.assertEqual(paths.active(), "wit")

    def test_the_launcher_starts(self):
        r = subprocess.run([sys.executable, str(ROOT / "tool/minmax.py"), "help"], capture_output=True, text=True, encoding="utf-8"); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("start", r.stdout)


    def test_the_rules_fit_path_of_building(self): code, text = self.play("rules", "--check"); self.assertEqual(code, 0, text)


def loops(d):
    """A plain loop for every class: its own main skills."""
    gems = list(dict.fromkeys(re.findall(r'^gem = "(.+)"', (d / "profile.toml").read_text("utf-8"), re.M))); steps = ", ".join(f'"{g}"' for g in gems)
    with open(d / "profile.toml", "a", encoding="utf-8") as f: f.write(f'\n[loops.boss]\nseconds = 20\nsteps = [{steps}]\n\n[loops.waves]\nwaves = true\npacks = 4\nsteps = [{steps}]\n')


def listing(name, base, price, *mods): return "\n".join([name, base, "Requires: Level 30", *mods, f"{price}×exaltedExalted Orb", "Fee: 100", f"player#{1000 + price} listed 2 hours ago", ""])


# {class: {market file: listings}}, with weapons and off-hands of several kinds
PAGES = {"ranger": {"weapon": [listing("Good Bow", "Cultist Bow", 5, "Adds 40 to 80 Physical Damage", "20% increased Attack Speed", "+15 to Strength", "+15 to Intelligence", "+15 to Dexterity"), listing("Bad Bow", "Cultist Bow", 1, "+10 to Strength")], "off-hand": [listing("Fast Quiver", "Blunt Quiver", 3, "15% increased Attack Speed")]},
         "sorceress": {"weapon": [listing("Good Wand", "Acrid Wand", 4, "90% increased Spell Damage", "15% increased Cast Speed", "+20 to Intelligence")], "body-armour": [listing("Big Robe", "Sacrificial Mantle", 2, "+120 to maximum Life", "+30% to Cold Resistance")]},
         "huntress": {"weapon-2": [listing("Good Bow", "Cultist Bow", 5, "Adds 40 to 80 Physical Damage", "20% increased Attack Speed", "+15 to Strength", "+15 to Intelligence", "+15 to Dexterity")], "ring-1": [listing("Life Ring", "Prismatic Ring", 1, "+80 to maximum Life", "+30 to Dexterity")]}}
BEST = {"ranger": ["Good Bow", "Fast Quiver"], "sorceress": ["Good Wand", "Big Robe"], "huntress": ["Good Bow"]}


def trade(name):
    def test(self):
        self.play("start", str(BUILDS / f"{name}.xml"), "--name", f"{name}-trade"); d = paths.MY / f"{name}-trade"; (d / "markets").mkdir(exist_ok=True)
        p = d / "profile.toml"; p.write_text(p.read_text("utf-8").replace('league = ""', 'league = "Standard"').replace("set_budgets = []", "set_budgets = [10]"), "utf-8")
        for f, L in PAGES[name].items(): (d / "markets" / f"{f}.txt").write_text("\n".join(L), "utf-8")
        code, text = self.play("market", "--once"); self.assertEqual(code, 0, text[-1500:]); r = (d / "markets/results.md").read_text("utf-8"); best = r.split("## Best full set")[1].split("Together:")[0]
        for x in BEST[name]: self.assertIn(x, best)
        self.assertNotIn("Bad Bow", best); self.assertIn("seller `player#", best); self.assertNotIn("Check:** this set breaks", r)
        if name == "ranger":
            code, text = self.play("searches"); self.assertEqual(code, 0, text[-1500:]); t = (d / "trade-searches.md").read_text("utf-8")
            for x in ("weapon.txt", "off-hand.txt", "body-armour.txt"): self.assertIn(x, t)
        if os.environ.get("MINMAX_SHOW"): (Path(os.environ["MINMAX_SHOW"]) / f"{name}-trade.txt").write_text(text + r, "utf-8")
    return test


for n in PAGES: setattr(Classes, f"test_{n}_trade", trade(n))


def case(name):
    def test(self):
        log = []
        for c in [["start", str(BUILDS / f"{name}.xml")], *CORE, *MORE.get(name, [])]:
            code, text = self.play(*c); log.append(f"##### {' '.join(c)}  (exit {code})\n{text}")
            if c[0] == "start": loops(paths.MY / paths.ACTIVE.read_text("utf-8").strip())
            with self.subTest(command=c[0]): self.assertEqual(code, 0, text[-1500:]); self.assertNotIn("nan", text.lower().split())
        if os.environ.get("MINMAX_SHOW"): p = Path(os.environ["MINMAX_SHOW"]); p.mkdir(parents=True, exist_ok=True); (p / f"{name}.txt").write_text("\n".join(log), "utf-8")
    return test


for b in sorted(BUILDS.glob("*.xml")): setattr(Classes, f"test_{b.stem}", case(b.stem))

if __name__ == "__main__": unittest.main()
