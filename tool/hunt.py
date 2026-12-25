"""Two searches that change more than one thing at once: `uniques` (PoB's own list of uniques, one at a time on the character)
and `together` (supports and passives at the same time, because some only pay off as a pair)."""
import copy, itertools, math, re, sys, time
import minmax as M
import character as C

SLIP = .95   # how far a limit that isn't met yet may still drop
damage = lambda pr: [g.__setitem__("w", g["w"] * (g["field"] != "stun")) for g in pr.goals.values()]   # damage first, as in `next`


# ---------------------------------------------------------------- uniques
def cmd_uniques(a, t, pr):
    if not a.with_stun: damage(pr)
    s0 = C.State(t, pr); WEAR = {"Ring": ["Ring 1", "Ring 2"], **{s: [s] for s in C.ARMOUR}}
    for sl in C.LABEL:   # weapons and off-hands of the types worn now, because another type can switch the skills off
        if k := s0.kind(sl): WEAR.setdefault(k, []).append(sl)
    want = {s0.slot(a.slot)} if a.slot else {x for L in WEAR.values() for x in L}; types = [k for k, L in WEAR.items() if want & set(L)]
    if not types: M.die("uniques covers " + ", ".join(WEAR).lower())
    every = t.ask(None, "uniques", types=types); gone = [u for u in every if "No longer obtainable" in (u.get("source") or "")]; late = [u for u in every if u["level"] > s0.level and u not in gone]
    worn = {k: v.strip().splitlines() for k, v in s0.worn.items()}; rows = []
    for u in every:
        if u in gone or u in late: continue
        for sl in WEAR[u["type"]]:
            if sl not in want or any(l.strip() == u["name"] for l in worn.get(sl, [])): continue
            s = s0.copy(); s.items[sl] = u["text"]; L = worn.get(sl, [])
            q = next((l.split(":")[1].strip() for l in L if l.strip().startswith("Quality:")), "0"); s.edit(sl, "quality", q)   # same quality and runes as the one worn, for a fair comparison
            rune = [re.sub(r"\{[^}]*\}", "", l).strip() for l in L if "{rune}" in l and "Bonded:" not in l]
            if rune: s.edit(sl, "rune", "|".join(rune))
            rows.append((u, sl, s))
    b = C.score([s0])[0]; A = s0.asks(); n = len(A); best = {}
    got = t.score([(c, dict(slot=sl, text=s.items[sl]), sk, st) for _, sl, s in rows for c, _, sk, st in A], chunk=20, op="score_items", field="items")
    for i, (u, sl, s) in enumerate(rows):
        m = pr.read(got[i * n:i * n + n])
        if "error" in m: continue
        v = pr.worth(m, b); k = (u["name"], u["base"])
        if k not in best or v > best[k][0]: best[k] = (v, u, sl, s, m)
    good = sorted((x for x in best.values() if x[0] > .1), key=lambda x: -x[0])
    good = [(pr.worth(m, b), *x[1:4], m) for x, m in zip(good, C.score([x[3] for x in good[:4 * a.top]]))]; good = sorted((x for x in good if x[0] > .1), key=lambda x: -x[0])   # the ones shown are really put on
    need = lambda x: [re.sub(r" \(weapon set \d\)", "", w) for w, _ in pr.broken(x[4], b) if re.match(r"(Str|Dex|Int|Spirit)\b", w)] + ([f"you lose {-C.low(x[4], 'LifeRegenRecovery'):.0f} life per second"] if C.low(x[4], "LifeRegenRecovery") < 0 else [])
    C.head(pr, s0, b, ", against uniques with average rolls and the runes and quality you have now")
    for title, L in (("Beat what you wear, best damage first:", [x for x in good if not need(x)]), ("More damage, but something must be fixed first:", [x for x in good if need(x)])):
        if not L: continue
        print(title); w = 44; print(C.title(b, w))
        for v, u, sl, s, m in L[:a.top]: print(C.line(f"{u['name']}, {C.label(sl)}", m, b, pr, w))
        if len(L) > a.top: print(f"  {len(L) - a.top} more with smaller gains (--top shows them)")
        print()
        for x in L[:a.top]:
            v, u, sl, s, m = x; n = sum(y["name"] == u["name"] and y["base"] == u["base"] for y in every)
            print(f"{u['name']} ({u['base']}, level {u['level']:.0f}" + (f", best of {n} versions: {u['pick']}" if n > 1 else "") + f"): {'; '.join(tidy(l) for l in u['mods'])}")
            if u["bad"]: print("  PoB does not count: " + "; ".join(tidy(l) for l in u["bad"]))
            for f in dict.fromkeys(need(x)): print(f"  needs fixing: {f}")
            if u.get("source"): print("  " + re.sub(r"\w+\{([^}]*)\}", r"\1", u["source"]))
            for f in C.refused(s0.c, u["name"]): print("  " + f)
        print()
    print(f"{len(best)} uniques tried. Left out: {len({u['name'] for u in late})} above level {s0.level}, {len({u['name'] for u in gone})} no longer obtainable. Prices are not included.")


tidy = lambda l: re.sub(r"\s*\(Not supported in PoB yet\)", "", l).replace("\n", " ")


# ---------------------------------------------------------------- supports and passives together
class Joint(M.Tree):
    """The tree search with a set of supports. While scanning single passives, a skill only sees its own new supports,
    so searches that differ in one skill share the answers for the others. Everything that is reported uses all of them."""

    def __init__(self, t, pr, sup, hint):
        p = copy.copy(pr); p.changes = swapped(pr, sup); full = p.asks(None); self.full, self.own = full, []
        for i, g in enumerate(pr.goals.values()):
            q = copy.copy(pr); gem = g["skill"]["gem"]; q.changes = swapped(pr, {gem: sup[gem]} if gem in sup else {}); self.own.append(q.asks(None)[i])
        self.hint = hint; super().__init__(t, p)

    def pob(self, plans, fast=False):
        A = self.own if fast else self.full; n = len(A); S = [p.spec() for p in plans]
        got = self.t.score([(c, s, sk, st) for s in S for c, _, sk, st in A], chunk=25 if fast else 8, extra=dict(fast=True) if fast else {})
        return [self.pr.read(got[i * n:i * n + n]) for i in range(len(S))]

    def hinted(self, f, *a):
        """Proposals are made with the profile's own weights. With damage alone the search throws stun away, and every tree it
        proposes breaks the stun limits. What counts in the end is still `total`."""
        keep, self.pr.goals = self.pr.goals, self.hint
        try: return f(*a)
        finally: self.pr.goals = keep

    def effects(self, plan, among):
        return self.hinted(super().effects, plan, among)[0], self.pob([plan])[0]

    def last_ones(self, plan): return self.hinted(super().last_ones, plan)


def swapped(pr, sup):
    ch = {k: dict(v) for k, v in pr.changes.items()}
    for g, names in sup.items(): ch.setdefault(g, {})["supports"] = list(names)
    return ch


class Sets:
    """Ranks support sets for the goal skills under any tree. Supports that add no damage now (area, charges) are there for
    another reason that the score can't see, so they stay."""

    def __init__(self, t, pr, s0, top):
        self.t, self.pr, self.now, self.L, self.free, self.pool, self.room = t, pr, {}, {}, {}, {}, {}
        no = set(pr.p.get("supports", {}).get("avoid", [])) | {i["name"] for i in s0.c.get("idea", []) if i["status"] == "rejected"}
        self.gems = list(dict.fromkeys(g["skill"]["gem"] for g in sorted(pr.goals.values(), key=lambda g: -g["w"]) if g["w"]))
        for gem in self.gems:
            info = t.ask(self.ask(gem)[0][1][0], "supports", gem=gem); self.L[gem] = {x["name"]: x for x in info["supports"] if x["name"] not in no}; self.now[gem] = now = info["now"]; self.room[gem] = pr.sockets(gem, now) - len(now)
            r = self.run(gem, [now] + [[y for y in now if y != x] for x in now], {}); w = [k for k, _ in self.ask(gem)]
            self.free[gem] = [x for x, m in zip(now, r[1:]) if any(m["goal"][k] < r[0]["goal"][k] * .995 for k in w)]
            fixed = [x for x in now if x not in self.free[gem]]; names = [n for n in self.L[gem] if n not in fixed]
            one = sorted(((n, m) for n, m in zip(names, self.run(gem, [fixed + [n] for n in names], {})) if m), key=lambda x: -x[1]["v"])
            self.pool[gem] = list(dict.fromkeys([n for n, _ in one[:top]] + self.free[gem]))

    def ask(self, gem): return [(k, x) for (k, g), x in zip(self.pr.goals.items(), self.pr.asks(None)) if g["skill"]["gem"] == gem]

    def run(self, gem, sets, tree):
        A = self.ask(gem); r = iter(self.t.score([(c, s, sk, True) for s in sets for _, (c, _, sk, _) in A], op="score_supports", field="sets", extra=dict(gem=gem, **({"tree": tree} if tree else {})))); out = []
        for _ in sets:
            ms = [next(r) for _ in A]
            if any("error" in m for m in ms): out.append(None); continue
            goal = {k: m[self.pr.goals[k]["field"]] for (k, _), m in zip(A, ms)}
            short = sum(max(0, ms[0]["Req" + x] - ms[0][x]) for x in M.ATTRS)   # attribute points missing for the gems
            out.append(dict(goal=goal, v=-5 * short + sum(self.pr.goals[k]["w"] * 100 * math.log(max(x, 1e-9)) for k, x in goal.items())))
        return out

    def rank(self, gem, tree, floor):
        """Every set from the pool that keeps the fixed supports and the goals' lower limits, best first."""
        fixed = [x for x in self.now[gem] if x not in self.free[gem]]; F = lambda n: set(self.L[gem].get(n, {}).get("family", []))
        ok = lambda c: all(not F(x) & F(y) for x, y in itertools.combinations(fixed + list(c), 2))
        combos = [sorted(c) for c in itertools.combinations(self.pool[gem], min(len(self.pool[gem]), len(self.free[gem]) + self.room[gem])) if ok(c)]
        if sorted(self.free[gem]) not in combos: combos.append(sorted(self.free[gem]))
        R = [(fixed + c, m) for c, m in zip(combos, self.run(gem, [fixed + c for c in combos], tree)) if m]
        good = [x for x in R if all(x[1]["goal"][k] >= f * .995 for k, f in floor.items() if k in x[1]["goal"])]
        return sorted(good or [x for x in R if sorted(x[0]) == sorted(self.now[gem])], key=lambda x: -x[1]["v"])


def cmd_together(a, t, pr):
    hint = {k: dict(g) for k, g in pr.goals.items()}
    if not a.with_stun: damage(pr)
    tot = sum(g["w"] for g in pr.goals.values())
    for g in pr.goals.values(): g["w"] /= tot
    s0 = C.State(t, pr); say = lambda x: None if a.quiet else print(f"  {time.time() - t.t0:3.0f}s  {x}", file=sys.stderr, flush=True)
    now = pr.score(t, [dict(item={}, changes=False)])[0]; st = now["stats"].values()
    lower = {k: (v, min(s[k] for s in st)) for k, v in pr.floors.items() if v != "current" and min(s[k] for s in st) < v}
    # A limit the build doesn't meet yet would eat every point, and "no lower than now" would block every trade. So it may drop a little
    pr.floors = {k: lower[k][1] * SLIP if k in lower else v for k, v in pr.floors.items()}
    floor = {k: now["goal"][k] if g["floor"] == "current" else g["floor"] for k, g in pr.goals.items() if g["floor"]}
    sets = Sets(t, pr, s0, a.top); G = sets.gems; cur = {g: sets.now[g] for g in G}
    say("supports for " + ", ".join(f"{g} ({len(sets.free[g])} of {len(sets.now[g])} can change, {sets.room[g]} empty)" for g in G))
    rank = {g: sets.rank(g, {}, floor) for g in G}; best = {g: rank[g][0][0] for g in G}
    key = lambda s: tuple(tuple(sorted(s[g])) for g in G); trees = {}
    def joint(s): return trees.get(key(s)) or trees.setdefault(key(s), Joint(t, pr, s, hint))
    def climb(s, start=None):
        T = joint(s); T.pr.tune = {**pr.tune, **({"step": 6, "proposals": 16, "rounds": 5} if start else {})}   # from a good tree only a short climb is left
        p = T.climb(a.moves, start and M.Plan(dict(start.mode), dict(start.attrs)), True); p.T, p.sup = T, s; return p
    def fit(p, tag):
        """New passives can make other supports better, and the other way round, so take turns until neither helps."""
        for _ in range(3):
            again = {g: sets.rank(g, p.spec(), floor)[0][0] for g in G}
            if key(again) == key(p.sup): break
            q = climb(again, p); say(f"{tag}, supports fitted to that tree: score {q.score:.1f}")
            if q.score <= p.score: break
            p = q
        return p
    only = climb(cur); say(f"passives alone: score {only.score:.1f}"); p = fit(only, "together")
    # Then sets for the main skill that bring in something new. Each gets its own passives, because it may only pay off with those
    seen, main, n = set(cur[G[0]]) | set(p.sup[G[0]]), G[0], 0; L = sets.rank(main, p.spec(), floor); top = L[0][1]["v"]; worth = max(g["w"] for g in pr.goals.values() if g["skill"]["gem"] == main)
    for c, m in L:
        if n >= a.tries or m["v"] < top - 15 * worth: break
        if set(c) <= seen: continue
        n += 1; seen |= set(c); q = climb({**p.sup, main: c}, p); say(f"try {n}, with {', '.join(x for x in c if x not in p.sup[main])}: score {q.score:.1f}")
        if q.score > p.score: p = fit(q, f"try {n}")
    T = p.T; TB = joint(best)
    apart = TB.pob([only])[0]; rows = [("supports alone", TB.base), (f"passives alone ({T.moved(only)} moved)", only.m), ("both, picked separately", apart), (f"picked together ({T.moved(p)} moved)", p.m)]
    C.head(pr, s0, now); w = 32; print(C.title(now, w)); print(C.line("now", now, now, pr, w))
    for n, m in rows: print(C.line(n, m, now, pr, w))
    for k, (v, x) in lower.items(): print(f"note: {k} is {x:,.0f}, below the {v:,.0f} in [floors], so this search lets it drop to {x * SLIP:,.0f} at most")
    print("\nSupports:")
    for g in G:
        new, old = [x for x in p.sup[g] if x not in cur[g]], [x for x in cur[g] if x not in p.sup[g]]; stay = [x for x in cur[g] if x not in sets.free[g]]
        print(f"  {g}: " + (", ".join(new) + (f" for {', '.join(old)}" if old else "") + (f", filling {len(new) - len(old)} empty socket(s)" if len(new) > len(old) else "") if new else "no change") + (f"   (left alone, no damage to compare: {', '.join(stay)})" if stay else ""))
        for x in new: print(f"      {x}: {sets.L[g][x]['text']}")
    if T.moved(p): M.tree_report(t, T.pr, T, p, "together")
    else: print("\nPassives: no change")


def options(s):
    c = s.add_parser("uniques", help="which uniques beat what you wear, from PoB's own list"); c.add_argument("--slot", help="one slot only, such as gloves or weapon"); c.add_argument("--top", type=int, default=10); c.add_argument("--with-stun", action="store_true", help="rank on all goals. Without it, on damage only")
    c = s.add_parser("together", help="search supports and passives at the same time"); c.add_argument("--moves", type=int, default=20, help="most points to move (20)"); c.add_argument("--tries", type=int, default=1, help="other support sets to build a tree for (1). More is slower"); c.add_argument("--top", type=int, default=10, help="supports per skill to combine (10)"); c.add_argument("--with-stun", action="store_true", help="rank on all goals. Without it, on damage only, and stun may not drop"); c.add_argument("--quiet", action="store_true")
