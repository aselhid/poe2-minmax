"""Wave clearing for `./minmax sim waves`: packs of monsters with life, places and rarity, so area, overkill and one-hit kills count.
Damage, crits, area, speed and costs come from Path of Building. Pack size and behaviour are assumptions under [loops.waves] in profile.toml."""
import math, random, re, statistics
import minmax as M, character as C, sim

RUNS = 40
OTHER = {"small packs": dict(normal=6, magic=1), "big packs": dict(normal=22, magic=5), "spread out": dict(spread=45), "balls don't overlap": dict(magma_overlap=False), "1 hit per enemy per throw": dict(magma_once=True), "long bounces": dict(magma_jump=25),
         "tougher magic and rare": dict(life_magic=4, life_rare=20)}


def life(level):
    s = (M.POB / "src/Data/Misc.lua").read_text(); return float(re.search(r"monsterLifeTable = \{([^}]*)\}", s)[1].split(",")[level - 1])


sim.CONDITIONS.setdefault("rare left", lambda f: any(e["kind"] == "rare" for e in f.foes) and len(f.foes) <= 3)


class Waves(sim.Fight):
    def __init__(self, k, loop, rule, seed, base, **kw):
        super().__init__(k, loop, rule, seed, **kw); self.base, self.foes, self.times, self.casts, self.first = base, [], [], [], []; self.dice = random.Random(seed * 7919 + 1)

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
            d = math.hypot(e["x"], e["y"]); go = min(self.loop["speed"] * dt, max(0, d - e["stop"]))
            if d and go: e["x"] -= e["x"] / d * go; e["y"] -= e["y"] / d * go

    def strike(self, p, at, radius, seen=None):
        """One area hit. Each enemy rolls its own crit and damage."""
        crit, mult = p.get("CritChance", 0) / 100, max(1, p.get("CritMultiplier", 1)); normal = p["hit"] / (1 + crit * (mult - 1))
        for e in self.foes:
            if math.hypot(e["x"] - at[0], e["y"] - at[1]) > radius + self.loop["body"] or seen is not None and id(e) in seen: continue
            if seen is not None: seen.add(id(e))
            real = normal * self.rng.uniform(.75, 1.25) * (mult if self.rng.random() < crit else 1); self.damage += min(real, max(0, e["life"])); e["life"] -= real

    def hit(self, skill, p, hits=1):
        L = self.loop; keep = self.damage; super().hit(skill, p, hits); self.damage = keep   # Rage and Savage Fury
        if not self.foes: return
        near = min(self.foes, key=lambda e: math.hypot(e["x"], e["y"]))
        if skill == "Rolling Magma":
            r = p["AreaOfEffectRadius"]; n = round(p.get("ProjectileCount", 1)); chains = round(p.get("ChainMax", 0)); jump = p["const"]["magma_orb_base_bounce_range"]
            best = max(self.foes, key=lambda e: sum(math.hypot(e["x"] - o["x"], e["y"] - o["y"]) < r for o in self.foes)); d = max(p["const"]["magma_orb_target_distance_absolute_minimum"], math.hypot(best["x"], best["y"])); a0 = math.atan2(best["y"], best["x"])
            jump = L.get("magma_jump", jump); once = [set() for _ in range(chains + 1)]; whole = set() if L.get("magma_once") else None
            for j in range(n):
                a = a0 + math.radians(L["magma_angle"]) * (j - (n - 1) / 2)
                for c in range(chains + 1): self.strike(p, ((d + c * jump) * math.cos(a), (d + c * jump) * math.sin(a)), r, whole if whole is not None else None if L["magma_overlap"] else once[c])
        elif skill == "Oil Barrage":
            t = max(self.foes, key=lambda e: e["life"]); self.strike(p, (t["x"], t["y"]), 0)
        else:
            big = 2.5 if p["part"] == "Lightning-Charged" else 1; r = p.get("AreaOfEffectRadius") if skill == "Pounce" else L["rend_radius"] * math.sqrt(big * p.get("AreaOfEffectMod", 1))
            a = math.atan2(near["y"], near["x"]); self.strike(p, (near["x"] - 5 * math.cos(a), near["y"] - 5 * math.sin(a)), r)
        self.bury()

    def bury(self): n = len(self.foes); self.foes = [e for e in self.foes if e["life"] > 0]; self.corpses += n - len(self.foes)

    def laser_rare(self, skill):
        """A tenth of a second at a time, and stops when the enemy is dead. A started Power Charge is lost."""
        self.ws = 1 if self.k["skills"][skill]["set1"] else 2
        while self.charges and any(e["kind"] == "rare" for e in self.foes):
            self.charges -= 1; left = self.part(skill, "Empowered")["const"]["electric_spit_empowered_channel_consume_power_charge_per_X_ms"] / 1000
            while left > 1e-9 and any(e["kind"] == "rare" for e in self.foes):
                p = self.part(skill, "Empowered"); cost = p["ManaPerSecondCost"] * max(1, p.get("speedMod", 1)) * .1
                if self.mana < cost: return
                self.mana -= cost; self.low = min(self.low, self.mana); self.advance(.1); left -= .1
                t = next(e for e in self.foes if e["kind"] == "rare"); real = p["hit"] * p["Speed"] * .1; self.damage += min(real, t["life"]); t["life"] -= real; self.bury()

    def use(self, skill):
        """Melee needs an enemy within reach: until then you wait for them, or dash the last part."""
        self.now = skill; g = self.k["skills"][skill]; reach = 12 + self.loop["body"] + g["parts"][0]["const"].get("base_melee_dash_range", 0)
        while g["melee"] and skill != "Devour" and skill != "Pounce" and self.foes and min(math.hypot(e["x"], e["y"]) for e in self.foes) > reach: self.advance(.05)
        if skill == "Oil Barrage": self.laser_rare(skill)
        else: self.attack(skill)

    def run(self):
        L = self.loop; steps, after = [sim.step(x) for x in L["steps"]], [sim.step(x) for x in L.get("after", [])]
        def ok(s): self.now = s[0]; return all(sim.CONDITIONS[c](self) for c in s[3])
        for i in range(L["packs"]):
            self.spawn(i); self.corpses = 0; t0, n = self.t, 0; all_ = len(self.foes)
            while self.foes and self.t - t0 < 120:
                s = next((s for s in steps if ok(s)), None) or M.die("no step of this loop can be used. End it with a step without a condition")
                self.use(s[0]); n += 1
                if n == 2: self.first.append(1 - len(self.foes) / all_)
            if n < 2: self.first.append(1)
            self.times.append(self.t - t0); self.casts.append(n)
            for s in after:
                if ok(s): self.use(s[0])
            self.advance(L["walk"])
        return self


def measure(k, loop, rule, base, runs=RUNS):
    F = [Waves(k, loop, rule, s, base).run() for s in range(runs)]; T = [x for f in F for x in f.times]; every = loop["rare_every"]
    plain = [x for f in F for i, x in enumerate(f.times) if i % every != every - 1]; rare = [x for f in F for i, x in enumerate(f.times) if i % every == every - 1]
    return dict(time=statistics.mean(T), plain=statistics.mean(plain), rare=statistics.mean(rare), casts=statistics.mean(c for f in F for c in f.casts), first=statistics.mean(x for f in F for x in f.first), rate=60 * loop["packs"] / statistics.mean(f.t for f in F),
                low=statistics.median(f.low for f in F), dry=sum(f.short is not None for f in F) / runs, err=statistics.stdev(statistics.mean(f.times) for f in F) / math.sqrt(runs))


def command(a, t, pr, names, loops, rule):
    s0 = C.State(t, pr); pick = {i["name"].lower(): i for i in s0.c.get("idea", [])}; print(f"Character: PoB export of {pr.exported}, level {s0.level}")
    changes = a.change or []; level = pr.fight["enemyLevel"]
    for n in names:
        if not loops[n].get("waves"): print(f"{n} is not a wave loop, run it on its own"); continue
        loop = loops[n]; print(f"\n{n}: {loop['about']}\n  " + " > ".join(loop["steps"]) + "\n  seconds to kill a pack, without walking. 'after 2' is the part of the pack that is dead after 2 skill uses")
        for lv in dict.fromkeys([level, 75, 80]):
            S = [s0.copy()] + [s0.copy().put(pick[x.lower()]["try"] if pick.get(x.lower(), {}).get("try") else x) for x in changes]
            for s in S: s.config["enemyLevel"] = lv
            K = sim.numbers(S, loop, rule); base = life(lv); print(f"\n  enemy level {lv}, a normal monster has {base:,.0f} life\n  {'':<26}{'pack':>8}{'with rare':>11}{'uses':>7}{'after 2':>9}{'packs/min':>11}{'low mana':>10}")
            R = [measure(k, loop, rule, base) for k in K]
            for x, k, r in zip(["now"] + changes, K, R):
                m = k["skills"]["Rolling Magma"]["parts"][0]; print(f"  {x[:25]:<26}{r['plain']:>7.2f}s{r['rare']:>10.2f}s{r['casts']:>7.1f}{r['first']:>8.0%}{r['rate']:>11.1f}{r['low']:>10.0f}" + (f"  {R[0]['time'] / r['time']:.2f}x kill speed, {r['rate'] / R[0]['rate']:.2f}x packs per minute" if r is not R[0] else "") + ("  RUNS OUT OF MANA" if r["dry"] > .5 else "") + f"  (magma radius {m.get('AreaOfEffectRadius', 0) / 10:.1f} m, {m.get('ProjectileCount', 1):.0f} balls, {m.get('ChainMax', 0):.0f} bounces, ±{r['err']:.2f} s)")
            if len(K) > 1:
                for w, o in OTHER.items():
                    q = [measure(k, {**loop, **o}, rule, base, 15) for k in K]; print(f"    if {w:<24} " + ", ".join(f"{q[0]['time'] / x['time']:.2f}x ({q[0]['time']:.2f} to {x['time']:.2f} s)" for x in q[1:]))
