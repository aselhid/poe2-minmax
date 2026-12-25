"""From a pasted Path of Building code to a character the other commands can work on: start, import, goals, use."""
import datetime, json, re, shutil, time
import minmax as M, paths, character as C

BEFORE = ("start", "import", "use")   # these run without a profile
BOTH = {"boss": {"enemyIsBoss": "Boss"}, "pack": {"enemyIsBoss": "None"}}
q = lambda x: json.dumps(x, ensure_ascii=False)


# ---------------------------------------------------------------- reading a build
def check(xml):
    have = {p.name for p in (paths.POB / "src/TreeData").iterdir()}; i = int((re.search(r'<Tree [^>]*activeSpec="(\d+)"', xml) or [0, 1])[1]); L = re.findall(r'<Spec [^>]*treeVersion="([^"]+)"', xml)
    v = L[min(i, len(L)) - 1] if L else None
    if v and v not in have:
        new = [int(x) for x in re.findall(r"\d+", v)] > max([int(x) for x in re.findall(r"\d+", h)] for h in have if re.match(r"\d", h))
        M.die(f"this build uses passive tree {v.replace('_', '.')}, " + ("which is newer than the Path of Building this tool has. Its numbers would be wrong. Run ./minmax update, or wait for an update of this repo" if new else "which is too old. Open it in Path of Building, convert the tree to the current version, and copy the code again"))


def weapon_sets(t, xml, level):
    """{gem: 1 or 2} and a list of the ones that were guessed. An export says it per skill, but a character import often marks every skill for both sets."""
    base = {"enemyLevel": level}; info = t.ask(M.Context(xml, base, {}, {}), "overview"); second = any(s.endswith(" Swap") for s in M.worn_items(xml))
    out, guess, open_ = {}, [], []
    for g in info:
        if g["set1"] != g["set2"]: out[g["gem"]] = 1 if g["set1"] else 2
        else: out[g["gem"]] = 1; open_ += [g["gem"]] if second else []
    if open_:
        a, b = ({g["gem"]: max(p["all"] for p in g["parts"]) for g in r} for r in t.ask_many([(M.Context(xml, base, {n: {"weapon_set": k} for n in open_}, {}), "overview", {}) for k in (1, 2)]))
        for n in open_:
            if a.get(n, 0) or b.get(n, 0): out[n] = 2 if b.get(n, 0) > a.get(n, 0) * 1.001 else 1; guess.append(n)
    return out, guess


def survey(t, xml, level, sets):
    """Every skill with its damage against a boss and against one enemy of a pack."""
    ch = {n: {"weapon_set": k} for n, k in sets.items()}
    boss, pack = t.ask_many([(M.Context(xml, {"enemyLevel": level, **f}, ch, {}), "overview", {}) for f in BOTH.values()]); out = []
    for g, h in zip(boss, pack):
        out.append(dict(gem=g["gem"], level=g["level"], set=sets.get(g["gem"], 1), area=g["area"], basic=bool(g.get("basic")), parts=[dict(part=p["part"], boss=p["all"], pack=r["all"], hit=p["hit"], minion=bool(p.get("minion"))) for p, r in zip(g["parts"], h["parts"])]))
    return out


def suggest(S):
    """((boss skill, part), (pack skill, part)): the most damage with the first part of each skill that does any, and for packs only skills that reach several enemies."""
    hot = [g for g in S if any(p["boss"] > 0 for p in g["parts"])]
    if not hot: return None, None
    dmg = lambda g, k: g["parts"][lead(g)][k]; which = lambda g: (g["gem"], g["parts"][lead(g)]["part"] if lead(g) else None)
    hot = [g for g in hot if not g.get("basic")] or hot   # the plain attack every weapon grants is no build
    boss = max(hot, key=lambda g: dmg(g, "boss")); wide = [g for g in hot if g["area"] or dmg(g, "minion")] or hot
    return which(boss), which(max(wide, key=lambda g: dmg(g, "pack")))


def lead(g):
    """The part that stands for the skill: the first, unless that does no damage, such as throwing a trap."""
    return next((k for k, p in enumerate(g["parts"]) if p.get("boss", 0) > 0), 0)


# ---------------------------------------------------------------- writing the profile
def block(text, tag, lines):
    return re.sub(rf"(?ms)^(# >>> {tag}\b[^\n]*\n).*?^(# <<< {tag})", lambda m: m[1] + "\n".join(lines) + "\n" + m[2], text)


def goal_lines(boss, pack, weight=50):
    """boss and pack are (gem, part or None)."""
    L = []
    for k, (gem, part), w in (("boss", boss, weight), ("pack", pack, 100 - weight)):
        L += [f"[goals.{k}]", f"gem = {q(gem)}", f"weight = {w}", 'measure = "all damage"'] + ([f"parts = [{{ part = {q(part)} }}]"] if part else []) + (['fight = { enemyIsBoss = "None" }'] if k == "pack" else []) + [""]
    return L[:-1]


def set_lines(sets): return ["[changes]"] + [f"{q(n)} = {{ weapon_set = {k} }}" for n, k in sorted(sets.items())]


def pick(S, want):
    """(gem, part) from "Spark" or "Spark/Cold-Infused"."""
    gem, _, part = want.partition("/"); g = next((g for g in S if g["gem"].lower() == gem.strip().lower()), None) or M.die(f"the build has no skill called '{gem.strip()}'. There are: " + ", ".join(g["gem"] for g in S))
    if not part: return g["gem"], g["parts"][lead(g)]["part"] if lead(g) else None
    p = next((p["part"] for p in g["parts"] if (p["part"] or "").lower() == part.strip().lower()), None) or M.die(f"{g['gem']} has no part called '{part.strip()}'. There are: " + ", ".join(p["part"] or "?" for p in g["parts"]))
    return g["gem"], p


# ---------------------------------------------------------------- commands
def cmd_start(a, t, pr): begin(a, t, None)


def cmd_import(a, t, pr):
    n = a.name or paths.active() or paths.home().name; begin(a, t, n)


def begin(a, t, name):
    xml = M.read_build(a.code); check(xml); exact, xml = xml, C.newest_skills(xml)
    i = t.ask(M.Context(xml, {}, {}, {}), "info"); level = int(i["level"]); title = i["ascendancy"] if i["ascendancy"] not in (None, "", "None") else i["class"]
    if not i["groups"]: M.die("this build has no skills. In Path of Building, import the character with its skills and copy the code again")
    d = paths.home(name if name in paths.names() else paths.tidy(name or a.name or title)); again = (d / "build.xml").exists(); d.mkdir(parents=True, exist_ok=True); before = (d / "build.xml").read_text() if again else None
    if again and before != xml: (d / "old").mkdir(exist_ok=True); shutil.copy(d / "build.xml", d / "old" / f"{time.strftime('%Y%m%d-%H%M%S')}.xml")
    sets, guess = weapon_sets(t, xml, level); S = survey(t, xml, level, sets); bp, pp = suggest(S); boss, pack = (x and x[0] + (f"/{x[1]}" if x[1] else "") for x in (bp, pp))
    (d / "build.xml").write_text(xml); (d / "as-exported.xml").write_text(exact); paths.use(d.name)
    if not (d / "character.toml").exists(): (d / "character.toml").write_text((paths.TEMPLATES / "character.toml").read_text().replace("@TODAY@", str(datetime.date.today())))
    print(f"Character '{d.name}': level {level} {title}" + (", updated" if again else ", new"))
    if again: C.imported(); C.changed(t, before, xml)
    P = d / "profile.toml"; missing = []
    if P.exists():
        import tomllib
        old = tomllib.loads(P.read_text()); have = {g["gem"] for g in S}; missing = [g["gem"] for g in old["goals"].values() if g["gem"] not in have]
        keep = {n: v["weapon_set"] for n, v in old.get("changes", {}).items() if "weapon_set" in v}; sets = {**sets, **{n: k for n, k in keep.items() if n in sets}}; guess = [n for n in guess if n not in keep]
    table(S, sets, guess)
    if not boss: M.die("no skill in this build does damage that Path of Building can calculate. Check that the skill gems are enabled and that a weapon is equipped, then export again")
    hints(xml, level, i, S)
    if P.exists():
        P.write_text(block(P.read_text(), "sets", set_lines(sets))); f = old.get("fight", {}); print(f"\nThe fight in profile.toml: enemy level {f.get('enemyLevel', '?')}, resistance penalty {f.get('resistancePenalty', -60)}%. Change them if the player has moved on.")
        if missing: print(f"\nYour goals use {', '.join(missing)}, which is no longer in the build. Choose again: ./minmax goals --boss \"{boss}\" --pack \"{pack}\"")
        return
    x = (paths.TEMPLATES / "profile.toml").read_text().replace("@LEVEL@", str(level)).replace("@HIGHER@", str(min(level + 10, 85))).replace("@PENALTY@", penalty(xml, level))
    P.write_text(block(block(x, "goals", goal_lines(bp, pp)), "sets", set_lines(sets)))
    print(f"\nGoals, half each: {boss} for bosses, {pack} for packs. This is a guess from the damage above, so ask the player. It leaves out the plain weapon attack, and takes the first part of a skill that has several.\nResistances count with {penalty(xml, level)}%, the penalty of the campaign for this level. It is -60% after the campaign, and stands under [fight] in profile.toml.\nTo change them: ./minmax goals --boss \"{boss}\" --pack \"{pack}\" --boss-weight 50\nThen: ./minmax next --points 5")


def penalty(xml, level):
    """What the campaign takes off resistances: 10% per act, 60% afterwards. An import from the game brings it along, otherwise the level tells roughly."""
    m = re.search(r'<Input [^>]*name="resistancePenalty"[^>]*>', xml); n = m and re.search(r'number="(-?\d+)"', m[0]); return n[1] if n else str(-10 * min(6, level // 11))


def hints(xml, level, info, S):
    """What is plainly missing from the build, or from the export."""
    L = [f"Path of Building doesn't know {n}, so nothing about it is counted. A newer version may: ./minmax update" for n in info.get("unknown") or []]; one = [m[1].replace("&apos;", "'") for x in re.findall(r"<Skill [^>]*?>.*?</Skill>", xml[slice(*M.active(xml, "Skill"))], re.S) if x.count("<Gem ") == 1 and (m := re.search(r'nameSpec="([^"]*)"', x))]; bare = [g["gem"] for g in S if g["gem"] in one and any(p["boss"] > 0 for p in g["parts"]) and not g["basic"]]
    if bare: L.append(f"no support gems in {', '.join(bare)}. See ./minmax supports \"{bare[0]}\"")
    if level >= 30 and info["ascendancy"] in (None, "", "None"): L.append("no ascendancy")
    v = re.findall(r'<Spec [^>]*\bnodes="([\d,]*)"', xml); i = int((re.search(r'<Tree [^>]*activeSpec="(\d+)"', xml) or [0, 1])[1]); n = len(v[min(i, len(v)) - 1].split(",")) if v else 0
    if n < level - 5: L.append(f"only {n} passives at level {level}")
    if not any(s.startswith("Flask") for s in M.worn_items(xml)): L.append("no flasks, so ask what they say if Mana matters")
    if L: print("\nMissing from this export, or from the build:\n" + "\n".join("  " + x for x in L))


def table(S, sets, guess):
    w = max(len(label(g, p)) for g in S for p in g["parts"]) if S else 10
    print(f"\n  {'Skill':<{w}}  {'to a boss':>11}  {'to each enemy in a pack':>24}  weapon set")
    for g in S:
        for k, p in enumerate(g["parts"]):
            n = f"{sets.get(g['gem'], 1)}" + (" (guessed)" if g["gem"] in guess else "") if not k else ""
            print(f"  {label(g, p):<{w}}  {p['boss']:>11,.0f}  {p['pack']:>24,.0f}  {n}" + ("  minions" if p["minion"] else ""))
    print("  Damage per second in Path of Building without charges, Rage or temporary buffs. For a skill with a cooldown or a wind-up, check by hand that it isn't per hit.")


def label(g, p): return g["gem"] + (f"/{p['part']}" if len(g["parts"]) > 1 and p["part"] else "")


def cmd_goals(a, t, pr):
    xml = pr.xml; level = int(t.ask(M.Context(xml, {}, {}, {}), "info")["level"]); sets, guess = weapon_sets(t, xml, level); old = {n: v["weapon_set"] for n, v in pr.changes.items() if "weapon_set" in v}; sets.update({n: k for n, k in old.items() if n in sets})
    for x in a.set or []:
        n, _, k = x.rpartition("="); g = next((g for g in sets if g.lower() == n.strip().lower()), None)
        if not g or k.strip() not in ("0", "1", "2"): M.die("write it as --set \"Spark=2\", with a skill of the build and 1, 2 or 0 for both")
        sets[g] = int(k)
    S = survey(t, xml, level, sets); table(S, sets, [n for n in guess if n not in old]); P = paths.home() / "profile.toml"; text = P.read_text()
    if a.boss or a.pack or a.boss_weight is not None:
        now = {k: (g["skill"]["gem"], g["skill"]["parts"][0].get("part")) for k, g in pr.goals.items()}; w = a.boss_weight if a.boss_weight is not None else round(100 * pr.goals["boss"]["w"]) if "boss" in pr.goals else 50
        if not 0 <= w <= 100: M.die("--boss-weight goes from 0 (only packs) to 100 (only bosses)")
        boss, pack = (pick(S, x) if x else now.get(k) or M.die(f"say --{k} too") for k, x in (("boss", a.boss), ("pack", a.pack)))
        text = block(text, "goals", goal_lines(boss, pack, w)); print(f"\nGoals: {boss[0]} for bosses ({w}%), {pack[0]} for packs ({100 - w}%)")
    if a.set: print("Weapon sets saved")
    P.write_text(block(text, "sets", set_lines(sets)))


def cmd_use(a, t, pr):
    if not a.name: print("\n".join(("* " if n == paths.active() else "  ") + n for n in paths.names()) or "no characters yet"); return
    if a.name not in paths.names(): M.die(f"no character called '{a.name}'. There are: " + (", ".join(paths.names()) or "none"))
    paths.use(a.name); print(f"now working on {a.name}")


def options(s):
    c = s.add_parser("start", help="begin with a character: a Path of Building code, or a file with one"); c.add_argument("code"); c.add_argument("--name", help="what to call the character. Without it, the ascendancy")
    c = s.add_parser("import", help="a new export of the character you are working on"); c.add_argument("code"); c.add_argument("--name", help="another character")
    c = s.add_parser("goals", help="show every skill's damage, and choose what to optimise"); c.add_argument("--boss", metavar="SKILL", help="for bosses. \"Skill/Part\" picks one part"); c.add_argument("--pack", metavar="SKILL", help="for packs"); c.add_argument("--boss-weight", type=int, metavar="0-100", help="how much bosses count against packs (50)"); c.add_argument("--set", action="append", metavar="SKILL=1", help="which weapon set a skill uses: 1, 2 or 0 for both")
    c = s.add_parser("use", help="switch to another character, or list them"); c.add_argument("name", nargs="?")
