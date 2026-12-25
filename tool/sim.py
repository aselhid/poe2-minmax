"""Plays the loops from profile.toml second by second, to see whether Mana, Rage, Power Charges and Life hold up. `./minmax sim`.
Costs, speeds and damage come from Path of Building. The game rules it leaves out (Rage loss, stun recovery ...) are under [sim] in profile.toml."""
import random, re, statistics
import minmax as M, character as C

RUNS = 100


# ---------------------------------------------------------------- steps
def step(x):
    """'Shred until primed', 'Rolling Magma 3 times', 'wait 2 s', 'Rend if charge and no buff' as (skill, how, amount, conditions)."""
    x, _, cond = x.partition(" if "); how, n = "once", 1
    if m := re.fullmatch(r"(.+) until (primed|empty)", x): x, how = m[1], m[2]
    elif m := re.fullmatch(r"(.+) until (\d+) left", x): x, how, n = m[1], "left", int(m[2])
    elif m := re.fullmatch(r"(.+) (\d+) times?", x): x, how, n = m[1], "times", int(m[2])
    elif m := re.fullmatch(r"(.+) ([\d.]+) s", x): x, how, n = m[1], "seconds", float(m[2])
    cond = [c.strip() for c in cond.split(" and ")] if cond else []
    for c in cond:
        if c not in CONDITIONS: M.die(f"unknown condition '{c}' in a loop. There are: {', '.join(CONDITIONS)}")
    return x.strip(), how, n, cond


CONDITIONS = {
    "charge": lambda f: f.charges > 0,
    "full charges": lambda f: f.charges >= f.k["charges"],
    "no buff": lambda f: f.t >= f.rend,
    "ready": lambda f: f.t >= f.cool.get(f.now, 0),
    "corpse": lambda f: f.corpses > 0,
    "full": lambda f: f.fury >= f.rule["fury_max"],
    "stunned": lambda f: f.t < f.stunned,
    "not stunned": lambda f: f.t >= f.stunned,
}


# ---------------------------------------------------------------- the numbers from Path of Building
def numbers(states, loop, rule):
    """Every skill with 0 and full Rage, with and without the Rend buff, Savage Fury and the stun."""
    pr, t = states[0].pr, states[0].t; buffs = states[0].c.get("buffs", {}); jobs, keys = [], []
    for si, s in enumerate(states):
        for full in (0, 1):
            for rend in (0, 1):
                for fury in (0, 1):
                    for stun in (0, 1) if loop.get("boss", True) else (0,):
                        cfg = {**pr.fight, **s.config, **loop.get("fight", {}), "multiplierRage": 99 * full}
                        if stun: cfg.update(conditionEnemyImmobilised=True, conditionEnemyHeavyStunned=True)
                        cm = [s.config.get("customMods")] + [buffs.get(n) for n, on in (("Rend", rend), ("Savage Fury", fury)) if on]
                        if any(cm): cfg["customMods"] = "\n".join(filter(None, cm))
                        T = s.tree and (s.tree["new"] or s.tree.get("cut")) and dict({k: s.tree[k] for k in ("set1", "set2", "attrs")}, nodes=s.tree["nodes"] + s.tree["set1"] + s.tree["set2"])
                        jobs.append((M.Context(pr.xml, cfg, s.changes, s.items), "resources", dict(tree=T) if T else {})); keys.append((si, full, rend, fury, stun))
    out = [{} for _ in states]
    for (si, *k), r in zip(keys, t.ask_many(jobs)): out[si][tuple(k)] = r
    return [kit(s, r, rule) for s, r in zip(states, out)]


def kit(s, R, rule):
    """What the character can do: resource pools, and each skill as a list of hits."""
    base = R[(1, 0, 0, 0)]; empty = R[(0, 0, 0, 0)]; sk = base["skills"]; one = lambda r, ws: next(g["parts"][0] for g in r["skills"].values() if g[f"set{ws}"] and g["attack"])
    a = one(base, 1); k = dict(R=R, mana=a["Mana"], life=a["Life"], rage=a["MaximumRage"], charges=int(a["PowerChargesMax"]), skills=sk, regen={}, liferegen={}, hold={}, more={}, onhit={}, odd=[])
    for ws in (1, 2):
        p, q = one(base, ws), one(empty, ws); k["regen"][ws], k["hold"][ws], k["liferegen"][ws] = p["ManaRegenRecovery"], p["PowerChargesDuration"], (q["LifeRegenRecovery"], p["LifeRegenRecovery"])
        k["onhit"][ws] = k["more"][ws] = 0
        for l in base["lines"]:
            if l["set"] not in (0, ws): continue
            x = l["text"]
            if m := re.fullmatch(r"Gain (\d+) Rage on Melee Hit", x): k["onhit"][ws] += int(m[1])
            elif m := re.fullmatch(r"(\d+)% chance when you gain a Power Charge to gain an additional Power Charge", x): k["more"][ws] += int(m[1]) / 100
            elif re.search(r"\b(Rage|Power Charge)s?\b", x) and re.match(r"(Gain|Lose|Regenerate|\d+% (Surpassing )?chance|Recover|Skills Cost|No Inherent)", x): k["odd"].append(f"{x} ({l['from']})")
    k["combo"] = {}
    for g in s.pr.goals.values():   # the order of a combo, such as Shred's, is written down in the goals
        n, P = g["skill"]["gem"], g["skill"]["parts"]
        if len(P) > 1 and n in sk:
            k["combo"][n] = [(p["part"], p.get("hits", 1)) for p in P for _ in range(p.get("uses", 1) * (2 if p.get("repeat_with") and any(p["repeat_with"] in x for x in s.skills.get(n, [])) else 1))]
    return k


# ---------------------------------------------------------------- one fight
class Fight:
    def __init__(self, k, loop, rule, seed, free=(), flask=None, log=None):
        self.k, self.loop, self.rule, self.rng, self.free, self.log = k, loop, rule, random.Random(seed), free, log
        st = loop.get("start", {}); self.t, self.ws = 0.0, 1
        self.mana, self.life, self.rage, self.charges = k["mana"], k["life"], float(k["rage"] if "rage" in free else st.get("rage", 0)), min(st.get("charges", 0), k["charges"])
        self.fury, self.fury_until, self.rend, self.gained, self.counted, self.until = st.get("fury", 0), 0.0, 0.0, -99.0, -99.0, k["hold"][1]
        self.stunned, self.bar, self.last_stun, self.cool, self.corpses, self.now = 0.0, 0.0, -99.0, {}, 0, ""
        self.flask, self.drinks, self.drink_until = flask, 0, 0.0
        self.low, self.lowlife, self.ragesum, self.full_at, self.short, self.waited = self.mana, self.life, 0.0, None, None, 0.0
        self.damage, self.laser, self.rounds, self.spent, self.curve, self.missed = 0.0, 0.0, [], {}, [], {}

    def say(self, x):
        if self.log is not None: self.log.append(f"  {self.t:6.1f}s  {x:<44} mana {self.mana:4.0f}  rage {self.rage:3.0f}  charges {self.charges}  stun bar {min(self.bar, 100):3.0f}%")

    def part(self, skill, name=None):
        """One part of a skill as it is right now. Damage grows in a straight line with Rage between the two measured points."""
        w = (int(self.t < self.rend), int(self.t < self.fury_until), int(self.t < self.stunned)); R = self.k["R"]; w = w if (1, *w) in R else (*w[:2], 0)
        def get(full):
            P = R[(full, *w)]["skills"][skill]["parts"]; return next((p for p in P if p["part"] == name), P[0])
        a, b = get(0), get(1); r = self.rage / self.k["rage"] if self.k["rage"] else 0; mix = lambda f: a.get(f, 0) + (b.get(f, 0) - a.get(f, 0)) * r
        return dict(b, hit=mix("TotalDPS") / b["Speed"] if b.get("Speed") else 0, stun=mix("HeavyStunBuildupAvg") * b.get("HitChance", 100) / 100)

    def advance(self, dt):
        """Time passes: regeneration, Rage loss, flask, buffs running out."""
        while dt > 1e-9:
            d = min(dt, 0.1); dt -= d; self.t += d; r = self.rule; full = self.rage / self.k["rage"] if self.k["rage"] else 0
            self.mana += self.k["regen"][self.ws] * d + (self.flask["amount"] / self.flask["seconds"] * d if self.t < self.drink_until else 0)
            self.mana = self.k["mana"] if "mana" in self.free else min(self.mana, self.k["mana"])
            losing = self.t - self.gained > r["rage_pause"]; lo, hi = self.k["liferegen"][self.ws]
            self.life += (lo if losing else lo + (hi - lo) * full) * d - (r["fury_life"] / 100 * self.k["life"] * d if self.t < self.fury_until else 0); self.life = min(self.life, self.k["life"])
            if losing and "rage" not in self.free: self.rage = max(0, self.rage - r["rage_loss"] * d)
            if self.charges and self.t > self.until: self.charges = 0; self.say("Power Charges ran out of time")
            if self.t >= len(self.curve) + 1: self.curve.append(self.damage)
            self.ragesum += self.rage * d; self.lowlife = min(self.lowlife, self.life)
            if self.full_at is None and self.rage >= self.k["rage"] - .01: self.full_at = self.t

    def pay(self, cost, skill):
        """Drinks when low. Without enough Mana the free attack fills the gap, as in the game."""
        self.drink()
        while self.mana < cost - 1e-6:
            if self.short is None: self.short = self.t; self.say(f"not enough Mana for {skill}")
            t0 = self.t; self.attack(self.loop.get("filler", "Shred")); self.waited += self.t - t0; self.drink()
            if self.t > self.loop["seconds"]: return False
        self.mana -= cost; self.spent[skill] = self.spent.get(skill, 0) + cost; self.low = min(self.low, self.mana); return True

    def drink(self):
        f = self.flask
        if f and self.t >= self.drink_until and self.drinks < f["uses"] and self.mana < self.k["mana"] * self.rule["flask_below"]: self.drinks += 1; self.drink_until = self.t + f["seconds"]; self.say("mana flask")

    def gain(self, n, skill):
        """n Power Charges from a skill, each with the extra chances from its support and from passives."""
        extra = self.k["skills"][skill]["supports"]; extra = extra.get("chance_to_gain_1_more_charge_%", 0) / 100 if isinstance(extra, dict) else 0; n = int(n) + (self.rng.random() < n % 1)
        for _ in range(n): self.charges += 1 + (self.rng.random() < extra) + (self.rng.random() < self.k["more"][self.ws])
        self.charges = min(self.charges, self.k["charges"])
        if n: self.until = self.t + self.k["hold"][self.ws]

    def hit(self, skill, p, hits=1):
        g = self.k["skills"][skill]; self.damage += p["hit"] * hits
        if self.t >= self.stunned and self.loop.get("boss", True):   # no buildup while it is down, and a higher threshold for a while after
            self.bar += p["stun"] * hits / (1 + self.rule["stun_harder"] * max(0, 1 - (self.t - self.last_stun) / self.rule["stun_recovery"]))
        sup = g["supports"]; more = sup.get("gain_x_rage_on_melee_hit", 0) if isinstance(sup, dict) else 0; n = self.k["onhit"][self.ws] + more
        if g["melee"] and n and self.t - self.counted >= self.rule["rage_every"] - 1e-6: self.rage = min(self.k["rage"], self.rage + n); self.gained = self.counted = self.t
        if g["attack"] and self.t >= self.fury_until: self.fury = min(self.rule["fury_max"], self.fury + 1)

    def attack(self, skill, i=0):
        """One use of a skill: pay, swing, hit."""
        g = self.k["skills"].get(skill) or M.die(f"the loop uses {skill}, which the character doesn't have"); self.ws = 1 if g["set1"] else 2
        combo = self.k["combo"].get(skill); name, hits = combo[i % len(combo)] if combo else (None, 1)
        if skill == "Rend" and self.t < self.rend: name = "Lightning-Charged"
        p = self.part(skill, name)
        if not self.pay(p.get("ManaCost", 0), skill): return
        self.ws = 1 if g["set1"] else 2; buffs = skill == "Rend" and self.charges and self.t >= self.rend
        if buffs: self.charges -= 1
        self.advance(p["const"].get("skill_minimum_use_time_ms", 500) / 1000 if p.get("Cooldown") else 1 / p["Speed"] if p.get("Speed") else 0.1); self.hit(skill, p, hits)
        if buffs: self.rend = self.t + p["Duration"]   # PoB has already added Prolonged Duration here
        if p.get("Cooldown"): self.cool[skill] = self.t + p["Cooldown"]
        c = p["const"]
        if "wyvern_devour_max_extra_corpses_to_consume" in c:
            n = min(self.corpses, 1 + c["wyvern_devour_max_extra_corpses_to_consume"]); self.corpses -= n; self.gain(n, skill)
        if "wing_blast_chance_to_gain_power_charge_on_stun_%" in c and self.primed():
            self.gain(c["wing_blast_chance_to_gain_power_charge_on_stun_%"] / 100 * self.loop.get("power", 1), skill); self.bar = 0; self.last_stun = self.t; self.stunned = self.t + self.loop.get("stun_seconds", 2)
            q = self.k["skills"][skill]["parts"]
            if len(q) > 1: self.damage += self.part(skill, q[1]["part"])["hit"]
            self.say("STUNNED")

    def primed(self): return self.loop.get("boss", True) and self.t >= self.stunned and self.bar >= self.rule["primed"]

    def channel(self, skill, stop):
        """Oil Barrage: a Power Charge per 1.5 seconds, Mana all the time, no charges gained meanwhile."""
        g = self.k["skills"][skill]; self.ws = 1 if g["set1"] else 2
        if self.charges <= stop: return self.say(f"{skill}: no Power Charge, skipped")
        t0 = self.t
        while self.charges > stop and self.t < self.loop["seconds"]:
            self.charges -= 1; p = self.part(skill, "Empowered"); left = p["const"]["electric_spit_empowered_channel_consume_power_charge_per_X_ms"] / 1000
            while left > 1e-9:
                p = self.part(skill, "Empowered"); d = min(0.1, left); cost = p["ManaPerSecondCost"] * max(1, p.get("speedMod", 1)) * d
                self.drink()
                if self.mana < cost - 1e-6:
                    if self.short is None: self.short = self.t
                    self.say(f"{skill} stops, no Mana"); self.laser += self.t - t0; return
                self.mana -= cost; self.spent[skill] = self.spent.get(skill, 0) + cost; self.low = min(self.low, self.mana); self.advance(d); self.damage += p["hit"] * p["Speed"] * d; left -= d
        self.laser += self.t - t0

    def run(self):
        steps = [step(x) for x in self.loop["steps"]]; end = self.loop["seconds"]
        while self.t < end:
            t0, l0 = self.t, self.laser; self.corpses = self.loop.get("corpses", 0)
            if self.loop.get("boss", True) is False: self.bar = 0
            if "charges" in self.free: self.charges, self.until = self.k["charges"], self.t + 99
            for skill, how, n, cond in steps:
                self.now = skill
                if self.t >= end: break
                no = [c for c in cond if not CONDITIONS[c](self)]
                if no == ["charge"]: self.missed.setdefault(skill, set()).add(len(self.rounds)); self.say(f"{skill}: no Power Charge, skipped")
                if no: continue
                if skill == "wait": self.advance(n)
                elif skill == "Savage Fury":
                    g = self.k["skills"].get(skill) or M.die("the character has no Savage Fury"); self.fury_until = self.t + self.fury * self.rule["fury_seconds"] * duration(g); self.fury = 0
                elif how in ("empty", "left") and skill in self.k["skills"]:
                    if "charges" in self.free: self.charges = self.k["charges"]
                    self.channel(skill, n if how == "left" else 0)
                else:
                    i, s0 = 0, self.t
                    while self.t < end and (how == "once" and i < 1 or how == "times" and i < n or how == "seconds" and self.t - s0 < n or how == "primed" and not self.primed() and self.t - s0 < 60): self.attack(skill, i); i += 1
                self.say(skill)
            if self.t <= t0: M.die("nothing in this loop could be used, so time stands still. Add a step without a condition")
            self.rounds.append((t0, self.t - t0, self.laser - l0))
        return self


def duration(g):
    """How much longer Savage Fury lasts. PoB leaves the support out of this one."""
    x = g["supports"]; return g["parts"][0].get("DurationMod", 1) * (1 + (x.get("support_more_duration_skill_effect_duration_+%_final", 0) if isinstance(x, dict) else 0) / 100)


# ---------------------------------------------------------------- output
def play(k, loop, rule, **kw): return [Fight(k, loop, rule, seed, **kw).run() for seed in range(RUNS)]


mid = lambda L: statistics.median(L)


def dps(F):
    """Damage per second, averaged over every fight length from half to all of the time. Otherwise it depends on whether the last laser just made it."""
    n = min(len(f.curve) for f in F); return statistics.mean(f.curve[i] / (i + 1) for f in F for i in range(n // 2, n))


def report(name, k, loop, rule, flask):
    dry = play(k, loop, rule); F = play(k, loop, rule, flask=flask) if flask and any(f.short is not None for f in dry) else dry; b = dps(dry); full = lambda what: dps(play(k, loop, rule, free=(what,))) / b
    print(f"\n{name}: {loop['seconds']} seconds" + (f", {loop['about']}" if loop.get("about") else "")); print("  " + " > ".join(loop["steps"]))
    out = [f for f in dry if f.short is not None]; use = {s: mid([f.spent.get(s, 0) / f.t for f in dry]) for s in dry[0].spent}; top = sorted(((v, s) for s, v in use.items() if v >= 1), reverse=True)
    row = lambda n, verdict, x: print(f"  {n:<14} {verdict:<9} {x}")
    say = f"uses {sum(v for v, _ in top):.0f} per second ({', '.join(f'{s} {v:.0f}' for v, s in top)}), you regenerate {k['regen'][1]:.0f} to {k['regen'][2]:.0f}"
    if len(out) > RUNS / 2:
        row("Mana", "RUNS OUT", f"after {mid([f.short for f in out]):.0f} s without a flask. {say}")
        if flask:
            o2 = [f for f in F if f.short is not None]; row("", "", f"with your mana flask: {'still runs out after %.0f s' % mid([f.short for f in o2]) if len(o2) > RUNS / 2 else 'lasts'}, {mid([f.drinks for f in F]):.0f} of {flask['uses']} uses")
        x = full("mana"); row("", "", f"never running out would be {x:.2f}x damage" if x > 1 else f"the gaps cost no damage, because {loop.get('filler', 'Shred')} fills them and hits harder")
    else: row("Mana", "holds", f"lowest {mid([f.low for f in dry]):.0f} of {k['mana']:.0f}. {say}")
    avg = mid([f.ragesum / f.t for f in dry]); at = [f.full_at for f in dry if f.full_at is not None]
    row("Rage", "holds" if avg >= .8 * k["rage"] else "LOW", f"average {avg:.0f} of {k['rage']:.0f}, " + (f"full after {mid(at):.0f} s" if len(at) > RUNS / 2 else "never full") + f". Always full would be {full('rage'):.2f}x damage")
    if any(s[1] in ("empty", "left") for s in map(step, loop["steps"])):
        gone = {s: statistics.mean(len(f.missed.get(s, ())) / len(f.rounds) for f in dry) for s in {s for f in dry for s in f.missed}}; gone = {s: v for s, v in gone.items() if v >= .1}
        n = min(len(f.rounds) for f in dry); L = [statistics.mean(f.rounds[i][2] for f in dry) for i in range(max(1, n - 1))]; want = k["charges"] * 1.5
        row("Power Charges", "RUNS OUT" if not min(L) else "SHORT" if min(L) < .8 * want or gone else "holds", f"laser per round: {', '.join(f'{x:.1f} s' for x in L[:6])}, {want:.1f} s is the most. Always full would be {full('charges'):.2f}x damage")
        for s, v in gone.items(): row("", "", f"{s} had no charge to use in {v:.0%} of the rounds")
    elif any(s[0] in ("Devour", "Rend", "Wing Blast") for s in map(step, loop["steps"])):
        empty = statistics.mean(f.charges == 0 for f in dry); row("Power Charges", "holds" if empty < .1 else "SHORT", f"{statistics.mean(f.charges for f in dry):.1f} left at the end")
    low = mid([f.lowlife for f in dry]); row("Life", "holds" if low > .7 * k["life"] else "LOW", f"lowest {low:,.0f} of {k['life']:,.0f} from your own drains, before enemies hit you")
    print(f"  {'Damage':<14} {'':<9} {b:,.0f} per second" + ("" if loop.get("boss", True) else " to each enemy") + f", rounds of {mid([r[1] for f in dry for r in f.rounds[:-1]] or [dry[0].t]):.0f} s")
    return b


def cmd_sim(a, t, pr):
    rule = pr.p.get("sim") or M.die("profile.toml has no [sim] section"); loops = pr.p.get("loops") or M.die("profile.toml has no [loops.*]")
    names = a.loop or [n for n, l in loops.items() if not l.get("extra")]
    if any(loops.get(n, {}).get("waves") for n in names):
        import waves; return waves.command(a, t, pr, [n for n in names if n in loops], loops, rule)
    for n in names:
        if n not in loops: M.die(f"no loop '{n}', only {', '.join(loops)}")
    s0 = C.State(t, pr); pick = {i["name"].lower(): i for i in s0.c.get("idea", [])}; states = [s0]
    for x in a.change or []: states.append(s0.copy().put(pick[x.lower()]["try"] if pick.get(x.lower(), {}).get("try") else x))
    flask = s0.c.get("flasks", {}).get("mana"); print(f"Character: PoB export of {pr.exported}, level {s0.level}" + (", plus: " + ", ".join(pr.since) if pr.since else ""))
    for n in names:
        loop = loops[n]; K = numbers(states, loop, rule); got = []
        for x, k in zip(["now"] + (a.change or []), K): got.append(report(n if x == "now" else f"{n}, with {x}", k, loop, rule, flask))
        for x, d in zip(a.change or [], got[1:]): print(f"\n  {x}: {d / got[0]:.2f}x damage over the whole fight")
        for o in dict.fromkeys(K[0]["odd"]): print(f"  not simulated: {o}")
        if a.timeline:
            log = []; Fight(K[0], loop, rule, 0, log=log).run(); print("\n  one fight, step by step:"); print("\n".join(log[:a.timeline]))
