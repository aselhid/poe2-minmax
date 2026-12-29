"""The rules of the game that Path of Building doesn't calculate: what a skill needs, spends and gives, and when. One small file per skill in rules/, and your own in my/rules/.
`./minmax rules` lists the skills of your build and which of them have rules. rules/README.md explains the format."""
import re, tomllib
import minmax as M, paths

CONFIDENCE = ("checked in game", "looked up", "worked out by hand")   # best first
WHEN = ("use", "hit", "crit", "stun", "kill", "ignite", "shock", "freeze", "spend", "end", "excess")
FROM = ("own", "attacks", "melee", "spells", "other melee", "other attacks", "any")
SHAPES = ("one", "circle", "cone", "line", "fan", "bounce")
num, text, flag, many = (int, float, str), (str,), (bool,), (list,)
COUNTER = dict(max=num, seconds=num, start=num, every=num, pause=num, loss=num, regen=num, pob=(dict,), blocked_by=text, held_only=many, about=text, source=(str, list), confidence=text)
GIVE = {"counter": text, "amount": num, "after": num, "every": num, "when": text, "from": (str, list), "per": text, "chance": num, "if": text}
SPEND = {"counter": text, "amount": num, "if": text, "part": text, "lines": many, "pob": (dict,)}
AREA = dict(shape=text, at=text, radius=num, grows=flag, angle=num, length=num, width=num, count=num, first=num, jump=num, times=num, overlap=flag, pierce=num, chain=num)
SCHEMA = dict(skill=text, source=(str, list), confidence=text, note=text, needs=(dict,), counter=(dict, COUNTER), spends=(list, SPEND), gives=(list, GIVE),
    part=(list, {"name": text, "if": text, "area": num}), combo=(list, dict(part=text, uses=(int,), hits=num, repeat_with=text)), extra=(list, {"when": text, "part": text, "hits": num, "if": text, "chance": num, "after": num, "area": (dict, AREA)}), stuns_primed=flag, time=num, reach=num, hits=num, heals=num,
    buff=(dict, {"name": text, "seconds": num, "per": text, "lines": many, "pob": (dict,), "if_spent": text, "longer": flag, "life_loss": num, "always": flag, "uses": num, "from": (str, list), "if": text}),
    channel=(dict, dict(spends=text, every=num, part=text, start=num)), summons=(dict, dict(count=num, seconds=num)), spreads=(dict, dict(radius=num, more=num, most=num, carries=many)), arms=(dict, {"when": text, "if": text, "from": (str, list), "hits": num, "part": text}), lasts=(dict, dict(seconds=num, limit=num, rate=num, damage=text, hit_too=flag, debuff=flag, part=text, on=text, every=num, times=num, **{"from": (str, list)})),
    trigger=(dict, {"when": text, "from": (str, list), "chance": num, "every": num, "full": text}),
    area=(dict, AREA))
LINE = {"text": text, "stat": text, "gives": (dict, GIVE), "more": (dict, dict(counter=text, chance=num)), "ramp": (dict, dict(per_second=num, most=num)), "twice": (dict, dict(chance=num)), "frozen_too": text, "source": (str, list), "confidence": text}
FIGHT = dict(primed=num, freeze=num, electrocute=num, shock=num, stun_harder=num, stun_recovery=num, flask_below=num, waves=(dict,), source=(str, list), confidence=text)


def slug(name): return re.sub(r"[^a-z0-9]+", "-", name.lower().replace("'", "")).strip("-")


def check(d, schema, at, bad):
    """Every field has to be one we know, with the right kind of value. A typo would otherwise silently change the result."""
    for k, v in d.items():
        if k not in schema: bad.append(f"{at}: unknown field '{k}'. There are: {', '.join(schema)}"); continue
        kind = schema[k]; sub = kind[1] if len(kind) == 2 and isinstance(kind[1], dict) else None; kinds = kind[:1] if sub else kind
        if isinstance(v, bool) and bool not in kinds or not isinstance(v, kinds): bad.append(f"{at}: '{k}' can't be {v!r}"); continue
        if sub is COUNTER and k == "counter":
            for n, c in v.items(): check(c, COUNTER, f"{at}, counter {n}", bad)
        elif sub: [check(x, sub, f"{at}, {k}", bad) if isinstance(x, dict) else bad.append(f"{at}: '{k}' needs tables") for x in (v if isinstance(v, list) else [v])]
        if k == "when" and v not in WHEN: bad.append(f"{at}: when = '{v}'. There are: {', '.join(WHEN)}")
        if k == "shape" and v not in SHAPES: bad.append(f"{at}: shape = '{v}'. There are: {', '.join(SHAPES)}")
        if k == "confidence" and v not in CONFIDENCE: bad.append(f"{at}: confidence = '{v}'. There are: {', '.join(CONFIDENCE)}")


def sourced(d, at, bad):
    if not d.get("source"): bad.append(f"{at}: no source. Say where the rule comes from: a page, or 'hovered the gem in game'")
    if not d.get("confidence"): bad.append(f"{at}: no confidence. One of: {', '.join(CONFIDENCE)}")


class Rules:
    def __init__(self, folders=None):
        self.skills, self.counters, self.lines, self.fight, self.files, self.bad = {}, {}, [], {}, {}, []
        for d in folders or [paths.ROOT / "rules", paths.MY / "rules"]:
            for f in sorted(d.glob("*.toml")) if d.exists() else []:
                try: self.add(tomllib.loads(f.read_text("utf-8")), f)
                except tomllib.TOMLDecodeError as e: self.bad.append(f"{f.name}: {e}")
        for n, r in self.skills.items():
            for c, x in r.get("counter", {}).items(): self.counters.setdefault(c, x)
        for n, r in self.skills.items(): self.names(r, self.files[n].name)
        for l in self.lines: self.names(l, "_lines.toml")

    def add(self, d, f):
        at = f.name
        if at == "_counters.toml":
            for n, c in d.items(): check(c, COUNTER, f"{at}, {n}", self.bad); sourced(c, f"{at}, {n}", self.bad)
            self.counters.update(d)
        elif at == "_lines.toml":
            for l in d.get("line", []): check(l, LINE, at, self.bad); sourced(l, f"{at}, {l.get('text') or l.get('stat')}", self.bad)
            self.lines += d.get("line", [])
        elif at == "_fight.toml": check(d, FIGHT, at, self.bad); sourced(d, at, self.bad); self.fight = {**self.fight, **d, "waves": {**self.fight.get("waves", {}), **d.get("waves", {})}}
        else:
            check(d, SCHEMA, at, self.bad); sourced(d, at, self.bad); n = d.get("skill")
            if not n: self.bad.append(f"{at}: no skill"); return
            if f.stem != slug(n): self.bad.append(f"{at}: the file of {n} has to be called {slug(n)}.toml")
            self.skills[n], self.files[n] = d, f

    def names(self, r, at):
        """Counters have to exist."""
        L = [x.get("counter") for k in ("gives", "spends") for x in (r.get(k) if isinstance(r.get(k), list) else [r.get(k)] if r.get(k) else [])] + [r.get("more", {}).get("counter"), r.get("channel", {}).get("spends"), r.get("trigger", {}).get("full")] + list(r.get("needs", {}))
        for c in L:
            if c and c not in self.counters: self.bad.append(f"{at}: no counter called '{c}'. There are: {', '.join(self.counters)}")

    def sound(self):
        if self.bad: M.die("something is wrong in the rules:\n  " + "\n  ".join(self.bad))
        return self


AT = ("crowd", "front", "you")


def fit(R, t, names):
    """What is wrong in the rules of these skills when compared with Path of Building: names in formulas, parts, and whom or what a rule waits for."""
    import sim
    F = {f["name"]: f for f in t.ask(None, "facts", names=sorted(names))}; out = set(t.ask(None, "outputs")) | {"power", "spent", "corpses", "level"}; bad = []; gems = set(t.ask(None, "gems")); config = set(t.ask(None, "config_names"))
    buffs = {r["buff"].get("name", n).lower() for n, r in R.skills.items() if r.get("buff")}; counters = {c.lower() for c in R.counters}
    for n in sorted(names):
        r, f = R.skills[n], R.files[n].name
        if not F[n].get("sets"): bad.append(f"{f}: PoB knows no skill called '{n}'"); continue
        known = out | {k for s in F[n]["sets"] for k in s["stats"]}
        bad += [f"{f}: PoB knows no '{w}' for this skill" for x in formulas(r) for w in words(x) if w not in known]
        labels = {s["label"] for s in F[n]["sets"]}; bad += [f"{f}: no part '{p}', only {', '.join(sorted(labels))}" for p in [x.get("name") for x in r.get("part", [])] + [x.get("part") for k in ("combo", "extra", "spends") for x in r.get(k, [])] + [r.get(k, {}).get("part") for k in ("channel", "lasts", "arms")] if p and p not in labels]
        def walk(d):
            for k, v in d.items():
                if k == "carries": bad.extend(f"{f}: carries = '{x}', but no rules file of that name says debuff = true" for x in v if not R.skills.get(x, {}).get("lasts", {}).get("debuff"))
                elif isinstance(v, dict) and k != "pob": walk(v)
                elif k == "pob": bad.extend(f"{f}: PoB has no setting '{x}'" for x in v if x not in config)
                elif k == "from": bad.extend(f"{f}: from = '{x}'. There are: {', '.join(FROM)}, or the name of a skill" for x in (v if isinstance(v, list) else [v]) if x not in FROM and x not in gems)
                elif k == "at" and v not in AT: bad.append(f"{f}: at = '{v}'. There are: {', '.join(AT)}")
                elif k == "per" and v != "power" and v.lower() not in counters: bad.append(f"{f}: per = '{v}' is neither 'power' nor a counter")
                elif k == "damage" and v not in out: bad.append(f"{f}: damage = '{v}'. PoB has: {', '.join(sorted(x for x in out if x.endswith(('DPS', 'Dot'))))}")
                elif k in ("if", "if_spent", "blocked_by"):
                    x = re.sub(r"^(no|full|\d+) ", "", v).lower()
                    if x not in counters | buffs and v not in sim.CONDITIONS: bad.append(f"{f}: {k} = '{v}'. There are: {', '.join(sim.CONDITIONS)}, a counter or a buff")
                elif isinstance(v, list): [walk(x) for x in v if isinstance(x, dict)]
        walk(r)
    return bad


def words(x):
    """The PoB names in a formula such as "base_skill_effect_duration / 1000" or "1 + corpses_to_consume"."""
    return [w for w in str(x).split(" ") if w and not re.fullmatch(r"[-+*/]|[\d.]+", w)] if isinstance(x, str) else []


def value(x, scope):
    """A number, or a formula read from left to right: names from PoB, numbers and + - * / with spaces around them. A name this gem doesn't have counts as 0."""
    if not isinstance(x, str): return x
    total, op = 0.0, "+"
    for w in x.split():
        if w in "+-*/": op = w; continue
        v = float(w) if re.fullmatch(r"[\d.]+", w) else float(scope.get(w, 0) or 0)
        total = total + v if op == "+" else total - v if op == "-" else total * v if op == "*" else total / v if v else 0
    return total


def fill(line, scope, times=1): return re.sub(r"\{([^}]+)\}", lambda m: f"{value(m[1], scope) * times:g}", line)


def formulas(r):
    """Every formula in a rule, to check its names against PoB."""
    out = []
    def walk(d, schema):
        for k, v in d.items():
            kind = schema.get(k, ())
            if kind == num and isinstance(v, str) and v != "all": out.append(v)
            elif k == "lines": out.extend(m for l in v for m in re.findall(r"\{([^}]+)\}", l))
            elif k == "counter" and isinstance(v, dict): [walk(c, COUNTER) for c in v.values()]
            elif len(kind) == 2 and isinstance(kind[1], dict): [walk(x, kind[1]) for x in (v if isinstance(v, list) else [v])]
    walk(r, SCHEMA); return out


HINTS = r"Power Charge|Frenzy Charge|Endurance Charge|Charges?\b|Combo|Infusion|Rage\b|Glory|Corpse|Seal|Totem|Minion|Buff\b|Consum\w+|Channel|Trigger\w*|Remnant|Warcry|Empower\w*|Persistent|Curse|Mark\b"


def cmd_rules(a, t, pr):
    R = Rules()
    if a.skill:
        for f in t.ask(None, "facts", names=a.skill):
            if not f.get("sets"): print(f"\n{f['name']}: PoB knows no skill with this name"); continue
            print(f"\n{f['name']}\n  {f['description']}\n  kind: {', '.join(f['types'])}")
            for s in f["sets"]: print(f"  part '{s['label']}':"); [print(f"    {n} = {v:g}") for n, v in sorted(s["stats"].items())]
            print(f"  rules: {R.files[f['name']].relative_to(paths.ROOT) if f['name'] in R.skills else 'none. Write my/rules/' + slug(f['name']) + '.toml, see rules/README.md'}")
        return
    if a.check:
        bad = R.bad + fit(R, t, R.skills); lines = []
        for n, r in R.skills.items():
            lines += [(R.files[n].name, re.sub(r"\{[^}]+\}", "10", l)) for b in [r.get("buff", {}), *r.get("spends", [])] for l in b.get("lines", [])]
        stats = set(t.ask(None, "stat_names")); bad += [f"_lines.toml: no skill in PoB has the stat '{l['stat']}'" for l in R.lines if l.get("stat") and l["stat"] not in stats]
        if lines: bad += [f"{f}: PoB can't read '{l}'" for (f, l), ok in zip(lines, t.ask(None, "lines", lines=[l for _, l in lines])) if not ok.get("mod")]
        if bad: M.die("something is wrong in the rules:\n  " + "\n  ".join(bad))
        return print(f"{len(R.skills)} skills, {len(R.counters)} counters and {len(R.lines)} lines, all fine")
    R.sound(); import character as C; s = C.State(t, pr); print("Rules for the skills of your build:\n"); F = {f["name"]: f for f in t.ask(None, "facts", names=list(s.skills))}
    for n in s.skills:
        if n in R.skills: r = R.skills[n]; print(f"  {n:<28} {r['confidence']}{'' if R.files[n].is_relative_to(paths.ROOT / 'rules') else ', your own file'}"); continue
        hint = sorted(set(m[0] for m in re.finditer(HINTS, F.get(n, {}).get("description") or ""))); print(f"  {n:<28} no rules, only PoB's numbers count" + (f". Its text mentions {', '.join(hint)}, so a simulation may miss something" if hint else ". Nothing in its text suggests that it needs any"))
