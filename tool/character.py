"""The character as it is now (character.toml), and the commands that test changes on it: try, next, mark, idea.
Every change is written as a short line, e.g. "Spark + Scattershot". See `./minmax try -h`."""
import datetime, json, math, re, tomllib
from pathlib import Path
import minmax as M, paths

FILE = lambda: paths.home() / "character.toml"
LABEL = {"Weapon 1": "weapon", "Weapon 2": "off hand", "Weapon 1 Swap": "weapon, set 2", "Weapon 2 Swap": "off hand, set 2"}
ARMOUR = ("Helmet", "Body Armour", "Gloves", "Boots", "Amulet", "Belt")
OFFHAND = ("Quiver", "Tower Shield", "Crest Shield", "Targe", "Buckler", "Focus")
SLOTS = {"weapon": "Weapon 1", "main hand": "Weapon 1", "off hand": "Weapon 2", "offhand": "Weapon 2", "weapon set 2": "Weapon 1 Swap", "weapon swap": "Weapon 1 Swap", "off hand set 2": "Weapon 2 Swap", "off hand swap": "Weapon 2 Swap", "body": "Body Armour",
         **{s.lower(): s for s in (*LABEL, *ARMOUR, "Ring 1", "Ring 2", "Charm 1", "Charm 2", "Charm 3")}}


def fits(kind):
    """The slots an item type can go in."""
    if kind in ARMOUR: return [kind]
    if kind == "Ring": return ["Ring 1", "Ring 2"]
    if kind == "Charm": return ["Charm 1", "Charm 2", "Charm 3"]
    if kind in ("Jewel", "Flask", "Life Flask", "Mana Flask"): return []
    return ["Weapon 2", "Weapon 2 Swap"] if kind in OFFHAND else ["Weapon 1", "Weapon 1 Swap"]


def label(slot): return LABEL.get(slot, slot.lower())
def show(goal): return goal.replace("_", " ")[:11]
def ratio(a, b): return f"{a / b:.2f}x" if b else "-"
STATUS = ("suggested", "done", "rejected", "in build")
HELP = """changes, one alternative per argument, joined with ; when they belong together:
  "Spark + Scattershot"                            add a support ( - removes one)
  "Scattershot for Controlled Destruction on Spark" swap a support
  "Arc 14 for Frost Bomb"                          swap a skill. Supports go after a colon: "Arc 14: Controlled Destruction for Frost Bomb"
  "add Arc 14: Controlled Destruction set 2"       add a skill      "drop Frost Bomb"      "Spark level 8"
  "passive Raw Destruction"                        with the path to it. "passive 51743 set 1" for a weapon set point
  "refund 30834, 63469"                            gives passives back, by number. Check yourself that the rest stays connected
  "weapon rune 36% increased Physical Damage"      also: quality 20, mod <line>, anoint <notable>. Slots: weapon, off hand, weapon set 2, gloves, amulet, ring 1 ...
  "custom 10% increased Attack Speed"              any line PoB can read      "fight multiplierRage=10"
  "item shop.txt" or "item shop.txt in ring 1"     item text from a file. Several items: a line with --- between them, one row each"""


def load():
    try: return tomllib.loads(FILE().read_text()) if FILE().exists() else None
    except tomllib.TOMLDecodeError as e: M.die(f"{FILE()} has a mistake: {e}")


class State:
    """A character plus changes. put() understands the lines in HELP."""

    def __init__(self, t, pr):
        self.t, self.pr, self.c = t, pr, load() or {}
        self.changes = {k: dict(v) for k, v in pr.changes.items() if not v.get("add")}   # skills the profile only plans for don't count
        self.items, self.config, self.tree, self.note = {}, {}, None, []
        info = t.ask(M.Context(pr.xml, {}, {}, {}), "info"); self.level = info["level"]
        self.skills = {g["gem"]: list(g["supports"]) for g in info["groups"]}
        self.gems = t.ask(None, "gems")
        self.worn = M.worn_items(pr.xml)
        self.G, self.unshocks = None, False

    def copy(self):
        s = object.__new__(State); s.__dict__.update(self.__dict__)
        s.changes = {k: dict(v) for k, v in self.changes.items()}; s.skills = {k: list(v) for k, v in self.skills.items()}
        s.items, s.config, s.note = dict(self.items), dict(self.config), list(self.note); s.tree = json.loads(json.dumps(self.tree)); return s

    # ---- names
    def gem(self, name, support=None):
        hit = [n for n, g in self.gems.items() if n.lower() == name.strip().lower() and support in (None, g["support"])]
        return hit[0] if hit else M.die(f"no {'support' if support else 'skill' if support is False else 'gem'} called '{name.strip()}'")

    def mine(self, name):
        hit = [n for n in self.skills if n.lower() == name.strip().lower()]
        return hit[0] if hit else M.die(f"the character has no skill called '{name.strip()}'")

    def places(self, kind):
        """Where this character can put an item of this type. The second weapon set and the later charms only count when something is worn there."""
        L = fits(kind); return [x for x in L if x in self.worn] or L[:1]

    def kind(self, slot):
        """The item type worn in a slot, such as Bow, or None."""
        if slot not in self.worn: return None
        L = [re.sub(r"\{[^}]*\}", "", l).strip() for l in self.worn[slot].strip().splitlines()]
        return next((x["type"] for x in self.t.ask(None, "lines", lines=L[:4]) if x.get("base")), None)

    def slot(self, name):
        return SLOTS.get(name.strip().lower()) or M.die(f"no gear slot called '{name.strip()}'")

    # ---- passives
    def graph(self):
        if self.G is None:
            c = self.pr.asks({}, changes=False)[0][0]; g = self.t.ask(c, "graph", reach=14); self.G = {n["id"]: n for n in g["nodes"]}
        if self.tree is None:
            own = lambda k: [i for i, n in self.G.items() if n["alloc"] and n["movable"] and n["set"] == k]
            self.tree = dict(nodes=own(0), set1=own(1), set2=own(2), attrs={}, new=[])
        return self.G

    def path(self, goal, ws=0):
        """Fewest new points from what is taken to a passive. Weapon set points may hang on normal ones, not the other way round."""
        G = self.graph(); T = self.tree; fixed = {i for i, n in G.items() if n["alloc"] and not n["movable"] and not n["set"]}
        have = set(T["nodes"]) | fixed | (set(T[f"set{ws}"]) if ws else set()); block = (set(T["set1"]) | set(T["set2"])) - have
        if goal in have | block: return []
        prev = {i: None for i in have if i in G}; q = sorted(prev)
        for x in q:
            if x == goal: break
            for y in G[x]["links"]:
                if y in G and y not in prev and y not in block and not G[y]["fixed"]: prev[y] = x; q.append(y)
        if goal not in prev: return None
        L = []
        while goal is not None and goal not in have: L.append(goal); goal = prev[goal]
        return L[::-1]

    def passive(self, name, ws=0, attr=1):
        G = self.graph(); ids = [int(name)] if name.isdigit() else [i for i, n in G.items() if n["name"].lower() == name.lower()]
        P = [p for p in (self.path(i, ws) for i in ids if i in G) if p is not None]
        if not P: M.die(f"no passive '{name}' within 14 points")
        new = min(P, key=len)
        if not new: self.note.append(f"{name}: already taken"); return
        self.take(new, ws, attr)

    def take(self, ids, ws=0, attr=1):
        for i in ids:
            self.tree[f"set{ws}" if ws else "nodes"].append(i); self.tree["new"].append(i)
            if self.G[i]["attr"]: self.tree["attrs"][str(i)] = attr

    # ---- gear
    def text(self, slot):
        """The worn item as text that can be edited."""
        if slot in self.items: return self.items[slot]
        if slot not in self.worn: M.die(f"nothing worn in {slot}")
        L = [l.strip() for l in self.worn[slot].strip().splitlines() if "<ModRange" not in l]
        return "\n".join(l for l in L if not re.match(r"(Armour|Energy Shield|Evasion|Unique ID|Crafted|Prefix|Suffix):", l)).replace("&apos;", "'").replace("&amp;", "&")

    def edit(self, slot, what, arg):
        L = self.text(slot).split("\n"); at = next(i for i, l in enumerate(L) if l.startswith("Implicits:"))
        if what in ("rune", "anoint"):
            new = [f"{{enchant}}{{rune}}{x.strip()}" for x in arg.split("|")] if what == "rune" else [f"Allocates {arg.strip()}"]
            self.known([re.sub(r"\{[^}]*\}", "", x) for x in new])
            if what == "rune": L[at] = f"Implicits: {int(L[at].split()[1]) + len(new)}"; L[at + 1:at + 1] = new
            else: L += new
        elif what == "mod": new = [x.strip() for x in arg.split("|")]; self.known(new); L += new
        else:
            L = [l for l in L if not l.startswith("Quality:")]; at = next(i for i, l in enumerate(L) if l.startswith("Implicits:")); L.insert(at, f"Quality: {int(arg)}")
        self.items[slot] = "\n".join(L)

    def known(self, lines):
        for l, k in zip(lines, self.t.ask(None, "lines", lines=lines)):
            if not k.get("mod"): self.note.append(f"NOT COUNTED, PoB can't read it: {l}")

    # ---- gems
    def supports(self, skill, names):
        skill = self.mine(skill); self.skills[skill] = names; self.changes.setdefault(skill, {})["supports"] = names
        for n in names:
            tx = self.gems[n]["text"] or ""
            if re.search(r"(unable to|cannot( themselves)?|preventing it from) inflict(ing)? (Elemental Ailments|Shock)", tx, re.I): self.note.append(f"{n} stops {skill} from shocking. The row \"enemy not shocked\" shows what that can cost"); self.unshocks = True

    def add(self, spec, instead=None, ws=None):
        m = re.fullmatch(r"(.+?)(?: (?:level )?(\d+))?(?:\s*:\s*(.*))?", spec.strip()); n = self.gem(m[1], False); g = self.gems[n]
        top = max((k + 1 for k, c in enumerate(g["character_level"]) if c <= self.level), default=0)
        if n in self.skills: M.die(f"{n} is already in the build. Use \"{n} level N\" or \"{n} + support\"")
        self.changes[n] = dict(add=True, level=int(m[2] or top), **({"weapon_set": ws} if ws else {})); self.skills[n] = []
        if m[3]: self.supports(n, [self.gem(x, True) for x in m[3].split(",")])
        if instead: self.drop(instead)

    def drop(self, name):
        n = self.mine(name)
        if n in {g["skill"]["gem"] for g in self.pr.goals.values()}: M.die(f"{n} is one of the goals in profile.toml, so the score needs it. Add the new skill without dropping it, and compare the two by hand")
        del self.skills[n]; self.changes[n] = {"remove": True}

    # ---- the short lines
    def put(self, line):
        for x in filter(None, (s.strip() for s in line.split(";"))): self.one(x)
        return self

    def one(self, x):
        f = lambda rx: re.fullmatch(rx, x, re.I)
        if m := f(r"items? (\S+)(?: in (.+))?"):
            L = read_items(self.t, item_file(m[1]).read_text("utf-8")); it = L[0] if len(L) == 1 else M.die(f"{m[1]} holds {len(L)} items. Here it can only be one"); P = [self.slot(m[2])] if m[2] else self.places(it["type"])
            if len(P) > 1: M.die(f"say where it goes: " + " or ".join(f'"item {m[1]} in {label(p)}"' for p in P))
            if "Flask" in it["type"] or not P or P[0] not in SLOTS.values(): M.die(f"{it['name']} is a {it['type']}, which this character doesn't wear or PoB doesn't score")
            self.items[P[0]] = it["text"]; self.note += [f"NOT COUNTED, PoB can't read it: {l}" for l in it["bad"]]
        elif m := f(r"custom (.+)"): self.known([m[1]]); self.config["customMods"] = "\n".join(filter(None, [self.config.get("customMods"), m[1]]))
        elif m := f(r"fight (\w+)=(.+)"): v = m[2].strip(); real(self.t, {m[1]: v}, "this change"); self.config[m[1]] = {"true": True, "false": False}.get(v.lower()) if v.lower() in ("true", "false") else float(v) if re.fullmatch(r"[-+]?\d+(\.\d+)?", v) else v if re.match(r"enemyIsBoss$", m[1]) else M.die(f"'{v}' has to be a number, true or false")
        elif m := f(r"passives? (.+)"):
            for p in m[1].split(","):
                q = re.fullmatch(r"(.+?)(?: set ([12]))?(?: (str|dex|int))?", p.strip(), re.I); self.passive(q[1], int(q[2] or 0), {"str": 1, "dex": 2, "int": 3}[(q[3] or "str").lower()])
        elif m := f(r"refund ([\d, ]+)"):
            self.graph()
            for i in map(int, m[1].split(",")):
                k = next((k for k in ("nodes", "set1", "set2") if i in self.tree[k]), None) or M.die(f"passive {i} is not taken"); self.tree[k].remove(i); self.tree["cut"] = True
        elif m := f(r"(.+?) (rune|quality|mod|anoint) (.+)"): self.edit(self.slot(m[1]), m[2].lower(), m[3])
        elif m := f(r"drop (.+)"): self.drop(m[1])
        elif m := f(r"add (.+?)(?: set ([12]))?"): self.add(m[1], ws=int(m[2]) if m[2] else None)
        elif m := f(r"(.+?) for (.+?) on (.+)"):
            s = self.mine(m[3]); a, b = self.gem(m[1], True), self.gem(m[2], True)
            if b not in self.skills[s]: M.die(f"{s} has no {b}, only {', '.join(self.skills[s])}")
            self.supports(s, [a if n == b else n for n in self.skills[s]])
        elif m := f(r"(.+?) for (.+)"): self.add(m[1], m[2])
        elif m := f(r"(.+?) \+ (.+)"):
            s = self.mine(m[1]); new = [self.gem(n, True) for n in re.split(r"\s*[+,]\s*", m[2])]; dup = [n for n in new if n in self.skills[s]]
            if dup: self.note.append(f"{s} already has {', '.join(dup)}")
            fam = {y: n for n in self.skills[s] for y in self.gems[n].get("family") or []}
            for n in new:
                if n not in dup and (o := next((fam[y] for y in self.gems[n].get("family") or [] if y in fam), None)): self.note.append(f"{n} can't sit next to {o}, they are the same kind of support")
            self.supports(s, self.skills[s] + [n for n in new if n not in dup])
        elif m := f(r"(.+?) - (.+)"): s, n = self.mine(m[1]), self.gem(m[2], True); self.supports(s, [y for y in self.skills[s] if y != n])
        elif m := f(r"(.+?) level (\d+)"): self.changes.setdefault(self.mine(m[1]), {})["level"] = int(m[2])
        else: M.die(f"I don't understand '{x}'\n{HELP}")

    # ---- scoring
    def asks(self, extra=None):
        pr = self.pr; keep = pr.changes, pr.items; pr.changes, pr.items = self.changes, self.items
        cfg = {**self.config, **{k: v for k, v in (extra or {}).items() if k != "customMods"}}; cm = "\n".join(filter(None, [self.config.get("customMods"), (extra or {}).get("customMods")]))
        if cm: cfg["customMods"] = cm
        T = self.tree and {k: self.tree[k] for k in ("nodes", "set1", "set2", "attrs")}
        try: return pr.asks(dict(T, nodes=T["nodes"] + T["set1"] + T["set2"]) if T and (self.tree["new"] or self.tree.get("cut")) else {}, config=cfg)
        finally: pr.changes, pr.items = keep

    def slots_used(self): return len(self.skills)


def score(states, extra=None):
    pr = states[0].pr; L = [s.asks(extra) for s in states]; n = len(pr.goals)
    got = states[0].t.score([x for a in L for x in a]); return [pr.read(got[i * n:i * n + n]) for i in range(len(L))]


def xml_now(s):
    """The build with everything marked done, as PoB XML."""
    keys = set(s.pr.fight) | {k for g in s.pr.goals.values() for k in g["fight"]}; ctx = M.Context(s.pr.xml, {}, s.changes, s.items)
    T = s.tree and {k: s.tree[k] for k in ("nodes", "set1", "set2", "attrs")}
    if T: T["nodes"] = T["nodes"] + T["set1"] + T["set2"]
    return s.t.ask(ctx, "export", **({"tree": T} if T else {}), clear={k: 1 for k in sorted(keys)})["xml"]


def assume(t, pr):
    """Adds the idea named under [gear] assume to the build, unless it is done, rejected or gone."""
    n = pr.p.get("gear", {}).get("assume"); i = next((i for i in (load() or {}).get("idea", []) if i["name"] == n and i["status"] == "suggested" and i.get("try")), None)
    if i: pr.xml = xml_now(State(t, pr).put(i["try"]))


def use(t, pr):
    """Called for every command: the build in character.toml plus what is marked done replaces the one in the profile."""
    c = load(); real(t, pr.fight, "[fight] in profile.toml")
    for part in ("goals", "loops"):
        for k, g in pr.p.get(part, {}).items(): real(t, g.get("fight", {}), f"[{part}.{k}] in profile.toml")
    for k, g in pr.p.get("checks", {}).items(): real(t, g, f"[checks] {k} in profile.toml")
    if not c: return
    pr.xml = (paths.home() / "build.xml").read_text(); done = [i for i in c.get("idea", []) if i["status"] == "done" and i.get("try")]
    pr.since = [i["name"] for i in done]; pr.exported = c.get("exported")
    if done:
        s = State(t, pr)
        for i in done: s.put(i["try"])
        pr.xml = xml_now(s)
        pr.changes = {k: v for k, v in pr.changes.items() if not (v.get("add") and k in s.skills)}


# ---------------------------------------------------------------- output
low = lambda m, k: min(s[k] for s in m["stats"].values())


def head(pr, s, now, extra=""):
    print(f"Character: PoB export of {pr.exported}, level {s.level}" + (", plus: " + ", ".join(pr.since) if pr.since else "") + extra)
    wait = [i["name"] for i in s.c.get("idea", []) if i["status"] == "suggested"]
    if wait: print(f"{len(wait)} suggestions are not confirmed, so they are NOT included (./minmax next lists them)")
    print("1x = " + ", ".join(f"{show(k)} ({pr.goals[k]['skill']['gem']}) " + (f"{v:,.0f}" if v >= 100 else f"{v:.1f}") for k, v in now["goal"].items()) + f", effective health {M.ehp(now):,.0f}\nCounted in the fight: {fight(pr, s)}\n")


def line(name, m, b, pr, w):
    if "error" in m: return f"  {name[:w]:<{w}}  {m['error']}"
    sp = lambda k: ratio(m["stats"][k]["EffectiveMovementSpeedMod"], b["stats"][k]["EffectiveMovementSpeedMod"])
    return f"  {name[:w]:<{w}}" + "".join(f"{ratio(m['goal'][k], b['goal'][k]):>12}" for k in b["goal"]) + f"{ratio(M.ehp(m), M.ehp(b)):>8}" + "".join(f"{sp(k):>8}" for k in sorted(b["stats"])) + f"{low(m, 'SpiritUnreserved'):>7.0f}{low(m, 'LifeRegenRecovery'):>6.0f}  " + "/".join(f"{low(m, k + 'Resist'):.0f}" for k in ("Fire", "Cold", "Lightning", "Chaos"))


def title(b, w):
    """Move is movement speed. With two weapon sets there is one column for each."""
    return f"  {'':<{w}}" + "".join(f"{show(k):>12}" for k in b["goal"]) + "  health" + "".join(f"{'move' if len(b['stats']) == 1 else f'move {k}':>8}" for k in sorted(b["stats"])) + " spirit regen  fire/cold/light/chaos"


NICE = {"conditionEnemyShocked": "enemy shocked", "conditionEnemyHeavyStunned": "enemy heavily stunned", "conditionEnemyImmobilised": "enemy immobilised"}
def real(t, names, where):
    """Settings of the fight have to be ones PoB knows, because it ignores all others without a word."""
    import difflib
    known = t.ask(None, "config_names")
    for n in names:
        if n != "customMods" and n not in known: M.die(f"{where}: Path of Building has no setting called '{n}'" + (f". Did you mean {' or '.join(L)}?" if (L := difflib.get_close_matches(n, known, 3, .75)) else ""))


def fight(pr, s):
    """What the numbers take for granted, in words."""
    f = {**pr.fight, **s.config}; L = [f"level {f['enemyLevel']:g} {'boss' if f.get('enemyIsBoss') not in (None, 'None') else 'enemy'}"] if "enemyLevel" in f else []
    for k, v in f.items():
        if k in ("enemyIsBoss", "enemyLevel", "customMods") or v in (False, 0): continue
        n = NICE.get(k) or re.sub(r"(?<=[a-z])(?=[A-Z])", " ", re.sub(r"^(condition|multiplier|use|override)", "", k)).lower(); L.append(n if v is True else f"{n} {v:g}" if isinstance(v, (int, float)) else f"{n} {v}")
    return ", ".join(L or ["Path of Building's defaults"]) + (". No charges, Rage or temporary buffs" if len(L) < 2 else "")


def checks(s0, s, m, b, pr):
    """What to know before saying yes."""
    L = list(s.note)
    if "error" not in m:
        L += ["needs fixing: " + re.sub(r" \(weapon set \d\)", "", x) for x, _ in pr.broken(m, b) if re.match(r"(Str|Dex|Int|Spirit)\b", x)]
        if low(m, "LifeRegenRecovery") < 0: L.append(f"loses {-low(m, 'LifeRegenRecovery'):.0f} life per second")
    if s.slots_used() > s0.c.get("skill_slots", 99): L.append(f"no free skill slot ({s.slots_used()} skills, {s0.c['skill_slots']} slots). Say what to take out")
    return list(dict.fromkeys(L))


def refused(c, words):
    """Ideas the player turned down that these words mention."""
    return [f"you said no to {i['name']} on {i['date']}: {i.get('why', '')}" for i in c.get("idea", []) if i["status"] == "rejected" and any(k.lower() in words.lower() for k in i.get("match", [i["name"]]))]


# ---------------------------------------------------------------- items and flasks
def read_items(t, text):
    import listings
    out = []
    for part in re.split(r"^\s*-{3,7}\s*$|^(?=\s*Item Class:)", text, flags=re.M):   # the game itself puts 8 dashes between the parts of one item
        if not part.strip(): continue
        L = [listings.clean(l) for l in part.splitlines() if l.strip() and not re.match(r"\s*(-{8,}|\{.*\}|\(.*\))\s*$", l)]; k = t.ask(None, "lines", lines=L); at = next((i for i, x in enumerate(k) if x.get("base")), None)
        if at is None: M.die("no item type found in:\n" + part.strip() + "\nEach item needs its name, then its type (such as Sapphire Ring), then its stats. Put --- between two items")
        mods = [(l, x) for i, (l, x) in enumerate(zip(L, k)) if i > at and not (listings.HEAD.match(l) and not x.get("mod")) and not x.get("base")]; q = re.search(r"Quality:?\s*\+?(\d+)", part)
        uniq = bool(re.search(r"^\s*(rarity:\s*)?unique\s*$", part, re.I | re.M)); bad = [l for l, x in mods if not x.get("mod")]
        name = L[at - 1] if at and ":" not in L[at - 1] else L[at]
        # the charm slots are an implicit, everything else scores the same either way
        out.append(dict(name=name, base=k[at]["base"], type=k[at]["type"], lines=L, bad=bad,
                        text="\n".join([f"Rarity: {'UNIQUE' if uniq else 'RARE'}", name, k[at]["base"], f"Quality: {q[1] if q else 0}", "Implicits: 0"] + [l for l, x in mods if x.get("mod")])))
    return out


def item_file(name):
    """A file next to the player, or one saved with an idea in the character's folder."""
    return next((p for p in (Path(name), paths.home() / name) if p.is_file()), None) or M.die(f"there is no file {name}")


def flask(it, c, life, mana):
    """Flask numbers as printed in game. PoB doesn't score flasks, so this is plain arithmetic."""
    x = " ".join(it["lines"]).replace(",", ""); r = re.search(r"Recovers (\d+) (Life|Mana)(?: over)? ?([\d.]+)?", x, re.I); u = re.search(r"Consumes (\d+) of (\d+)", x, re.I)
    if not r: return [f"{it['name']}: add a line such as \"Recovers 1628 Life over 3 Seconds\""]
    kind = r[2].lower(); new = dict(amount=float(r[1]), seconds=float(r[3] or 0), uses=int(u[2]) // int(u[1]) if u else None); old = c.get("flasks", {}).get(kind); pool = life if kind == "life" else mana
    say = lambda f: f"{f['amount']:,.0f} per use ({f['amount'] / pool:.0%} of your {pool:,.0f} {kind}), " + (f"{f['amount'] / f['seconds']:,.0f} per second" if f.get("seconds") else "instant") + (f", {f['uses']} uses, {f['uses'] * f['amount']:,.0f} in total" if f.get("uses") else "")
    L = [f"{it['name']}: {say(new)}"]
    if old: L += [f"  worn: {say(old)}", f"  = {new['amount'] / old['amount']:.2f}x per use" + (f", {new['amount'] / new['seconds'] / (old['amount'] / old['seconds']):.2f}x per second" if new["seconds"] and old.get("seconds") else "") + (f", {new['uses'] * new['amount'] / old['uses'] / old['amount']:.2f}x in total" if new["uses"] and old.get("uses") else "")]
    else: L.append("  the worn one isn't in character.toml under [flasks]")
    rest = [l for l in it["lines"] if re.search(r"\d", l) and not re.search(r"Recovers \d|Consumes|Currently|Quality|Level", l)]
    return L + (["  also, not counted above: " + "; ".join(rest)] if rest else [])


# ---------------------------------------------------------------- commands
def cmd_try(a, t, pr):
    s0 = State(t, pr); pick = {i["name"].lower(): i for i in s0.c.get("idea", [])}; extra = {}; tag = []
    for n in a.assume or []:
        i = pick.get(n.lower()) or M.die(f"no idea called '{n}' in character.toml"); s0.put(i["try"]); tag.append(i["name"])
    s0.note = []
    for n in a.buff or []:
        k = next((k for k in s0.c.get("buffs", {}) if k.lower() == n.lower()), None) or M.die(f"no buff '{n}' under [buffs] in character.toml"); extra["customMods"] = "\n".join(filter(None, [extra.get("customMods"), s0.c["buffs"][k]])); tag.append(k + " running")
    if a.no_shock: extra["conditionEnemyShocked"] = False; tag.append("no shock")
    rows, flasks = [], []
    for x in a.change:
        m = re.fullmatch(r"items? (\S+)(?: in (.+))?", x.strip(), re.I)
        if not m: rows.append((x, s0.copy().put(pick[x.lower()]["try"] if x.lower() in pick and pick[x.lower()].get("try") else x), x)); continue
        for it in read_items(t, item_file(m[1]).read_text("utf-8")):
            if "Flask" in it["type"]: flasks.append(it); continue
            if it["type"] == "Jewel":
                s = s0.copy(); s.note += [f"NOT COUNTED, PoB can't read it: {l}" for l in it["bad"]] + ["counted by its stats alone, as if you had a free jewel socket"]
                s.config["customMods"] = "\n".join(filter(None, [s.config.get("customMods"), *it["text"].split("Implicits: 0\n", 1)[1:]])); rows.append((it["name"], s, it["name"] + " " + it["base"])); continue
            for sl in [s0.slot(m[2])] if m[2] else s0.places(it["type"]):
                if sl not in SLOTS.values(): M.die(f"{it['name']} is a {it['type']}, which this character doesn't wear")
                s = s0.copy(); s.items[sl] = it["text"]; s.note += [f"NOT COUNTED, PoB can't read it: {l}" for l in it["bad"]]
                rows.append((f"{it['name']} as {label(sl)}", s, it["name"] + " " + it["base"]))
    R = score([s0] + [s for _, s, _ in rows], extra); b = R[0]
    if "error" in b: M.die(b["error"])
    for (n, s, words), m in list(zip(rows, R[1:])):
        if s.unshocks and not a.no_shock: rows.append((f"{n}, enemy not shocked"[-52:], s0.copy(), "")); R += score([s], {**extra, "conditionEnemyShocked": False})
    head(pr, s0, b, "".join(", with " + x for x in tag)); w = max([len(n) for n, *_ in rows] + [10]); w = min(w, 52)
    if rows: print(title(b, w)); print(line("now", b, b, pr, w))
    for (n, *_), m in zip(rows, R[1:]): print(line(n, m, b, pr, w))
    if rows: print()
    for (n, s, words), m in zip(rows, R[1:]):
        new = s.tree and [i for i in s.tree["new"] if i not in (s0.tree or {}).get("new", [])]
        if new: print(f"{n}: {len(new)} point(s): " + " > ".join(f"{s.G[i]['name']} {i}" for i in new))
        for c in checks(s0, s, m, b, pr) + refused(s0.c, words): print(f"{n}: {c}")
    for n, s, _ in rows: alone(n, s0, s, extra)
    for f in flasks: print("\n".join(flask(f, s0.c, low(b, "Life"), low(b, "Mana"))))


def alone(name, s0, s, extra):
    """Damage of a newly added skill, which the goals don't cover. First part of the skill only."""
    pr = s.pr; keep = pr.goals, pr.sets, pr.stat_goal; pack = next((g["skill"]["gem"] for k, g in keep[0].items() if k == "pack"), None); out = {}
    for gem in [g for g, c in s.changes.items() if c.get("add") and g not in s0.skills]:
        try:
            for k, x in ((gem, s),) + (((pack, s0),) if pack else ()):
                pr.goals = {n: dict(skill=dict(gem=k, parts=[{}]), field="all", w=1, floor=None, fight=f) for n, f in (("boss", {}), ("pack", {"enemyIsBoss": "None", "conditionEnemyShocked": False}))}
                pr.sets, pr.stat_goal = {k: s.changes.get(k, {}).get("weapon_set", 1)}, {1: "boss"}; out[k] = score([x], extra)[0]["goal"]
        except (KeyError, SystemExit): continue
        finally: pr.goals, pr.sets, pr.stat_goal = keep
        if out.get(gem, {}).get("boss"): print(f"{name}: {gem} itself does {out[gem]['boss']:,.0f} per second on a boss that isn't stunned, and {out[gem]['pack']:,.0f} to each enemy in a pack" + (f" ({pack} now: {out[pack]['pack']:,.0f})" if pack in out else "") + ". Check by hand that this is per second and not per hit")


def order(s0, b, points, ws=0):
    """Best use of some points. Scores every passive in reach once, then builds an order from each of the most promising
    ones, taking the best gain per point each time. Several starts, because the single best next point can lead away from a better cluster."""
    pr = s0.pr; s0.graph(); eh = pr.tune.get("ehp_weight", .25)
    val = lambda m, o: pr.worth(m, o, (ws,) if ws else (1, 2)) + eh * 100 * math.log(M.ehp(m) / M.ehp(o))
    def look(s, cur, left, ids):
        P = [p for p in (s.path(i, ws) for i in ids) if p and len(p) <= left]; L = []
        for p in P: x = s.copy(); x.take(p, ws); L.append(x)
        return [(val(m, cur), p, x, m) for p, x, m in zip(P, L, score(L) if L else []) if "error" not in m]
    every = [i for i, n in s0.G.items() if not n["attr"] and n["type"] != "Socket" and not n["fixed"] and (n["type"] != "Keystone" or pr.tree.get("keystones"))]
    first = look(s0, b, points, every); per = sorted(first, key=lambda x: -x[0] / len(x[1])); tot = sorted(first, key=lambda x: -x[0])
    pool = list(dict.fromkeys(x[1][-1] for x in per[:25] + tot[:15])); best = (0, s0, [])
    for _, p, s, cur in list({x[1][-1]: x for x in per[:2] + tot[:4]}.values()):
        steps, left = [(p, cur)], points - len(p)
        while left > 0:
            L = look(s, cur, left, pool + [y for i in s.tree["new"] for y in s.G[i]["links"] if y in s.G and y in every])
            if not L: break
            v, p, s, m = max(L, key=lambda x: x[0] / len(x[1]))
            if v <= 0: break
            cur = m; left -= len(p); steps.append((p, cur))
        if val(cur, b) > best[0]: best = (val(cur, b), s, steps)
    return best[1:]


def cmd_next(a, t, pr):
    if not a.with_stun:   # damage first. Stun is still shown
        for g in pr.goals.values(): g["w"] *= g["field"] != "stun"
    s0 = State(t, pr); ideas = [i for i in s0.c.get("idea", []) if i["status"] == "suggested"]; calc = [i for i in ideas if i.get("try")]; S, ok = [], []
    for i in calc:
        try: S.append(s0.copy().put(i["try"])); ok.append(i)
        except SystemExit as e: print(f"{i['name']}: {e}. Already in the build? Then: ./minmax mark \"{i['name']}\" done")
    allin, off = s0.copy(), []
    for i in ok:
        try: x = allin.copy(); x.put(i["try"]); allin = x
        except SystemExit: off.append(i["name"])
    R = score([s0] + S + [allin]); b = R[0]
    if "error" in b: M.die(b["error"])
    head(pr, s0, b); today = datetime.date.today()
    def price(i):
        if "price" not in i and i.get("try") and all(re.match(r"\s*(passives?|refund|drop) ", x) for x in i["try"].split(";") if x.strip()): return "free"
        if "price" not in i: return "NO PRICE, look it up before recommending"
        d = i.get("price_date", i["date"]); old = (today - d).days
        return ("free" if not i["price"] else f"{i['price']:g} Ex, {d:%d %b}") + (f" ({old} days old, check again)" if i["price"] and old > 3 else "")
    L = sorted(zip(ok, S, R[1:]), key=lambda x: -pr.worth(x[2], b) if "error" not in x[2] else 1e9); w = min(max([len(i["name"]) for i in ok] + [12]), 52)
    if L:
        print("Upgrades, best damage first:"); print(title(b, w))
        for i, s, m in L: print(line(i["name"], m, b, pr, w) + "  " + price(i))
        print(line("all together", R[-1], b, pr, w) + (f"  (without {', '.join(off)})" if off else "")); print()
        for i, s, m in L:
            for c in checks(s0, s, m, b, pr): print(f"{i['name']}: {c}")
            if i.get("note"): print(f"{i['name']}: {i['note']}")
    if not ideas and not a.points: print("No suggestions are saved yet. To find some: ./minmax next --points 5 (passives), ./minmax supports SKILL, ./minmax uniques, ./minmax searches (gear to buy). Save the good ones with ./minmax idea")
    for i in ideas:
        if not i.get("try"): print(f"Not calculated: {i['name']} ({price(i)}). {i.get('note', '')}")
    if a.points:
        s, steps = order(s0, b, a.points, a.set or 0); print(f"\nPassives for {a.points} point(s)" + (f" in weapon set {a.set}" if a.set else "") + ", in this order (gains add up):"); n = 0
        for p, m in steps:
            for i in p: n += 1; print(f"  {n:>2}. {s.G[i]['name']} {i}" + (" (Strength)" if s.G[i]["attr"] else "") + f": {s.G[i]['sd'][:110]}")
            print("      " + ", ".join(f"{show(k)} {ratio(m['goal'][k], b['goal'][k])}" for k in b["goal"]) + f", health {ratio(M.ehp(m), M.ehp(b))}")
        if not steps: print("  nothing in reach helps")


def cmd_mark(a, t, pr):
    text = FILE().read_text(); parts = re.split(r"(?m)^(?=\[\[idea\]\])", text); hit = [k for k, p in enumerate(parts) if k and tomllib.loads(p)["idea"][0]["name"].lower() == a.name.lower()]
    if not hit: M.die(f"no idea called '{a.name}'. There are: " + (", ".join(i["name"] for i in load().get("idea", [])) or "none"))
    if a.status == "rejected" and not a.why: M.die("say why with --why, in the player's own words")
    p = re.sub(r"(?m)^status = .*$", f'status = "{a.status}"', parts[hit[0]]); p = re.sub(r"(?m)^date = .*$", f"date = {datetime.date.today()}", p)
    if a.why: p = re.sub(r"(?m)^why = .*\n", "", p); p = re.sub(r"(?m)^(status = .*)$", lambda m: m[1] + f"\nwhy = {json.dumps(a.why, ensure_ascii=False)}", p)
    parts[hit[0]] = p; new = "".join(parts); tomllib.loads(new); FILE().write_text(new); print(f"{a.name}: {a.status}")


def cmd_idea(a, t, pr):
    if any(i["name"].lower() == a.name.lower() for i in load().get("idea", [])): M.die("that idea exists. Use mark, or edit character.toml")
    if a.change:
        State(t, pr).put(a.change)   # refuse what can't be calculated
        def keep(m):   # a copy, because the pasted file may change or go
            f = paths.home() / "items" / f"{paths.tidy(a.name)}.txt"; f.parent.mkdir(exist_ok=True); k = 1
            while f.exists(): k += 1; f = f.with_name(f"{paths.tidy(a.name)}-{k}.txt")
            f.write_text(item_file(m[2]).read_text("utf-8"), "utf-8"); return f"{m[1]}items/{f.name}"
        a.change = re.sub(r"(?i)((?:^|;)\s*items? )(\S+)", keep, a.change)
    q = lambda x: json.dumps(x, ensure_ascii=False); d = datetime.date.today(); L = ["", "[[idea]]", f"name = {q(a.name)}", 'status = "suggested"', f"date = {d}"]
    if a.change: L.append(f"try = {q(a.change)}")
    if a.price is not None: L += [f"price = {a.price}", f"price_date = {d}"]
    if a.source: L.append(f"source = {q(a.source)}")
    if a.note: L.append(f"note = {q(a.note)}")
    new = FILE().read_text().rstrip() + "\n" + "\n".join(L) + "\n"; tomllib.loads(new); FILE().write_text(new); print(f"saved: {a.name}")


def imported():
    """A new export of this character already holds everything that was marked done."""
    x = FILE().read_text(); n = x.count('status = "done"'); x = x.replace('status = "done"', 'status = "in build"')
    FILE().write_text(re.sub(r"(?m)^exported = .*$", f"exported = {datetime.date.today()}", x))
    if n: print(f"{n} finished idea(s) are now part of the build")


def newest_skills(xml):
    """Importing again in PoB without "delete skills" keeps the older copies above the new ones. Only the last import counts."""
    at, end = M.active(xml, "Skill"); now = xml[at:end]   # the other skill sets stay as they are
    L = re.findall(r"[ \t]*<Skill [^>]*?(?:/>|>.*?</Skill>)\n?", now, re.S); names = [(re.search(r'nameSpec="([^"]*)"', x) or [0, ""])[1] for x in L]; seen, k = set(), len(L)
    while k and (not names[k - 1] or names[k - 1] not in seen): k -= 1; seen.add(names[k])
    old = {n for n in names[:k] if n}; both = old & seen
    if len(both) < 2 or len(both) < len(old) / 2: return xml   # the same gem twice, not a second import
    for x in L[:k]: now = now.replace(x, "", 1)
    xml = xml[:at] + now + xml[end:]
    if k: print(f"left out {k} skill copies from older imports, kept: {', '.join(names[k:])}")
    return xml


def changed(t, old, new):
    """What is different from the export before, to check which suggestions were really taken."""
    def read(x):
        c = M.Context(x, {}, {}, {}); i = t.ask(c, "info"); N = {str(n["id"]): n["name"] for n in t.ask(c, "graph", reach=1)["nodes"]}
        S = {f"{g['gem']}": f"level {g['level']}" + (f" q{g['quality']}" if g["quality"] else "") + ": " + (", ".join(g["supports"]) or "no supports") for g in i["groups"]}
        ids = re.search(r'<Spec [^>]*? nodes="([^"]*)"', x)[1].split(","); ws = {n: k for k in (1, 2) for n in (re.search(rf'<WeaponSet{k} nodes="([^"]*)"', x) or [0, ""])[1].split(",")}
        S.update({f"passive {n}": N.get(n, "ascendancy or quest passive") + (f" (set {ws[n]})" if n in ws else "") for n in ids})
        tidy = lambda r: "; ".join(l for l in (re.sub(r"\{[^}]*\}", "", q).strip() for q in r.splitlines()) if l and not re.match(r"<ModRange|Unique ID|Crafted|Prefix: None|Suffix: None|Rarity|LevelReq|Item Level|Implicits", l))
        S.update({n: tidy(r) for n, r in M.worn_items(x).items()}); return i["level"], S
    (l0, a), (l1, b) = read(old), read(new); print(f"\nSince the last export (level {l0} to {l1}):")
    for k in sorted(set(a) | set(b)):
        if a.get(k) != b.get(k): print(f"  {k}: " + (f"{a[k]}  ->  " if k in a else "new, ") + b.get(k, "gone"))
    print("Now mark each suggestion that is really in there: ./minmax mark NAME \"in build\"")
