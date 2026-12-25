"""Wave clearing for `./minmax sim waves`: packs of monsters with life, places and rarity, so area, overkill and one-hit kills count.
Damage, crits, area, speed and costs come from Path of Building, the shape of a skill from its file in rules/. Pack size and behaviour are assumptions, see [waves] in rules/_fight.toml."""
import math, random, re, statistics
import minmax as M, sim, rules as RU

RUNS = 40
LIMIT = 30   # seconds. A pack that lives longer ends the run
OTHER = {"small packs": dict(normal=6, magic=1), "big packs": dict(normal=22, magic=5), "spread out": dict(spread=45), "smaller areas (0.8x radius)": dict(area=.8), "1 hit per enemy per use": dict(once=True), "tougher magic and rare": dict(life_magic=4, life_rare=20)}
RANK = {"normal": 0, "magic": 1, "rare": 2}


def life(level):
    s = (M.POB / "src/Data/Misc.lua").read_text("utf-8"); return float(re.search(r"monsterLifeTable = \{([^}]*)\}", s)[1].split(",")[level - 1])


sim.CONDITIONS["rare left"] = lambda f: any(e["kind"] == "rare" for e in getattr(f, "foes", ())) and len(f.foes) <= 3


def shape(g, p):
    """What a skill without a rule for its area probably does."""
    if p.get("AreaOfEffectRadius"): return dict(shape="circle", at="front" if g["melee"] else "crowd", radius="AreaOfEffectRadius")
    if g["projectile"]: return dict(shape="fan", angle=8)
    return dict(shape="one")


class Waves(sim.Fight):
    def __init__(self, k, loop, seed, base, **kw):
        super().__init__(k, loop, seed, **kw); self.base, self.foes, self.times, self.casts, self.first, self.failed = base, [], [], [], [], False; self.dice = random.Random(seed * 7919 + 1)

    def spawn(self, i):
        """Uses its own dice, so every build meets the same packs."""
        L, r = self.loop, self.dice; self.foes = []
        kinds = ["normal"] * L["normal"] + ["magic"] * L["magic"] + ["rare"] * (i % L["rare_every"] == L["rare_every"] - 1)
        for kind in kinds:
            a, d = r.uniform(0, 2 * math.pi), L["spread"] * math.sqrt(r.random())
            self.foes.append(dict(kind=kind, x=L["start_distance"] + d * math.cos(a), y=d * math.sin(a), stop=r.uniform(8, 18), life=self.base * r.uniform(.8, 1.2) * {"normal": 1, "magic": L["life_magic"], "rare": L["life_rare"]}[kind]))

    def advance(self, dt):
        super().advance(dt)
        for e in self.foes:   # they run at you, who stands at 0, 0
            d = far(e); go = min(self.loop["speed"] * dt, max(0, d - e["stop"]))
            if d and go: e["x"] -= e["x"] / d * go; e["y"] -= e["y"] / d * go

    # ---- damage
    def wound(self, e, x): self.damage += min(x, max(0, e["life"])); e["life"] -= x
    def strike(self, p, L, hits=1):
        """One hit on each of these enemies. Each rolls its own crit and damage."""
        crit, mult = p.get("CritChance", 0) / 100, max(1, p.get("CritMultiplier", 1)); normal = p["hit"] * hits / (1 + crit * (mult - 1))
        for e in L: self.wound(e, normal * self.rng.uniform(.75, 1.25) * (mult if self.rng.random() < crit else 1))

    def near(self, x, y, radius): return [e for e in self.foes if math.hypot(e["x"] - x, e["y"] - y) <= radius + self.loop["body"]]

    def deal(self, skill, p, hits, area, how=None):
        if not self.foes or not p["hit"]: return
        r = how or self.k.rules.get(skill, {}).get("area") or shape(self.k.skills[skill], p); v = {**self.k.scope(skill), **{k: x for k, x in p.items() if isinstance(x, (int, float))}, **p["const"]}; get = lambda k, default: RU.value(r[k], v) if k in r else default
        close = min(self.foes, key=far); size = self.loop.get("area", 1) * math.sqrt(area * (p.get("AreaOfEffectMod", 1) if r.get("grows") else 1)); radius = get("radius", 0) * size; what, body = r["shape"], self.loop["body"]
        seen = set() if self.loop.get("once") else None
        def hit(L):
            if seen is not None: L = [e for e in L if id(e) not in seen]; seen.update(map(id, L))
            self.strike(p, L, hits)
        crowd = lambda R: max(self.foes, key=lambda e: sum(math.hypot(e["x"] - o["x"], e["y"] - o["y"]) < R for o in self.foes))
        if what == "one": hit([self.target()])
        elif what == "circle":
            at = r.get("at", "crowd"); a = math.atan2(close["y"], close["x"]); c = crowd(radius) if at == "crowd" else close
            for _ in range(int(get("times", 1))): hit(self.near(0, 0, radius) if at == "you" else self.near(close["x"] - 5 * math.cos(a), close["y"] - 5 * math.sin(a), radius) if at == "front" else self.near(c["x"], c["y"], radius))
        elif what in ("cone", "line"):
            c = crowd(15); a = math.atan2(c["y"], c["x"]); reach = get("length", 60) * size; half = math.radians(get("angle", 60)) / 2; wide = get("width", 4) * size / 2
            def inside(e):
                d, b = far(e), abs((math.atan2(e["y"], e["x"]) - a + math.pi) % (2 * math.pi) - math.pi)
                return d <= reach + body and (b <= half + math.atan2(body, max(d, 1)) if what == "cone" else b < math.pi / 2 and d * math.sin(b) <= wide + body)
            hit([e for e in self.foes if inside(e)])
        elif what == "fan": self.fan(p, hit, a=math.atan2(close["y"], close["x"]), n=max(1, round(get("count", p.get("ProjectileCount", 1)))), angle=get("angle", 8), pierce=round(get("pierce", p.get("PierceCount", 0))), chain=round(get("chain", p.get("ChainMax", 0))), radius=radius, reach=get("length", 80))
        elif what == "bounce":
            c = crowd(radius); d = max(get("first", 0), far(c)); a0 = math.atan2(c["y"], c["x"]); n, times = round(get("count", 1)), round(get("times", 1)); per = [set() for _ in range(times)]
            for j in range(n):
                a = a0 + math.radians(get("angle", 12)) * (j - (n - 1) / 2)
                for b in range(times):
                    L = self.near((d + b * get("jump", 10)) * math.cos(a), (d + b * get("jump", 10)) * math.sin(a), radius)
                    if not r.get("overlap", True): L = [e for e in L if id(e) not in per[b]]; per[b].update(map(id, L))
                    hit(L)
        self.bury(skill)

    def fan(self, p, hit, a, n, angle, pierce, chain, radius, reach):
        """Every projectile flies straight, passes through some enemies, then jumps to others nearby. With a radius it explodes where it hits."""
        for j in range(n):
            b = a + math.radians(angle) * (j - (n - 1) / 2); c, s = math.cos(b), math.sin(b)
            way = sorted((x, i) for i, e in enumerate(self.foes) for x in [e["x"] * c + e["y"] * s] if 0 <= x <= reach and abs(e["y"] * c - e["x"] * s) <= self.loop["body"] + 1); L = [self.foes[i] for _, i in way[:pierce + 1]]
            for _ in range(chain if L else 0):
                o = L[-1]; near = [e for e in self.foes if not any(e is x for x in L) and math.hypot(e["x"] - o["x"], e["y"] - o["y"]) <= 40]
                if not near: break
                L.append(min(near, key=lambda e: math.hypot(e["x"] - o["x"], e["y"] - o["y"])))
            for e in L: hit(self.near(e["x"], e["y"], radius) if radius else [e])

    def target(self): return max(self.foes, key=lambda e: (RANK[e["kind"]], e["life"]))
    def keep(self, skill, p, x):
        """Totems, minions and ground hit whoever is close, ground everyone in it."""
        r = p.get("AreaOfEffectRadius", 0) * self.loop.get("area", 1)
        if self.foes: c = min(self.foes, key=far); [self.wound(e, x) for e in (self.near(c["x"], c["y"], r) if r else [c])]; self.bury(skill)
    def burn(self, x):
        if self.foes: self.wound(self.target(), x); self.bury(None)
    def tick(self, skill, p, d):
        if self.foes: self.wound(self.target(), p["hit"] * p.get("Speed", 0) * d); self.bury(skill)

    def bury(self, skill):
        n = len(self.foes); self.foes = [e for e in self.foes if e["life"] > 0]; dead = n - len(self.foes)
        if "Corpse" in self.n: self.n["Corpse"] = min(99.0, self.n["Corpse"] + dead)
        for _ in range(dead if "kill" in self.k.gives or self.k.auto else 0): self.event("kill", skill)

    # ---- the loop
    def play(self, s):
        """Melee needs an enemy within reach: you wait until they come, dash the last part, and step up to those who stay away."""
        skill, how, n, cond = s; g, r = self.k.skills[skill], self.k.rules.get(skill, {}); self.now = skill; reach = r.get("reach", 12 + g["parts"][0]["const"].get("base_melee_dash_range", 0)) + self.loop["body"]
        while (g["melee"] or "reach" in r) and self.foes and min(map(far, self.foes)) > reach:
            if any(far(e) > e["stop"] + .01 for e in self.foes) and self.loop["speed"]: self.advance(.05); continue
            c = min(self.foes, key=far); go = 1 - reach / far(c) + .01; dx, dy = c["x"] * go, c["y"] * go; self.advance(math.hypot(dx, dy) / 40)
            for e in self.foes: e["x"] -= dx; e["y"] -= dy
        if r.get("channel", {}).get("spends"): self.channel(skill, n if how == "left" else 0, lambda: bool(self.foes) and all(self.is_(c) for c in cond if c == "rare left"))
        else: self.use(skill, self.turn.get(skill, 0)); self.turn[skill] = self.turn.get(skill, 0) + 1

    def run(self):
        L = self.loop; steps, after = [sim.step(x) for x in L["steps"]], [sim.step(x) for x in L.get("after", [])]; self.always()
        for i in range(L["packs"]):
            self.spawn(i); self.turn = {}; t0, n = self.t, 0; all_ = len(self.foes)
            if "Corpse" in self.n: self.n["Corpse"] = 0.0
            while self.foes and self.t - t0 < LIMIT:
                s = next((s for s in steps if self.can(s[0], s[3])), None)
                if not s or s[0] == "wait": self.advance(.1); continue
                self.play(s); n += 1
                if n == 2: self.first.append(1 - len(self.foes) / all_)
            if n < 2: self.first.append(1)
            self.times.append(self.t - t0); self.casts.append(n)
            if self.foes: self.failed = True; break
            for s in after:
                if self.can(s[0], s[3]): self.play(s)
            self.advance(L["walk"])
        return self


def far(e): return math.hypot(e["x"], e["y"])


def measure(k, loop, base, runs=RUNS):
    F = [Waves(k, loop, s, base).run() for s in range(runs)]; T = [x for f in F for x in f.times]; every = loop["rare_every"]; mean = lambda L: statistics.mean(L) if L else 0
    return dict(time=mean(T), plain=mean([x for f in F for i, x in enumerate(f.times) if i % every != every - 1]), rare=mean([x for f in F for i, x in enumerate(f.times) if i % every == every - 1]), casts=mean([c for f in F for c in f.casts]), first=mean([x for f in F for x in f.first]),
                rate=60 * sum(len(f.times) for f in F) / sum(f.t for f in F), failed=sum(f.failed for f in F) / runs, low=statistics.median(f.low for f in F), dry=sum(f.short is not None for f in F) / runs, err=statistics.stdev(mean(f.times) for f in F) / math.sqrt(runs))


def report(name, S, labels, loop, R, level):
    loop = {"seconds": 1e5, "boss": False, **loop}; print(f"\n{name}: {loop.get('about', 'pack after pack')}\n  " + " > ".join(loop["steps"]) + "\n  seconds to kill a pack, without walking. 'after 2' is the part of the pack that is dead after 2 skill uses")
    for lv in dict.fromkeys([level, *loop.get("levels", [])]):
        for s in S: s.config["enemyLevel"] = lv
        K = [sim.Kit(s, loop, R) for s in S]; base = life(lv); print(f"\n  enemy level {lv}, a normal monster has {base:,.0f} life\n  {'':<26}{'pack':>8}{'with rare':>11}{'uses':>7}{'after 2':>9}{'packs/min':>11}{'low mana':>10}")
        Q = [measure(k, loop, base) for k in K]
        for x, k, r in zip(labels, K, Q):
            print(f"  {x[:25]:<26}{r['plain']:>7.2f}s{(format(r['rare'], '.2f') + 's' if r['rare'] else '-'):>11}{r['casts']:>7.1f}{r['first']:>8.0%}{r['rate']:>11.1f}{r['low']:>10.0f}" + (f"  {Q[0]['time'] / r['time']:.2f}x kill speed, {r['rate'] / Q[0]['rate']:.2f}x packs per minute" if r is not Q[0] else "") + ("  RUNS OUT OF MANA" if r["dry"] > .5 else "") + (f"  PACKS SURVIVE {LIMIT} SECONDS in {r['failed']:.0%} of the runs, so the other numbers mean little" if r["failed"] else "") + f"  (±{r['err']:.2f} s)")
        if len(K) > 1:
            for w, o in OTHER.items(): q = [measure(k, {**loop, **o}, base, 15) for k in K]; print(f"    if {w:<28} " + ", ".join(f"{q[0]['time'] / x['time']:.2f}x ({q[0]['time']:.2f} to {x['time']:.2f} s)" for x in q[1:]))
    for s in S: s.config.pop("enemyLevel", None)
    sim.basis(K[0]); print("  guesses: pack size, monster life by rarity and how they move. See [waves] in rules/_fight.toml")
