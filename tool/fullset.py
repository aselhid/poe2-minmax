"""Finds the best full set of gear from the saved trade pages within a budget.

The effect of each single item is measured in Path of Building. Sets are first judged by adding those effects up, the best ones are then scored for real,
and the search starts again around the winner. Every set that is reported has been scored for real."""
import heapq, itertools, math, random, time
import minmax as M

RES = {"FireResist": 75, "ColdResist": 75, "LightningResist": 75}
PAIR = ("Weapon 1", "Weapon 1 Swap")
STARTS = 6   # how many times the search begins again
KEEP = dict(id="now", name="keep yours", price=0.0, text=None)


class Search:
    """cands: {slot: [dict(id, name, price, text)]}. charms: how many are worn. weapon: "one" = the build wears one weapon in both sets and it can only stay in one, "shared" = one weapon may fill both sets, "two" = the sets hold different weapons."""

    def __init__(self, t, pr, cands, now, gear, charms=0, weapon="two", seconds=150, seed=7, stop=None):
        self.t, self.pr, self.now, self.g, self.charms, self.weapon, self.seconds, self.stop = t, pr, now, gear, charms, weapon, seconds, stop or (lambda: False)
        self.rnd = random.Random(seed); self.C = {s: [dict(KEEP, id="your weapon" if s in PAIR and weapon == "one" else f"your {s}"), *L] for s, L in cands.items()}; self.S = list(self.C)
        self.need = {a: v for a, v in gear.get("attributes", {}).items()}; self.floor = pr.limits(now); self.seen, self.evals = {}, 0
        self.goal_floor = {k: now["goal"][k] if g["floor"] == "current" else g["floor"] for k, g in pr.goals.items() if g["floor"]}
        self.v0 = self.flat(now)

    # ---- numbers that add up well: logarithms for what multiplies, plain values for the rest
    def flat(self, m):
        v = {("g", k): math.log(max(x, 1e-9)) for k, x in m["goal"].items()}
        for s, st in m["stats"].items():
            v["ehp", s] = math.log(max(st["TotalEHP"], 1e-9)); v["move", s] = st[M.SPEED]; v["spirit", s] = st["SpiritUnreserved"]; v["charms", s] = st.get("CharmLimit", 0); v["regen", s] = 100 * st["LifeRegenRecovery"] / max(st["Life"], 1)
            for a in M.ATTRS: v[a, s] = st[a] - max(self.need.get(a, 0), st["Req" + a])
            for k in (*RES, *self.floor): v[k, s] = st[k]
        return v

    def broken(self, v):
        """How far the hard limits are missed. 0 when all are met."""
        b = 0
        for s in self.now["stats"]:
            b += sum(max(0, -v[a, s]) for a in M.ATTRS) / 10 + max(0, self.g.get("spare_spirit", 0) - v["spirit", s]) / 10 + max(0, self.v0["move", s] - v["move", s] - 1e-6) + max(0, min(self.charms, self.v0["charms", s]) - v["charms", s])
            b += sum(max(0, x - v[k, s]) / max(abs(x), 1) for k, x in self.floor.items()) + max(0, self.g.get("min_regen_pct", -99) - v["regen", s])
        return b + sum(max(0, math.log(max(x, 1e-9)) - v["g", k]) for k, x in self.goal_floor.items())

    def value(self, v): b = self.broken(v); return self.gain(v) - (100 + 10000 * b if b > 1e-6 else 0)

    def gain(self, v):
        """The score of ./minmax market, less a little for resistances under the cap. `value` also takes a lot off for a broken limit."""
        n = len(self.now["stats"]); x = 100 * sum(g["w"] * (v["g", k] - self.v0["g", k]) for k, g in self.pr.goals.items() if g["w"])
        x += 100 * self.g.get("ehp_weight", .7) * sum(v["ehp", s] - self.v0["ehp", s] for s in self.now["stats"]) / n + 20 * sum(v["move", s] - self.v0["move", s] for s in self.now["stats"]) / n
        s = next(iter(self.now["stats"])); x -= .3 * sum(max(0, cap - v[k, s]) - max(0, cap - self.v0[k, s]) for k, cap in RES.items())
        return x

    # ---- sets
    def key(self, x): return tuple(x[s]["id"] for s in self.S)
    def cost(self, x): return sum(x[s]["price"] for s in self.S if not (s == PAIR[1] and self.weapon == "shared" and PAIR[0] in x and x[s]["id"] == x[PAIR[0]]["id"]))   # a shared weapon is paid once
    def clash(self, x):
        """One item can't be worn in two places."""
        ids = [x[s]["id"] for s in self.S if not (s == PAIR[1] and self.weapon == "shared" and PAIR[0] in x and x[s]["id"] == x[PAIR[0]]["id"])]; return len(set(ids)) < len(ids)

    def legal(self, x, budget): return self.cost(x) <= budget + 1e-9 and not self.clash(x)

    def exact(self, sets):
        """Scores sets in Path of Building."""
        new = list({self.key(x): x for x in sets if self.key(x) not in self.seen}.values()); self.evals += len(new)
        if new:
            for x, m in zip(new, self.pr.wear(self.t, [{s: x[s]["text"] for s in self.S if x[s]["text"]} for x in new])):
                v = None if "error" in m else self.flat(m); self.seen[self.key(x)] = dict(set=x, m=m, v=v, value=self.value(v) if v else -1e9, cost=self.cost(x))
        return [self.seen[self.key(x)] for x in sets]

    def estimate(self, center, budget, n, rank):
        """The n best sets when the single effects around `center` are added up."""
        E = self.exact([center])[0]
        if not E["v"]: return []
        keys = list(E["v"]); v0 = [E["v"][k] for k in keys]; pool = {}
        for s in self.S: pool[s] = [c for c in (rank or self.C)[s] if c["price"] <= budget + 1e-9]; pool[s] += [] if any(c["id"] == center[s]["id"] for c in pool[s]) else [center[s]]
        one = iter(self.exact([{**center, s: c} for s in self.S for c in pool[s]])); D = []
        for s in self.S:
            row = [(c, next(one)) for c in pool[s]]; row = [(c, x) for c, x in row if x["v"]]
            if rank is None: 
                # the best by value, and the best before limits: another slot may make up for what those lack
                a, b = ([c for c, x in sorted(row, key=lambda y: -f(y[1])) if c["text"]][:12] for f in (lambda x: x["value"], lambda x: self.gain(x["v"])))
                self.rank[s] = list({c["id"]: c for c in a + b}.values()) + [self.C[s][0]]
            D.append([(c, [x["v"][k] - b for k, b in zip(keys, v0)]) for c, x in row])
        N = range(len(self.S)); top = {}; R = self.rnd; at = [next(i for i, (c, _) in enumerate(D[j]) if c["id"] == center[s]["id"]) for j, s in enumerate(self.S)]
        ids, price = [[c["id"] for c, _ in d] for d in D], [[c["price"] for c, _ in d] for d in D]; twin = [self.S.index(s) for s in PAIR] if self.weapon == "shared" and set(PAIR) <= set(self.S) else None
        def ok(q):   # the same as `legal`, but quick
            L = [j for j in N if not (twin and j == twin[1] and ids[j][q[j]] == ids[twin[0]][q[twin[0]]])]; return sum(price[j][q[j]] for j in L) <= budget + 1e-9 and len({ids[j][q[j]] for j in L}) == len(L)
        for _ in range(6):
            p = list(at); tot = list(v0); e = self.value(dict(zip(keys, tot))) if self.legal(center, budget) else -1e18
            for step in range(2500):
                heat = 25 * (1 - step / 2500) + .1; q = list(p); w = tot
                for j in R.sample(N, R.randint(1, min(3, len(D)))):
                    q[j] = R.randrange(len(D[j]))
                if not ok(q): continue
                for j in N:
                    if q[j] != p[j]: w = [x - y + z for x, y, z in zip(w, D[j][p[j]][1], D[j][q[j]][1])]
                f = self.value(dict(zip(keys, w)))
                if f >= e or R.random() < math.exp((f - e) / heat): p, tot, e = q, w, f; top[tuple(q)] = f
        return [{s: D[j][q[j]][0] for j, s in enumerate(self.S)} for q in sorted(top, key=lambda q: -top[q])[:n]]

    def pairs(self, e, budget, n=60):
        """The most promising sets that differ in two slots. A cheaper item in one slot can pay for a better one in another."""
        one = {s: [(c, x["v"]) for c, x in zip(self.rank[s], self.exact([{**e["set"], s: c} for c in self.rank[s]])) if x["v"] and c["id"] != e["set"][s]["id"]] for s in self.S}; v0, out = e["v"], []
        for a, b in itertools.combinations(self.S, 2):
            for c, x in one[a]:
                part = {k: x[k] - v0[k] for k in v0}
                for d, y in one[b]:
                    if self.legal(z := {**e["set"], a: c, b: d}, budget): out.append((self.value({k: y[k] + part[k] for k in v0}), len(out), z))
        return [z for _, _, z in heapq.nlargest(n, out)]

    def climb(self, e, budget):
        while not self.stop():
            L = [x for s in self.S for c in self.rank[s] for x in [{**e["set"], s: c}] if self.legal(x, budget)]; best = max(self.exact(L), key=lambda x: (round(x["value"], 4), -x["cost"]), default=e)
            if best["value"] <= e["value"] + 1e-4: best = max(self.exact(self.pairs(e, budget)), key=lambda x: (round(x["value"], 4), -x["cost"]), default=e)
            if best["value"] <= e["value"] + 1e-4: return e
            e = best
        return e

    def best(self, budget, starts=()):
        """dict(set, m, value, cost, finished), or None when nothing fits the budget. One climb can stop at a set that no small change improves, so it begins several times."""
        now = {s: self.C[s][0] for s in self.S}; self.rank, t0, begun = {}, time.time(), 0; best = max(self.exact([x for x in (now, *starts) if self.legal(x, budget)]), key=lambda x: x["value"], default=None)
        over = lambda: time.time() - t0 > self.seconds or self.stop()
        while begun < STARTS and not over():
            center, rank, stale, top = now if begun % 2 == 0 or not best else best["set"], None, 0, None; begun += 1
            while stale < 2 and not over():
                L = self.exact([x for x in self.estimate(center, budget, 40, rank) if self.legal(x, budget)]); found = max(L + ([top] if top else []), key=lambda x: (round(x["value"], 4), -x["cost"]), default=None)
                if not found: break
                found = self.climb(found, budget); rank = self.rank
                if top is None or found["value"] > top["value"] + 1e-4: top, stale, center = found, 0, found["set"]
                else:
                    stale += 1; center = dict(top["set"])   # shake it up and look again from there
                    for s in self.rnd.sample(self.S, min(3, len(self.S))): center[s] = self.rnd.choice(self.rank[s])
            if top and (best is None or top["value"] > best["value"] + 1e-4): best = top
        return best and dict(best, finished=begun >= STARTS and not over(), met=bool(best["v"]) and self.broken(best["v"]) < 1e-6)

    def backup(self, best, slot, budget):
        """What to take in this slot when the listing is gone."""
        L = [x for c in self.rank.get(slot, []) if c["id"] != best["set"][slot]["id"] for x in [{**best["set"], slot: c}] if self.legal(x, budget)]
        e = max(self.exact(L), key=lambda x: x["value"], default=None); return e and dict(c=e["set"][slot], met=bool(e["v"]) and self.broken(e["v"]) < 1e-6)
