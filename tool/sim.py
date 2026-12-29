"""Plays the loops from profile.toml second by second, to see whether Mana, charges, Rage, Life and the rest hold up. `./minmax sim`.
Costs, speeds and damage come from Path of Building. What skills need, spend and give comes from the files in rules/."""
import math, random, re, statistics
import minmax as M, character as C, rules as RU, allies

RUNS = 100
AILMENTS = ("Ignite", "Bleed", "Poison")   # only the strongest ones count, as many as PoB says can be active at once
HELD = ("electrocute", "freeze")           # what holds an enemy in place besides a Heavy Stun


# ---------------------------------------------------------------- steps
def step(x):
    """'Shred until primed', 'Fireball 3 times', 'wait 2 s', 'Rend if Power Charge and no Rend' as (skill, how, amount, conditions)."""
    x, _, cond = x.partition(" if "); how, n = "once", 1
    if m := re.fullmatch(r"(.+) until (primed|empty)", x): x, how = m[1], m[2]
    elif m := re.fullmatch(r"(.+) until (\d+) left", x): x, how, n = m[1], "left", int(m[2])
    elif m := re.fullmatch(r"(.+) until (.+)", x): x, how, n = m[1], "until", m[2].strip()
    elif m := re.fullmatch(r"(.+) (\d+) times?", x): x, how, n = m[1], "times", int(m[2])
    elif m := re.fullmatch(r"(.+) ([\d.]+) s", x): x, how, n = m[1], "seconds", float(m[2])
    elif m := re.fullmatch(r"(wait) ([\d.]+)", x): x, how, n = m[1], "seconds", float(m[2])
    return x.strip(), how, n, [c.strip() for c in cond.split(" and ")] if cond else []


CONDITIONS = {"ready": lambda f: f.ready(f.now), "stunned": lambda f: f.t < f.stunned, "not stunned": lambda f: f.t >= f.stunned, "primed": lambda f: f.primed(), "frozen": lambda f: f.frozen(), "electrocuted": lambda f: f.t < f.ill.get("electrocute", 0), "shocked": lambda f: f.t < f.ill.get("shock", 0), "ignited": lambda f: f.t < f.ill.get("ignite", 0) or any(a == "Ignite" and any(u > f.t for u, _ in S) for (a, _), S in f.dots.items()), "pack": lambda f: not f.boss}
NOW = ("stunned", "not stunned", "primed", "frozen", "electrocuted", "shocked", "ignited")   # about the enemy, so they count at the moment of the hit


# ---------------------------------------------------------------- damage over time
def ail(store, t, skill, p, hits, rng, landed=False):
    """New Ignites, Bleeds and Poisons from some hits. Returns how many ignited."""
    lit = 0
    for a in AILMENTS:
        if not p.get(a + "DPS") or not p.get(a + "Duration"): continue
        most = max(1, p.get(a + "StacksMax", 1))
        if not p["hit"] or a + "StackPotential" not in p: store[a, skill] = [(t + p[a + "Duration"], p[a + "DPS"])]; continue   # a cloud poisons as long as it is there
        one = p[a + "DPS"] / min(most, max(p[a + "StackPotential"] * most, 1e-9)); n = hits * (1 if landed else p.get("HitChance", 100) / 100) * p.get(a + "Chance", 100) / 100   # PoB's number is for using the skill without a pause
        new = int(n) + (rng.random() < n % 1); lit += new if a == "Ignite" else 0
        if new: store[a, skill] = ([x for x in store.get((a, skill), []) if x[0] > t] + [(t + p[a + "Duration"], one)] * new)[-int(most):]; store["most", a] = int(most)
    return lit


def burning(store, t):
    """Damage per second of everything ail() left on one enemy."""
    out = 0
    for a in AILMENTS:
        if L := sorted((v for (kind, _), S in store.items() if kind == a for until, v in S if until > t), reverse=True): out += sum(L[:store.get(("most", a), 1)])
    return out


def ticks(debuffs, start, end):
    """Damage of debuffs that don't stack, such as Essence Drain: at every moment the strongest of each skill counts."""
    out = 0
    for n, L in debuffs.items():
        at = start
        for until, rate in sorted(L, key=lambda x: -x[1]):
            if (stop := min(until, end)) > at: out += rate * (stop - at); at = stop
        debuffs[n] = [x for x in L if x[0] > end]
    return out


# ---------------------------------------------------------------- the numbers from Path of Building
class Kit:
    """What one version of the character can do. Every combination of buffs is asked from PoB when a fight first reaches it."""
    def __init__(self, s, loop, R, ask=None):
        self.s, self.loop, self.R, self.asked, self.mixed = s, loop, R, {}, {}; self.rolls = False; self.answer = ask or self.pob; base = self.answer(((None, (), ""),), None)[0]
        self.skills, self.pools, self.odd = base["skills"], {1: base["pools"].get("1") or base["pools"]["2"], 2: base["pools"].get("2") or base["pools"]["1"]}, []
        steps = [step(x) for x in [*loop.get("steps", []), *loop.get("after", [])]]; self.names = [n for n in dict.fromkeys([x[0] for x in steps] + loop.get("always", [])) if n not in ("wait", "dodge")]
        for n in self.names + [loop[x] for x in ("filler",) if loop.get(x)]:
            if n not in self.skills: M.die(f"the loop uses {n}, which the character doesn't have. There are: {', '.join(self.skills)}. If the player has it, export the build again, or try it with --with \"add {n}\"")
        self.auto = [n for n in self.skills if rule(R, n).get("trigger") and n not in self.names]   # skills that trigger themselves
        self.held = [n for n in self.skills if rule(R, n).get("buff", {}).get("always")]; self.arms = [n for n in self.skills if rule(R, n).get("arms") and loop.get("waves")]
        self.minions = [n for n, g in self.skills.items() if g["parts"][0].get("actor", {}).get("persistent") and n not in loop.get("always", [])]; self.metas = [n for n, g in self.skills.items() if any((g.get("meta") or {}).values())]
        got = {x for n in self.metas for m in self.skills[n]["meta"].values() if m for x in m["gives"]}
        self.holds = not loop.get("waves") and loop.get("boss", True) and loop.get("immobilise", bool(got & {"freeze"})); set_ = {**(s.pr.fight if s else {}), **(s.config if s else {}), **loop.get("fight", {})}.get("conditionEnemyShocked")
        self.rolls = not set_ and (loop.get("waves") or loop.get("roll_shock", "shock" in got)); self.frozen_too = {}
        free = lambda g: g["attack"] and not g["parts"][0].get("ManaCost") and not g["parts"][0].get("ManaPerSecondCost") and not g["parts"][0].get("Cooldown") and g["parts"][0].get("Speed")
        self.filler = loop.get("filler") or max((n for n, g in self.skills.items() if free(g) and not rule(R, n).get("needs")), key=lambda n: self.skills[n]["parts"][0].get("TotalDPS", 0), default=None)
        self.only = list(dict.fromkeys(self.names + self.auto + ([self.filler] if self.filler else []) + self.minions + self.metas + self.arms))
        self.rules = {n: rule(R, n) for n in self.skills if rule(R, n)}; self.gives, self.more, self.ramp, self.twice, self.gentle = {}, [], {}, {}, {n for n in self.skills if self.sup(n).get("cannot_cause_stun_but_allow_stun_buildup")}; self.source = [n for n in self.skills if n in self.rules and (n in self.only or n in self.held or any(g.get("from", "own") != "own" for g in self.rules[n].get("gives", [])))]   # what the result rests on
        for n in self.skills:
            for g in self.rules.get(n, {}).get("gives", []) if n in self.only or any(g.get("from", "own") != "own" for g in self.rules.get(n, {}).get("gives", [])) else []: self.give(g, n, self.scope(n), 0)
        for l in R.lines:
            if l.get("text"):
                for x in base["lines"]:
                    if m := re.fullmatch(l["text"], x["text"]): self.line(l, {"$1": float(m[1]) if m.groups() else 1}, None, x["set"]); x["used"] = True
            else:
                for n in self.only:
                    if v := self.sup(n).get(l["stat"], 0): self.line(l, {**self.sup(n), "stat": v}, n, 0)
        used = {g["counter"] for L in self.gives.values() for g in L} | {x["counter"] for n in self.only for x in self.rules.get(n, {}).get("spends", [])} | {c for n in self.only for c in self.rules.get(n, {}).get("needs", {})} | {self.rules[n]["channel"]["spends"] for n in self.only if self.rules.get(n, {}).get("channel", {}).get("spends")} | {self.rules[n]["trigger"]["full"] for n in self.only if self.rules.get(n, {}).get("trigger", {}).get("full")} | set(loop.get("start", {})) | ({"Rage"} if any(self.skills[n]["parts"][0].get("RageCost") for n in self.only) else set())
        for c in loop.get("start", {}):
            if c not in R.counters: M.die(f"no counter called '{c}' in the start of the loop. There are: {', '.join(R.counters)}")
        self.counters = {}
        for c in used:
            d = R.counters[c]; own = next((self.scope(n) for n in self.skills if c in self.rules.get(n, {}).get("counter", {})), {}); val = lambda k, ws, default: RU.value(d[k], {**own, **self.pools[ws]}) if k in d else default
            self.counters[c] = dict(d, max=val("max", 1, 99), hold={ws: val("seconds", ws, math.inf) for ws in (1, 2)}, regen={ws: val("regen", ws, 0) for ws in (1, 2)})
        self.scaling = [c for c, d in self.counters.items() if d.get("pob") and d["max"] > 0]
        names = "|".join(re.escape(c) for c in R.counters if c != "Corpse")
        for x in base["lines"]:
            if not x.get("used") and re.search(rf"\b({names})s?\b", x["text"]) and re.match(r"(Gain|Lose|Regenerate|\d+% (Surpassing )?chance|Recover|Skills Cost|No Inherent)", x["text"]): self.odd.append(f"{x['text']} ({x['from']})")
        self.odd += [f"{sp['name']} in {n} also leaves {' and '.join(sp['leaves'])}" for n in self.metas for m in list(self.skills[n]["meta"].values())[:1] if m for sp in m["spells"] if sp.get("leaves")]
        self.odd += [f"{n}, which needs a rules file" for n, g in self.skills.items() if n not in self.rules and n not in self.only and any(p.get("AverageDamage") for p in g["parts"]) and ("Herald" in n or g.get("energy"))]
        self.shocks = "'shocked'" in repr([loop.get("steps"), [self.rules.get(n) for n in self.only]]) or any(x.strip() == "shocked" for y in steps for x in y[3])
        self.lead = {n: next((p["part"] for p in g["parts"] if p.get("TotalDPS")), None) for n, g in self.skills.items() if n not in self.rules and not g["parts"][0].get("TotalDPS")}   # a thrown trap does nothing itself, what it sets off does
        self.combo = {}
        for n in self.only:
            if L := self.rules.get(n, {}).get("combo"): self.combo[n] = [(x["part"], RU.value(x.get("hits", 1), self.scope(n))) for x in L for _ in range(x.get("uses", 1) * (2 if x.get("repeat_with") in self.skills[n].get("names", []) else 1))]
        for g in s.pr.goals.values() if s else []:   # an order written down in the goals comes first
            n, P = g["skill"]["gem"], g["skill"]["parts"]
            if len(P) > 1 and n in self.skills: self.combo[n] = [(p["part"], p.get("hits", 1)) for p in P for _ in range(p.get("uses", 1) * (2 if p.get("repeat_with") and any(p["repeat_with"] in x for x in s.skills.get(n, [])) else 1))]
        self.ask([(c, (), st) for c in (None, *self.scaling) for st in (("", "stun") if loop.get("boss", True) else ("",))])
        allies.check(loop, self, M.die)

    def sup(self, n): x = self.skills[n]["supports"]; return x if isinstance(x, dict) else {}
    def scope(self, n): p = self.skills[n]["parts"][0]; return {**{k: v for k, v in p.items() if isinstance(v, (int, float))}, **p["const"], "power": power(self.loop), "level": self.skills[n]["level"]}
    def give(self, g, skill, scope, ws):
        """The formulas that don't change during a fight are worked out here."""
        self.gives.setdefault(g.get("when", "use"), []).append(dict(g, skill=skill, ws=ws, amount=RU.value(g.get("amount", 1), scope), chance=RU.value(g.get("chance", 1), scope), after=RU.value(g.get("after", 0), scope), every=RU.value(g.get("every", 0), scope), **{"from": g.get("from", "own")}))
    def line(self, l, scope, skill, ws):
        if g := l.get("gives"): self.give(g, skill, scope, ws)
        if l.get("frozen_too"): self.frozen_too[l["frozen_too"]] = self.frozen_too.get(l["frozen_too"], set()) | ({1, 2} if not ws else {ws})
        if m := l.get("ramp"): self.ramp[skill] = (RU.value(m["per_second"], scope), RU.value(m["most"], scope))
        if m := l.get("twice"): self.twice[skill] = RU.value(m["chance"], scope)
        if m := l.get("more"): self.more.append((m.get("counter"), skill, ws, RU.value(m["chance"], scope)))

    def pob(self, keys, only):
        """One answer per (full counter, active buffs, state of the enemy)."""
        s, pr, jobs = self.s, self.s.pr, []
        for full, on, stun in keys:
            cfg = {**pr.fight, **s.config, **self.loop.get("fight", {})}
            for c in getattr(self, "scaling", []): cfg.update({k: v if c == full else type(v)(0) for k, v in self.counters[c]["pob"].items()})
            for word, name in (("stun", "HeavyStunned"), ("freeze", "Frozen"), ("electrocute", "Electrocuted")):
                if word in stun: cfg.update({"conditionEnemyImmobilised": True, "conditionEnemy" + name: True})
            if self.rolls and not self.loop.get("waves"): cfg.update(conditionEnemyShocked="shock" in stun, conditionShockEffect=self.loop.get("shock_effect", 20))
            if any(self.rules.get(n, {}).get("channel") for n in getattr(self, "ramp", {})): cfg["multiplierChannelling"] = 0   # the ramp is added here, second by second
            for _, _, pob in on: cfg.update(pob)
            cm = [s.config.get("customMods")] + [l for _, lines, _ in on for l in lines]
            if any(cm): cfg["customMods"] = "\n".join(filter(None, cm))
            T = s.tree and (s.tree["new"] or s.tree.get("cut")) and dict({k: s.tree[k] for k in ("set1", "set2", "attrs")}, nodes=s.tree["nodes"] + s.tree["set1"] + s.tree["set2"])
            jobs.append((M.Context(pr.xml, cfg, s.changes, s.items), "resources", dict({"tree": T} if T else {}, **({"only": only} if only else {}), **({"both": True} if self.loop.get("weapon_set") == 2 else {}))))
        return s.t.ask_many(jobs)

    def ask(self, states):
        """states: (full counter, active buffs, state of the enemy). Buffs are (name, lines, ((config, value), ...))."""
        new = [k for k in dict.fromkeys(states) if k not in self.asked]
        if new: self.asked.update(zip(new, self.answer(new, self.only)))
        return [self.asked[k] for k in states]

    def look(self, f, on, get, without=None):
        """A number that depends on the state of the fight. Between an empty and a full counter it grows in a straight line, and several counters multiply."""
        frac = [(c, min(1, round(f.n[c] / self.counters[c]["max"], 3))) for c in self.scaling if f.n[c] > 0 and c != without]; stun = f.state(); A = self.ask([(c, on, stun) for c in (None, *(c for c, _ in frac))]); a = get(A[0]); out = dict(a)
        for (c, x), r in zip(frac, A[1:]):
            b = get(r)
            for k, v in b.items():
                if isinstance(v, (int, float)): v0 = a.get(k, 0); out[k] = out.get(k, 0) * (1 + (v / v0 - 1) * x) if v0 else out.get(k, 0) + v * x
        return out

    def part(self, f, skill, name=None, extra=(), ws=None):
        """One part of a skill as it is right now."""
        on = tuple(sorted((*f.mods.values(), *extra))); ws = ws or f.ws; key = (skill, name, ws, on, f.state(), *(round(f.n[c], 1) for c in self.scaling))
        if key not in self.mixed: self.mixed[key] = ready(self.look(f, on, lambda r: inset(next((p for p in r["skills"][skill]["parts"] if p["part"] == name), r["skills"][skill]["parts"][0]), ws)))
        return self.mixed[key]

    def actor(self, f, skill, ws=None): return self.own(f, ("actor", skill), ws, lambda r, ws: inset(r["skills"][skill]["parts"][0], ws)["actor"])
    def spell(self, f, meta, i): return self.own(f, ("spell", meta, i), None, lambda r, ws: r["skills"][meta]["meta"][str(ws)]["spells"][i])
    def own(self, f, what, ws, get):
        on = tuple(sorted(f.mods.values())); ws = ws or f.ws; key = (*what, ws, on, f.state(), *(round(f.n[c], 1) for c in self.scaling))
        if key not in self.mixed: p = self.look(f, on, lambda r: get(r, ws)); p["TotalDPS"] = 0; self.mixed[key] = ready(p)   # one hit at a time
        return self.mixed[key]

    def pool(self, f, without=None):
        on = tuple(sorted(f.mods.values())); key = (f.ws, without, on, f.state(), *(round(f.n[c], 1) for c in self.scaling))
        if key not in self.mixed: self.mixed[key] = self.look(f, on, lambda r: r["pools"].get(str(f.ws)) or next(iter(r["pools"].values())), without)
        return self.mixed[key]


def rule(R, n): return R.skills.get(n) or R.skills.get(re.sub(r" #\d+$", "", n), {})   # "Stormhunt #2" is the second gem of that name
def power(loop): return loop.get("power", 20 if loop.get("boss", True) else 1)
def inset(p, ws): return p.get("bySet", {}).get(str(ws)) or p


def ready(p):
    """Average damage and buildup of one hit."""
    chance = p.get("HitChance", 100) / 100; p["hit"] = p["TotalDPS"] / p["Speed"] if p.get("Speed") and p.get("TotalDPS") else p.get("AverageDamage", 0)
    p["stun"], p["freeze"], p["electrocute"] = (p.get(k + "BuildupAvg", 0) * chance for k in ("HeavyStun", "Freeze", "Electrocute")); return p


# ---------------------------------------------------------------- one fight
class Fight:
    def __init__(self, k, loop, seed, free=(), flask=None, log=None):
        self.k, self.loop, self.rule, self.rng, self.free, self.log = k, loop, k.R.fight, random.Random(seed), free, log
        self.boss = loop.get("boss", True); st = loop.get("start", {}); self.t, self.ws, self.now = 0.0, loop.get("weapon_set", 1), ""; self.stunned, self.bars, self.last_stun, self.dead = 0.0, {"stun": 0.0, "freeze": 0.0, "electrocute": 0.0}, -99.0, False; self.power, self.debuffs, self.hits, self.happens = power(loop), {}, [], sorted(loop.get("events", []), key=lambda e: e["at"])
        self.n = {c: float(d["max"] if c in free else min(st.get(c, RU.value(d.get("start", 0), {})), d["max"])) for c, d in k.counters.items()}; self.end = {c: d["hold"][1] for c, d in k.counters.items()}; self.gained = dict.fromkeys(self.n, -99.0); self.counted = dict.fromkeys(self.n, -99.0)
        self.buffs, self.mods, self.loss, self.cool, self.things, self.dots, self.fired, self.depth = {}, {}, {}, {}, [], {}, {}, 0; self.later, self.left, self.ill, self.last = [], {}, {}, {}
        self.damage, self.channeled, self.rounds, self.spent, self.curve, self.missed = 0.0, 0.0, [], {}, [], {}; self.short, self.waited, self.idle = None, 0.0, 0.0
        for n in k.held: self.mod(n, k.rules[n]["buff"], 0)
        pool = k.pool(self); self.top, self.toplife = pool["Mana"], pool["Life"]; self.mana, self.life = self.top, self.toplife; self.low, self.lowlife = self.mana, self.life
        self.flask, self.drinks, self.drink_until = flask, 0, 0.0; self.sums, self.full_at = dict.fromkeys(self.n, 0.0), {}; self.energy = allies.Energy(self); self.minions = allies.Minions(self)

    def say(self, x):
        if self.log is not None: self.log.append(f"  {self.t:6.1f}s  {x:<44} mana {self.mana:4.0f}" + "".join(f"  {c.lower()} {v:.0f}" for c, v in self.n.items() if c != "Corpse") + (f"  stun bar {min(self.bars['stun'], 100):3.0f}%" if self.boss else ""))

    # ---- conditions
    def ready(self, skill): return len([x for x in self.cool.get(skill, []) if x > self.t + 1e-9]) < max(1, self.k.skills[skill]["parts"][0].get("StoredUses", 1) if skill in self.k.skills else 1)
    def primed(self): return self.boss and self.t >= self.stunned and self.bars["stun"] >= self.loop.get("primed", self.rule["primed"])
    def frozen(self): return self.t < self.ill.get("freeze", 0) or self.ws in self.k.frozen_too.get("electrocute", ()) and self.t < self.ill.get("electrocute", 0)
    def state(self):
        """What PoB has to know about the enemy. It takes one thing that holds the enemy in place at a time."""
        held = "stun" if self.boss and self.t < self.stunned else next((x for x in HELD[::-1] if self.k.holds and self.t < self.ill.get(x, 0)), "")
        return held + (" shock" if self.k.rolls and not self.loop.get("waves") and self.t < self.ill.get("shock", 0) else "")
    def wield(self, skill):
        """A skill that works in both weapon sets is used in the one you hold."""
        g = self.k.skills[skill]
        if not g[f"set{self.ws}"]: self.ws = 3 - self.ws; self.minions.weapons()
    def is_(self, c):
        """'Power Charge', '5 Combo', 'full Rage', 'no Rend' (a buff or a counter), 'ready', 'stunned', 'primed' ..."""
        if c in CONDITIONS: return CONDITIONS[c](self)
        m = re.fullmatch(r"(?:(no|full|\d+) )?(.+)", c); how, name = m[1], m[2]; counter = next((x for x in self.k.R.counters if x.lower() == name.lower()), None); buff = next((r["buff"].get("name", n) for n, r in self.k.R.skills.items() if r.get("buff") and r["buff"].get("name", n).lower() == name.lower()), None)
        if counter and not (buff and how == "no") and not (buff == counter): v = self.n.get(counter, 0); return v < 1 if how == "no" else v >= self.k.counters[counter]["max"] - 1e-6 if how == "full" and counter in self.k.counters else v >= int(how or 1) if how != "full" else False
        if buff: on = self.t < self.buffs.get(buff, 0) - 1e-6; return not on if how == "no" else on
        M.die(f"unknown condition '{c}' in a loop. There are: {', '.join(CONDITIONS)}, a counter ('Power Charge', '5 Combo', 'full Rage', 'no Corpse'), or a buff ('Rend', 'no Rend')")

    # ---- time
    def advance(self, dt):
        """Time passes: regeneration, Rage loss, flask, buffs running out, and everything that keeps dealing damage."""
        while dt > 1e-9 and not self.dead:
            d = min(dt, 0.1); dt -= d; before = self.t; self.t += d; k = self.k
            for b in [b for b in self.mods if self.t >= self.buffs[b] - 1e-6]: del self.mods[b]; self.loss.pop(b, None); self.event("end", b)
            for x in [x for x in self.later if x[0] <= self.t]: self.later.remove(x); self.gain(*x[1:])
            for x in [x for x in self.hits if x[0] <= self.t]: self.hits.remove(x); self.land(*x[1:])
            while self.happens and self.happens[0]["at"] <= self.t + 1e-9: self.happen(self.happens.pop(0))
            p = k.pool(self); self.mana += p["ManaRegenRecovery"] * d + (self.flask["amount"] / self.flask["seconds"] * d if self.t < self.drink_until else 0); self.mana = self.top if "mana" in self.free else min(self.mana, self.top)
            self.life = min(self.toplife, self.life + self.regen(p) * d - sum(self.loss.values()) / 100 * self.toplife * d); self.hurt()
            for c, x in k.counters.items():
                if c in self.free: self.n[c] = float(x["max"]); continue
                if x["regen"][self.ws]: self.n[c] = min(x["max"], self.n[c] + x["regen"][self.ws] * d)
                if self.n[c] and x.get("loss") and self.t - self.gained[c] > x.get("pause", 0): self.n[c] = max(0.0, self.n[c] - x["loss"] * d)
                if self.n[c] and self.t > self.end[c]: self.n[c] = 0.0; self.say(f"{c} ran out of time")
                self.sums[c] += self.n[c] * d
                if c not in self.full_at and self.n[c] >= x["max"] - .01: self.full_at[c] = self.t
            self.things = [x for x in self.things if x["until"] > self.t]
            for x in [x for x in self.things if x["dps"]]: self.keep(x["skill"], x["p"], x["dps"] * d)
            self.suffer(before, d); self.minions.advance()
            if self.t >= len(self.curve) + 1: self.curve.append(self.damage)

    def regen(self, p):
        """Life per second. Berserk's drain stops while Rage drops, which PoB can't know."""
        for c in self.k.scaling:
            if "LifeRegenRecovery" in self.k.counters[c].get("held_only", ()) and self.t - self.gained[c] > self.k.counters[c].get("pause", 0): return self.k.pool(self, without=c)["LifeRegenRecovery"]
        return p["LifeRegenRecovery"]

    def keep(self, skill, p, x): self.damage += x   # a totem, minion or ground effect did x damage. Waves decide who gets it
    def suffer(self, before, d): self.damage += burning(self.dots, self.t) * d + ticks(self.debuffs, before, self.t)   # damage over time on the enemy
    def hurt(self):
        self.lowlife = min(self.lowlife, self.life)
        if self.life <= 0 and not self.dead: self.dead = True; self.say("YOU DIED")

    def happen(self, e):
        """Something the loop says happens at this moment."""
        n = e.get("count", 1); what = e["type"]
        if what == "minion_death": self.minions.kill(e["skill"], n, e.get("power", 1))
        elif what == "block": [self.energy.gain("block", 1) for _ in range(n)]
        elif what == "charm_use": self.energy.gain("charm_use", e["charges"])
        else:
            self.life -= e["life_damage"]; self.say("you were hit"); self.hurt()
            if e["life_damage"] and "Rage" in self.gained: self.gained["Rage"] = self.t   # being hit also stops the loss

    def dodge(self):
        """Dodge rolls take time, and some Meta gems get Energy for every metre."""
        m = int(self.loop.get("dodge_metres", 0)); [(self.advance(self.loop["dodge_seconds"] / max(1, m)), self.energy.gain("dodge", 1 if m else 0)) for _ in range(max(1, m)) if not self.dead]

    def afford(self, p, name):
        """Pays for a triggered spell, or says no."""
        self.drink(); mana, life, rage = p.get("ManaCost", 0), p.get("LifeCost", 0), p.get("RageCost", 0)
        if self.mana < mana - 1e-6 and self.short is None: self.short = self.t
        if self.mana < mana - 1e-6 or life and self.life <= life or rage and self.n.get("Rage", 0) < rage or p.get("ESCost"): self.say(f"{name}: can't pay for it"); return False
        self.mana -= mana; self.life -= life; self.hurt(); self.low = min(self.low, self.mana); self.spent[name] = self.spent.get(name, 0) + mana
        if rage: self.take("Rage", rage)
        return True

    def pay(self, cost, life, skill):
        """Drinks when low. Without enough Mana the filler closes the gap: a free attack, as in the game, or waiting."""
        self.drink(); fill = self.k.filler
        while self.mana < cost - 1e-6 and not self.dead:
            if self.short is None: self.short = self.t; self.say(f"not enough Mana for {skill}")
            t0 = self.t; self.use(fill) if fill and fill != skill else self.advance(.1); self.waited += self.t - t0; self.drink()
            if self.t > self.loop["seconds"]: return False
        if self.dead: return False
        self.life -= life; self.hurt(); self.mana -= cost; self.spent[skill] = self.spent.get(skill, 0) + cost; self.low = min(self.low, self.mana); return not self.dead

    def drink(self):
        f = self.flask
        if f and self.t >= self.drink_until and self.drinks < f["uses"] and self.mana < self.top * self.rule["flask_below"]: self.drinks += 1; self.drink_until = self.t + f["seconds"]; self.say("mana flask")

    # ---- counters and events
    def gain(self, c, n, skill=None):
        """n of a counter, each with the extra chances from supports and passives."""
        d = self.k.counters.get(c)
        if not d or d.get("blocked_by") and self.t < self.buffs.get(d["blocked_by"], 0) or d.get("every") and self.t - self.counted[c] < d["every"] - 1e-6: return
        n = int(n) + (self.rng.random() < n % 1); more = [x for name, s, ws, x in self.k.more if name in (None, c) and s in (None, skill) and ws in (0, self.ws) and (name or c.endswith("Charge"))]
        if (over := self.n[c] + n - d["max"]) > 0: self.event("excess", skill, {c: over})
        for _ in range(n): self.n[c] += 1 + sum(self.rng.random() < x for x in more)
        self.n[c] = min(self.n[c], d["max"])
        if n: self.end[c] = self.t + d["hold"][self.ws]; self.gained[c] = self.counted[c] = self.t

    def take(self, c, n):
        n = min(n, self.n.get(c, 0))
        if n and c not in self.free: self.n[c] -= n
        if n: self.event("spend", c)
        return n

    def suits(self, who, own, skill):
        g = self.k.skills.get(skill, {}); L = who if isinstance(who, list) else [who]
        return any(w == "any" or w == "own" and skill == own or w == "attacks" and g.get("attack") or w == "melee" and g.get("melee") or w == "spells" and g and not g["attack"] or w == "other melee" and g.get("melee") and skill != own or w == "other attacks" and g.get("attack") and skill != own or w == skill for w in L)

    def event(self, what, skill, spent=None):
        """Something happened: 'use', 'hit', 'crit', 'stun', 'kill' ... Gives the counters and fires the triggers that wait for it."""
        got = {}
        for g in self.k.gives.get(what, ()):
            who = g["from"] if g["skill"] or g["from"] != "own" else "any"
            if g["ws"] not in (0, self.ws) or not self.suits(who, g["skill"], skill) or g.get("if") and not self.is_(g["if"]) or g["chance"] < 1 and self.rng.random() >= g["chance"]: continue
            per = 1 if not g.get("per") else self.power if g["per"] == "power" else (spent or {}).get(g["per"], 0); n = g["amount"] * per
            if n and g.get("every"):
                if self.t - self.last.get(id(g), -99) < g["every"] - 1e-6: continue
                self.last[id(g)] = self.t
            if n and g["skill"] is None: got[g["counter"]] = got.get(g["counter"], 0) + n   # lines of the same kind add up to one gain
            elif n and g.get("after"): self.later.append((self.t + g["after"], g["counter"], n, g["skill"]))
            elif n: self.gain(g["counter"], n, g["skill"] if g["from"] == "own" else skill)
        for c, n in got.items(): self.gain(c, n, skill)
        for n in (*self.k.auto, *(x for x in self.k.names if self.k.rules.get(x, {}).get("trigger"))) if self.depth < 2 else ():
            T = self.k.rules[n]["trigger"]
            if n == skill or T.get("when") != what or not self.suits(T.get("from", "any"), n, skill): continue
            if T.get("full") and self.n[T["full"]] < self.k.counters[T["full"]]["max"] - 1e-6 or self.t - self.fired.get(n, -99) < RU.value(T.get("every", 0), self.k.scope(n)) - 1e-6 or self.rng.random() >= RU.value(T.get("chance", 1), self.k.scope(n)): continue
            self.fired[n] = self.t; self.depth += 1; self.take(T["full"], self.n[T["full"]]) if T.get("full") else None; self.use(n, free=True); self.depth -= 1

    def mod(self, skill, b, spent=0, seconds=math.inf, times=1):
        """A buff starts. The character's own numbers under [buffs] go before the rule."""
        name = b.get("name", skill); sc = {**self.k.scope(skill), "spent": spent}; own = (self.k.s.c.get("buffs", {}) if self.k.s else {}).get(name); lines = tuple(re.sub(r"\d+(\.\d+)?", lambda m: f"{float(m[0]) * times:g}", l) for l in own.split("\n")) if own else tuple(RU.fill(l, sc, times) for l in b.get("lines", []))
        self.buffs[name] = self.t + seconds; self.mods[name] = (name, lines, tuple(sorted(b.get("pob", {}).items())))
        if b.get("uses"): self.left[name] = [RU.value(b["uses"], sc), b.get("from", "attacks"), skill]
        if b.get("life_loss"): self.loss[name] = RU.value(b["life_loss"], sc)

    # ---- skills
    def hit(self, skill, p, hits=1, area=1, extra=None):
        """extra: another part of a use that already counted as a hit for everything that waits for one."""
        if not hits: return
        if self.deal(skill, p, hits, area, (extra or {}).get("area")) == 0: return   # nobody was hit
        self.build(skill, p, hits)
        if not p["hit"]: return
        if extra is None: self.answers(skill)
        if "crit" in self.k.gives or self.k.auto: self.event("crit", skill) if self.rng.random() < p.get("CritChance", 0) / 100 else None
        if self.boss and self.t >= self.stunned and self.bars["stun"] >= 100 and not self.gentle(skill, p): self.stun(skill)

    def gentle(self, skill, p): return skill in self.k.gentle and p.get("melee", True)   # Brink: fills the bar of an enemy but can't stun. It only supports melee, so not the Ice Fragments of Shred
    def answers(self, skill):
        self.event("hit", skill)
        for x in [x for x in self.things if x.get("on") == "hit" and x["skill"] != skill and x["left"] > 0 and self.t - x["last"] >= x["every"] - 1e-6 and self.suits(x["from"], x["skill"], skill)]: x["last"] = self.t; x["left"] -= 1; self.deal(x["skill"], x["p"], 1, 1)

    def build(self, skill, p, hits=1, mine=True):
        """Stun, Freeze and Electrocute fill up. No stun buildup while it is down, and a higher threshold for a while after."""
        if not self.boss or not p["hit"]: return
        if self.t >= self.stunned: hard = 1 + self.rule["stun_harder"] * max(0, 1 - (self.t - self.last_stun) / self.rule["stun_recovery"]); self.bars["stun"] = min(100, self.bars["stun"] + p["stun"] * hits / hard)
        for x in HELD:
            if self.t < self.ill.get(x, 0) or self.t < self.stunned and not self.k.holds: continue
            self.bars[x] += p[x] * hits
            if self.bars[x] >= 100:
                self.bars[x] = 0; self.ill[x] = self.t + self.rule[x]; self.say({"freeze": "FROZEN", "electrocute": "ELECTROCUTED"}[x])
                if x == "freeze" and mine: self.event("freeze", skill); self.energy.gain("freeze", self.power)

    def ally(self, skill, p):
        """A hit by a minion or a triggered spell. It isn't yours, so nothing that waits for your hits counts it."""
        self.damage += p["hit"]; self.sick(skill, p, 1, mine=False); self.build(skill, p, 1, mine=False)
        if self.boss and self.t >= self.stunned and self.bars["stun"] >= 100: self.stun(skill)

    def deal(self, skill, p, hits, area, shape=None):
        self.damage += p["hit"] * hits; self.sick(skill, p, hits); g = self.k.skills[skill]
        if p["hit"]: self.energy.hits(p, hits, melee=g["melee"] and g["attack"])

    def sick(self, skill, p, hits, mine=True):
        """Ailments on a single enemy."""
        lit = ail(self.dots, self.t, skill, p, hits, self.rng) if self.loop.get("ailments", True) else 0
        if not p["hit"] or hits < 1: return
        if lit and mine: self.lit(skill, p, lit, self.power)
        if self.k.shocks or self.k.rolls or "shock" in self.k.gives or self.energy.waits("shock"):
            if self.rng.random() < shocking(p, hits):
                self.ill["shock"] = self.t + self.rule["shock"]
                if mine: self.event("shock", skill); self.energy.gain("shock", self.power)

    def lit(self, skill, p, n, power, tough=1):
        self.event("ignite", skill); self.ill["ignite"] = max(self.ill.get("ignite", 0), self.t + p.get("IgniteDuration", 0))
        if limit := (p.get("EnemyAilmentThreshold") or 0) * tough: [self.energy.gain("ignite", power * p.get("IgniteUnmitigatedDamage", 0) / limit, power) for _ in range(n)]

    def land(self, skill, name, once, hits, ws, x):
        """A part of a use that arrives later."""
        self.hit(skill, self.k.part(self, skill, name, once, ws), hits, 1, x)

    def stun(self, skill):
        self.bars["stun"] = 0; self.last_stun = self.t; self.stunned = self.t + self.loop.get("stun_seconds", 2); self.event("stun", skill)
        for x in self.k.rules.get(skill, {}).get("extra", []):
            if x["when"] == "stun": self.deal(skill, self.k.part(self, skill, x["part"]), RU.value(x.get("hits", 1), self.k.scope(skill)), 1)
        self.say("STUNNED")

    def use(self, skill, i=0, free=False):
        """One use of a skill: pay, spend, swing, hit, and what comes after. free: triggered, without cost or time."""
        k, g, r = self.k, self.k.skills[skill], self.k.rules.get(skill, {}); ws = self.ws
        if not free: self.wield(skill)
        elif not g[f"set{ws}"]: self.ws = 3 - ws
        sc = k.scope(skill); plan, once, name, area, twice = {}, [], None, 1, 1
        for x in r.get("spends", []):
            c = x["counter"]; n = self.n.get(c, 0) if x.get("amount") == "all" else min(self.n.get(c, 0), RU.value(x.get("amount", 1), sc)); full = x.get("amount") == "all" or c == "Corpse" or n >= RU.value(x.get("amount", 1), sc)
            if n < 1 or not full or x.get("if") and not self.is_(x["if"]): continue
            plan[c] = n; name = x.get("part") or name; twice = 2 if skill in k.twice and self.rng.random() < k.twice[skill] else 1
            if x.get("lines") or x.get("pob"): once.append((f"{skill} with {c}", tuple(RU.fill(l, {**sc, "spent": n}, twice) for l in x.get("lines", [])), tuple(sorted((a, n if b == "spent" else b) for a, b in x.get("pob", {}).items()))))
        hits = RU.value(r.get("hits", 1), {**sc, "spent": sum(plan.values())})
        if not name and r.get("part"): x = next((x for x in r["part"] if not x.get("if") or self.is_(x["if"])), {}); name, area = x.get("name"), RU.value(x.get("area", 1), sc)
        if not name and k.combo.get(skill): name, h = k.combo[skill][i % len(k.combo[skill])]; hits *= h
        p = k.part(self, skill, name or k.lead.get(skill), once); base = k.part(self, skill, None, once) if p.get("follows") else p   # what comes along costs and takes what the use itself does
        go = not (r.get("buff") or {}).get("if") or self.is_(r["buff"]["if"])
        extra = [x for x in r.get("extra", []) if x["when"] == "use" and (not x.get("if") or x["if"] in NOW or self.is_(x["if"]))]
        if not free:
            if not self.affords(base): self.say(f"{skill}: not enough Life or Rage"); return self.advance(.1)
            if not self.pay(base.get("ManaCost") or (base.get("ManaPerSecondCost", 0) / base["Speed"] if base.get("Speed") else 0), base.get("LifeCost", 0), skill): return
            self.wield(skill)
            if base.get("RageCost"): self.take("Rage", base["RageCost"])
        spent = {c: self.take(c, n) for c, n in plan.items()}; b = r.get("buff"); start = b and not b.get("always") and go and (not b.get("if_spent") or spent.get(b["if_spent"]))
        if not free:
            const = base["const"].get("skill_minimum_use_time_ms"); self.advance(RU.value(r["time"], {**sc, **base, "spent": sum(spent.values())}) if "time" in r else base["TotemPlacementTime"] if base.get("TotemPlacementTime") else const / 1000 if const and base.get("Cooldown") else 1 / base["CastRate"] if base.get("Cooldown") and base.get("CastRate") else min(1 / base["Speed"] if base.get("Speed") else 9, g.get("castTime") or .5) if base.get("Cooldown") else 1 / base["Speed"] if base.get("Speed") else 0.1)
            if self.dead: return
        last = r.get("lasts"); primed = self.primed(); extra = [x for x in extra if x.get("if") not in NOW or self.is_(x["if"])]   # what the enemy is like when the hit lands
        if not last or last.get("hit_too"): self.hit(skill, p, hits, area)
        for x in extra:
            if "after" in x: e = k.part(self, skill, x["part"], once); self.hits.append((self.t + RU.value(x["after"], {**sc, **e, **e["const"]}), skill, x["part"], tuple(once), RU.value(x.get("hits", 1), {**sc, **e["const"]}), self.ws, x)); continue
            if RU.value(x.get("chance", 1), sc) >= 1 or self.rng.random() < RU.value(x["chance"], sc): e = k.part(self, skill, x["part"], once); self.hit(skill, e, RU.value(x.get("hits", 1), {**sc, **e, **e["const"], **g["parts"][0]["const"], "spent": sum(spent.values())}), 1, x)
        for b_, L in list(self.left.items()):   # a buff for the next few attacks
            if b_ in self.mods and self.suits(L[1], L[2], skill) and skill != L[2]:
                L[0] -= 1
                if L[0] <= 0: self.buffs[b_] = self.t; self.mods.pop(b_); self.left.pop(b_); self.event("end", b_)
        if last:
            q = k.part(self, skill, last["part"], once) if last.get("part") else p; v = {**sc, **q, **g["parts"][0]["const"], "spent": sum(spent.values())}; what = last.get("damage", "TotalDPS"); on = {} if not last.get("on") else dict(on=last["on"], every=RU.value(last.get("every", 0), v), left=RU.value(last.get("times", math.inf), v), last=-99, **{"from": last.get("from", "attacks")}); rate = q["hit"] * hits * RU.value(last["rate"], v) if "rate" in last else q.get(what) or 0
            if last.get("debuff"): self.debuff(skill, q, self.t + RU.value(last["seconds"], v), rate, v)
            else: self.things = [x for x in self.things if x["skill"] != skill] + ([x for x in self.things if x["skill"] == skill] + [dict(skill=skill, p=q, until=self.t + RU.value(last["seconds"], v), dps=0 if on else rate, **on)])[-max(1, int(RU.value(last.get("limit", 1), v))):]
        if start:
            n = spent.get(b.get("per"), 1) if b.get("per") else 1; self.mod(skill, b, n, RU.value(b.get("seconds", "Duration"), {**sc, **p, "spent": sum(spent.values())}) * n * (longer(g) if b.get("longer") else 1), twice)
        if "heals" in r: self.life = min(self.toplife, self.life + RU.value(r["heals"], {**sc, "spent": sum(spent.values())}))
        if m := r.get("summons"):
            q, n = k.actor(self, skill), int(RU.value(m["count"], {**sc, "spent": sum(spent.values())}))
            if n: self.minions.add(skill, n, self.t + RU.value(m.get("seconds", "Duration"), {**sc, **p}), q.get("limit"))
        if base.get("Cooldown") and not free: self.cool[skill] = [x for x in self.cool.get(skill, []) if x > self.t] ; self.cool[skill].append(max([self.t, *self.cool[skill]]) + base["Cooldown"])
        self.event("use", skill, spent)
        if r.get("stuns_primed") and primed and self.t >= self.stunned: self.stun(skill)
        if free: self.ws = ws

    def affords(self, p): return (not p.get("LifeCost") or self.life > p["LifeCost"]) and (not p.get("RageCost") or self.n.get("Rage", 0) >= p["RageCost"])
    def debuff(self, skill, p, until, rate, v): self.debuffs.setdefault(skill, []).append((until, rate))   # on the enemy: uses don't add up, the strongest counts

    def channel(self, skill, stop=0, go=lambda: True):
        """A channel that burns a counter: one per so many seconds, Mana all the time. It starts slowly without damage, and some supports let it grow."""
        ch = self.k.rules[skill]["channel"]; c, name = ch["spends"], ch.get("part"); self.wield(skill)
        if self.n[c] <= stop: return self.say(f"{skill}: no {c}, skipped")
        t0, self.tapped = self.t, 0.0; get = lambda x: (lambda p: RU.value(x, {**self.k.scope(skill), **p, **p["const"]}))(self.k.part(self, skill, name)); grow, most = self.k.ramp.get(skill, (0, 0)); first = True
        def spell(left, hits):
            nonlocal first
            while left > 1e-9 and go() and not self.dead and self.t < self.loop["seconds"]:
                p = self.k.part(self, skill, name); d = min(0.1, left); cost = p.get("ManaPerSecondCost", 0) * max(1, p.get("speedMod", 1)) * d; self.drink()
                if self.mana < cost - 1e-6:
                    if self.short is None: self.short = self.t
                    self.say(f"{skill} stops, no Mana"); return False
                more = 1 + min(most, grow * (self.t + d / 2 - t0)); self.mana -= cost; self.spent[skill] = self.spent.get(skill, 0) + cost; self.low = min(self.low, self.mana); self.advance(d); left -= d
                if hits and not self.dead: self.tick(skill, p, d, more)
                if hits and first and p["hit"] and not self.dead: first = False; self.event("hit", skill)   # the whole channel is one hit for what waits for hits
            return True
        if spell(get(ch.get("start", 0)), False): t1 = self.t
        else: return
        while self.n[c] > stop and self.t < self.loop["seconds"] and go() and not self.dead:
            self.take(c, 1)
            if not spell(get(ch["every"]), True): break
        self.channeled += self.t - t1

    def tap(self, p, d):
        """Whole hits of a channel so far."""
        self.tapped += p.get("Speed", 0) * d; n = int(self.tapped + 1e-9); self.tapped -= n; return n

    def tick(self, skill, p, d, more=1):
        self.damage += p["hit"] * p.get("Speed", 0) * d * more; n = self.tap(p, d)
        if n: self.sick(skill, p, n); self.build(skill, p, n); self.energy.hits(p, n)
        if self.boss and self.t >= self.stunned and self.bars["stun"] >= 100 and not self.gentle(skill, p): self.stun(skill)

    def can(self, skill, cond):
        """The conditions of the step, and what the skill itself needs. Remembers which counter was missing."""
        self.now = skill; no = [c for c in cond if not self.is_(c)]
        if skill not in ("wait", "dodge"):
            if not self.affords(self.k.part(self, skill)): self.say(f"{skill}: not enough Life or Rage"); return False
            no += [f"{RU.value(n, self.k.scope(skill)):.0f} {c}" for c, n in self.k.rules.get(skill, {}).get("needs", {}).items() if self.n.get(c, 0) < RU.value(n, self.k.scope(skill)) and not any(c.lower() in x.lower() for x in no)]
            if not self.ready(skill) and "ready" not in no: no.append("ready")
        for x in no if len(no) == 1 else []:
            c = next((c for c in self.n if re.fullmatch(rf"(\d+ |full )?{re.escape(c.lower())}", x.lower())), None)
            if c and c != "Corpse": self.missed.setdefault((skill, c), set()).add(len(self.rounds)); self.say(f"{skill}: no {c}, skipped")
        return not no

    def always(self):
        for n in self.loop.get("always", []): p = self.k.part(self, n); self.things.append(dict(skill=n, p=p, until=math.inf, dps=p.get("minion") or p.get("TotalDPS", 0)))

    def run(self):
        steps = [step(x) for x in self.loop["steps"]]; end = self.loop["seconds"] - 1e-6; self.always()
        while self.t < end and not self.dead:
            t0, l0 = self.t, self.channeled
            if "Corpse" in self.n: self.n["Corpse"] = float(self.loop.get("corpses", 0))
            if not self.boss: self.bars["stun"] = 0
            for skill, how, n, cond in steps:
                if self.t >= end or self.dead: break
                if not self.can(skill, cond): continue
                if skill == "wait": self.advance(n); self.idle += n; continue
                if skill == "dodge": self.dodge(); continue
                spends = self.k.rules.get(skill, {}).get("channel", {}).get("spends")
                if spends: self.channel(skill, n if how == "left" else 0)
                else:
                    i, s0 = 0, self.t; goes = {"once": lambda: i < 1, "times": lambda: i < n, "seconds": lambda: self.t - s0 < n, "primed": lambda: not self.primed() and self.t - s0 < 60, "until": lambda: not self.is_(n) and self.t - s0 < 60, "empty": lambda: self.can(skill, []), "left": lambda: any(self.n[x["counter"]] > n for x in self.k.rules.get(skill, {}).get("spends", []))}[how]
                    while self.t < end and not self.dead and goes():
                        self.use(skill, i); i += 1
                        if not self.ready(skill) or how in ("empty", "left") and i > 200: break
                self.say(skill)
            if self.t <= t0: self.advance(.1); self.idle += .1   # nothing could be used
            else: self.rounds.append((t0, self.t - t0, self.channeled - l0))
        self.curve += [self.damage] * (int(self.loop["seconds"]) - len(self.curve))   # after a death
        return self


def shocking(p, hits=1):
    """The chance that some hits shock."""
    hit = p.get("HitChance", 100) / 100; crit = min(hit, p.get("CritChance", 0) / 100); one = (((hit - crit) * p["ShockChanceOnHit"] + crit * p.get("ShockChanceOnCrit", 0)) if p.get("ShockChanceOnHit") is not None else p.get("ShockChance", 0)) / 100
    return 1 - (1 - min(1, one)) ** hits


def longer(g):
    """The duration mods of the skill, and its duration support."""
    x = g["supports"]; return g["parts"][0].get("DurationMod", 1) * (1 + (x.get("support_more_duration_skill_effect_duration_+%_final", 0) if isinstance(x, dict) else 0) / 100)


# ---------------------------------------------------------------- output
def play(k, loop, **kw): return [Fight(k, loop, seed, **kw).run() for seed in range(RUNS)]


mid = lambda L: statistics.median(L)


def dps(F):
    """Damage per second, averaged over every fight length from half to all of the time. Otherwise it depends on whether the last big hit just made it."""
    n = min(len(f.curve) for f in F); return statistics.mean(f.curve[i] / (i + 1) for f in F for i in range(n // 2, n))


def report(name, k, loop, flask):
    dry = play(k, loop); F = play(k, loop, flask=flask) if flask and any(f.short is not None for f in dry) else dry; b = dps(dry); full = lambda what: dps(play(k, loop, free=(what,))) / b if b else 1
    print(f"\n{name}: {loop['seconds']} seconds" + (f", {loop['about']}" if loop.get("about") else "")); print("  " + " > ".join(loop["steps"]))
    out = [f for f in dry if f.short is not None]; use = {s: mid([f.spent.get(s, 0) / f.t for f in dry]) for s in {s for f in dry for s in f.spent}}; top = sorted(((v, s) for s, v in use.items() if v >= 1), reverse=True)
    row = lambda n, verdict, x: print(f"  {n:<16} {verdict:<9} {x}"); regen = sorted({round(k.pools[w]["ManaRegenRecovery"]) for w in (1, 2)})
    say = f"uses {sum(v for v, _ in top):.0f} per second ({', '.join(f'{s} {v:.0f}' for v, s in top)}), you regenerate {' to '.join(map(str, regen))}"
    if len(out) > RUNS / 2:
        row("Mana", "RUNS OUT", f"after {mid([f.short for f in out]):.0f} s without a flask. {say}")
        if flask: o2 = [f for f in F if f.short is not None]; row("", "", f"with your mana flask: {'still runs out after %.0f s' % mid([f.short for f in o2]) if len(o2) > RUNS / 2 else 'lasts'}, {mid([f.drinks for f in F]):.0f} of {flask['uses']} uses")
        x = full("mana"); row("", "", f"never running out would be {x:.2f}x damage" if x > 1 else f"the gaps cost no damage, because {k.filler} fills them and hits harder")
    else: row("Mana", "holds", f"lowest {mid([f.low for f in dry]):.0f} of {dry[0].top:.0f}. {say}")
    for c, d in k.counters.items():
        if c == "Corpse" and any(c in k.rules.get(n, {}).get("needs", {}) for n in k.names) and not loop.get("corpses"): row(c, "NONE", "a boss leaves none. Write corpses = 3 in the loop for how many new ones there are per round")
        if c == "Corpse" or not d["max"]: continue
        spends = any(c in (x.get("counter"), x.get("spends")) for n in k.names for r in [k.rules.get(n, {})] for x in [*r.get("spends", []), r.get("channel", {})]) or any(c in k.rules.get(n, {}).get("needs", {}) for n in k.names); gone = {s: statistics.mean(len(f.missed.get((s, c), ())) / max(1, len(f.rounds)) for f in dry) for s in {s for f in dry for s, x in f.missed if x == c}}; gone = {s: v for s, v in gone.items() if v >= .1}
        avg = mid([f.sums[c] / f.t for f in dry]); at = [f.full_at[c] for f in dry if c in f.full_at]; chan = [n for n in k.names if k.rules.get(n, {}).get("channel", {}).get("spends") == c]; always = f". Always full would be {full(c):.2f}x damage"
        if chan:
            n = min(len(f.rounds) for f in dry); L = [statistics.mean(f.rounds[i][2] for f in dry) for i in range(max(1, n - 1))]; want = d["max"] * RU.value(k.rules[chan[0]]["channel"]["every"], k.scope(chan[0]) | next((p["const"] for p in k.skills[chan[0]]["parts"] if p["part"] == k.rules[chan[0]]["channel"].get("part")), {}))
            row(c, "RUNS OUT" if not min(L) else "SHORT" if min(L) < .8 * want or gone else "holds", f"{chan[0]} per round: {', '.join(f'{x:.1f} s' for x in L[:6])}, {want:.1f} s is the most" + always)
        elif d.get("loss"): row(c, "holds" if avg >= .8 * d["max"] else "LOW", f"average {avg:.0f} of {d['max']:.0f}, " + (f"full after {mid(at):.0f} s" if len(at) > RUNS / 2 else "never full") + always)
        elif spends: row(c, "SHORT" if gone else "holds", f"average {avg:.1f} of {d['max']:.0f}" + always)
        for s, v in gone.items(): row("", "", f"{s} had no {c} to use in {v:.0%} of the rounds")
    for n in sorted({b for f in dry for b in f.buffs if f.buffs[b] < math.inf}): row(n, "", f"started in {statistics.mean(n in f.buffs for f in dry):.0%} of the fights")
    low = mid([f.lowlife for f in dry]); row("Life", "holds" if low > .7 * dry[0].toplife else "LOW", f"lowest {low:,.0f} of {dry[0].toplife:,.0f} from your own costs, before enemies hit you")
    print(f"  {'Damage':<16} {'':<9} {b:,.0f} per second" + ("" if loop.get("boss", True) else " to each enemy") + f", rounds of {mid([r[1] for f in dry for r in f.rounds[:-1]] or [dry[0].t]):.0f} s"); return b


def basis(K):
    """What the result rests on, over all variants: the least certain rule, and the skills without rules."""
    k = K[0]; every = lambda f: list(dict.fromkeys(x for y in K for x in f(y))); R = [(k.R.skills[n], n) for n in every(lambda y: y.source)]; order = RU.CONFIDENCE; own = every(lambda y: y.minions + y.metas); bare = every(lambda y: [n for n in y.only if n not in y.rules and n not in own])
    if R: w = max(R, key=lambda x: order.index(x[0]["confidence"]))[0]["confidence"]; print(f"  rules: {', '.join(n + ' (' + r['confidence'] + ')' for r, n in R)}. The weakest is '{w}'")
    for r, n in R:
        if r.get("note"): print(f"    {n}: {r['note']}")
    if own: print(f"  minions and triggers that act by themselves, with PoB's numbers: {', '.join(own)}")
    if bare: print(f"  no rules, so only PoB's numbers count: {', '.join(bare)}. ./minmax rules \"{bare[0]}\" shows what PoB knows about it")
    for o in every(lambda y: y.odd): print(f"  not simulated: {o}")


def cmd_sim(a, t, pr):
    R = RU.Rules().sound(); loops = pr.p.get("loops") or M.die("profile.toml has no [loops.*]. AGENTS.md explains how to write one: the skills in the order the player uses them")
    names = a.loop or [n for n, l in loops.items() if not l.get("extra")]
    for n in names:
        if n not in loops: M.die(f"no loop '{n}', only {', '.join(loops)}")
        if not isinstance(loops[n].get("steps"), list) or not loops[n]["steps"]: M.die(f"[loops.{n}] needs steps, a list of skills in the order they are used")
        if loops[n].get("seconds", 60) < 5: M.die(f"[loops.{n}]: seconds has to be 5 or more")
    s0 = C.State(t, pr); pick = {i["name"].lower(): i for i in s0.c.get("idea", [])}; changes = a.change or []; S = [s0] + [s0.copy().put(pick[x.lower()]["try"] if pick.get(x.lower(), {}).get("try") else x) for x in changes]
    flask = s0.c.get("flasks", {}).get("mana"); print(f"Character: PoB export of {pr.exported}, level {s0.level}" + (", plus: " + ", ".join(pr.since) if pr.since else ""))
    every, tags = S, ["now"] + changes
    if bad := RU.fit(R, t, {n for s in S for n in s.skills if n in R.skills}): M.die("something is wrong in the rules:\n  " + "\n  ".join(bad))
    for n in names:
        loop = loops[n]; new = {step(x)[0] for x in [*loop.get("steps", []), *loop.get("after", [])]} - set(s0.skills); new = {x for x in new if any(x in s.skills for s in every)}   # skills that only a change adds
        S, T = zip(*[(s, x) for s, x in zip(every, tags) if new <= set(s.skills)] or M.die(f"the loop {n} needs {', '.join(sorted(new))} together, in one --with, with ; between them"))
        if new: print(f"\n{n} uses {', '.join(sorted(new))}, which the build doesn't have, so there is no 'now' to compare with")
        if loop.get("waves"): import waves; waves.report(n, list(S), list(T), {**R.fight["waves"], **loop}, R, pr.fight["enemyLevel"]); continue
        loop.setdefault("seconds", 60); K = [Kit(s, loop, R) for s in S]; got = [report(n if x == "now" else f"{n}, with {x}", k, loop, flask) for x, k in zip(T, K)]
        for x, d in zip(T[1:], got[1:]): print(f"\n  {x}: " + (f"{d / got[0]:.2f}x damage over the whole fight" if got[0] else "nothing to compare, because the loop deals no damage"))
        basis(K)
        if a.timeline: log = []; Fight(K[0], loop, 0, log=log).run(); print("\n  one fight, step by step:"); print("\n".join(log[:a.timeline]))
