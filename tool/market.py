"""Ranks the trade pages the player copied by hand, one text file per slot, and finds the best full set from them. It never touches the trade site."""
import math, re, time
from pathlib import Path
import minmax as M, character as C, fullset, gear, listings, paths
from minmax import ATTRS, SPEED, SURV, ehp, gain, low

cell = lambda x: str(x).replace("|", "/").replace("\n", " ")


class Market:
    def __init__(self, t, pr, folder, top):
        self.t, self.pr, self.dir, self.top, self.g = t, pr, folder, top, pr.p.get("gear", {}); s = C.State(t, pr); g = self.g
        self.level, self.F, self.charms, self.weapon = int(s.level), gear.places(s, g), gear.charms(s), gear.weapon(s, g)
        pr.changes, pr.items = {**pr.weapon_sets(pr.xml), **g.get("changes", {})}, {}
        self.now, self.rates, self.done, self.sets, self.busy = pr.score(t, [dict(item={})])[0], {"exalted": 1.0, **g.get("rates", {})}, {}, None, False
        self.dir.mkdir(parents=True, exist_ok=True)
        for f in self.F:
            if not (self.dir / f"{f}.txt").exists(): (self.dir / f"{f}.txt").touch()

    def stamps(self):
        out = {}
        for f in self.F:
            try: s = (self.dir / f"{f}.txt").stat(); out[f] = (s.st_mtime_ns, s.st_size)
            except FileNotFoundError: out[f] = None  # some editors replace the file while saving
        return out

    # ---- one slot
    def rank(self, f):
        x = self.F[f]; slot = x.slot; p = self.dir / f"{f}.txt"; text = p.read_text("utf-8", "replace") if p.exists() else ""
        r = self.done[f] = dict(title=x.title, slot=slot, limit=gear.limit(self.g, f), rows=[], notes=[], empty=not text.strip(), when=p.stat().st_mtime if p.exists() else 0)
        if r["empty"]: return
        items = listings.parse(text, lambda L: self.t.ask(None, "lines", lines=L))
        fit = list({i["text"]: i for i in items if i["type"] == x.kind}.values()); other = sum(i["type"] != x.kind for i in items)
        if not items: r["notes"].append("I found no items in this file. Copy the whole results page and paste it again.")
        elif other: r["notes"].append(f"{other} item(s) are not a {x.kind} and were skipped." + (f" To look for another type here, set types = {{ {f} = \"TYPE\" }} under [gear] in profile.toml." if slot in C.LABEL else ""))
        good, bad = [], 0
        for i in fit:
            try: i["pob"] = self.t.ask(None, "item", text=i["text"]); good.append(i)
            except SystemExit: bad += 1
        if bad: r["notes"].append(f"{bad} item(s) could not be read.")
        # a jewel needs a socket, which the tree may not have, so its stats are added on their own
        got = self.pr.score(self.t, [dict(item={}, config={"customMods": "\n".join(i["mods"])}) for i in good]) if slot == "Jewel" else self.pr.wear(self.t, [{slot: i["text"]} for i in good])
        for i, m in zip(good, got): r["rows"].append(self.judge(i, m, slot, r["limit"]))
        r["rows"].sort(key=lambda x: (bool(x["stop"]), -x["score"]))

    def judge(self, i, m, slot, limit):
        """stop = reasons not to buy it as it is, so it ranks last. check = worth a look first."""
        now, g, st, stop, check = self.now, self.g, m["stats"].values(), [], []
        cost = round(i["price"][0] * self.rates[i["price"][1]], 2) if i["price"] and i["price"][1] in self.rates else None
        if not i["price"]: stop.append("price not read")
        elif cost is None: stop.append(f"no rate for {i['price'][1]} in profile.toml")
        elif limit and cost > limit: stop.append("over your limit")
        if g.get("instant_only") and not i["instant"]: stop.append("not instant, the seller must be online")
        for k, v in g.get("attributes", {}).items():
            if low(m, k) < v: stop.append(f"{k} {low(m, k):.0f}, needs {v}")
        for k in ATTRS:
            if k not in g.get("attributes", {}) and any(s[k] < s["Req" + k] for s in st): stop.append(f"not enough {k}")
        if low(m, "SpiritUnreserved") < 0: stop.append("not enough Spirit")
        d = 100 * (low(m, SPEED) - low(now, SPEED))
        if d < -.1: stop.append(f"{d:.0f}% move speed")
        lv = (i["shown"].get("level") or [i["pob"].get("level") or 0])[0]
        if lv > self.level: stop.append(f"needs level {lv:.0f}")
        if slot == "Belt" and low(m, "CharmLimit") < min(self.charms, low(now, "CharmLimit")):
            if re.search(r"Has \d Charm Slot", i["text"]): stop.append(f"only {low(m, 'CharmLimit'):.0f} Charm Slot(s), you wear {self.charms} charms")
            else: check.append(f"must have {self.charms} Charm Slots")
        for k, n, have in (("phys", "physical damage", [i["pob"].get("phys_min"), i["pob"].get("phys_max")]), ("aps", "attack speed", [i["pob"].get("aps")])):
            if k in i["shown"] and all(have) and any(abs(x - y) > max(1.5 if k == "phys" else .02, .02 * x) for x, y in zip(i["shown"][k], have)): check.append(f"maybe misread: the page's {n} doesn't match")
        if i["unknown"]: check.append("not counted: " + "; ".join(i["unknown"][:3]))
        diff = [f"{n} {low(m, k) - low(now, k):+.0f}" + ("%" if u else "") for n, k, u in SURV if abs(low(m, k) - low(now, k)) >= .5]
        if d > .1: diff.append(f"move speed {d:+.0f}%")
        s = self.pr.worth(m, now) + g.get("ehp_weight", .7) * 100 * math.log(ehp(m) / ehp(now))
        return dict(i=i, m=m, cost=cost, score=s, stop=stop, check=check, diff=diff)

    # ---- the best full set
    def find_sets(self, stop):
        """One set per budget. Items without a price in Exalted, sellers who must be online when those are left out, and items above the character's level don't count."""
        cands = {}
        for r in self.done.values():
            if r["slot"] == "Jewel": continue   # needs a socket, so not part of the set
            for x in r["rows"]:
                i = x["i"]
                if x["cost"] is None or self.g.get("instant_only") and not i["instant"] or (i["shown"].get("level") or [i["pob"].get("level") or 0])[0] > self.level or r["limit"] and x["cost"] > r["limit"]: continue
                cands.setdefault(r["slot"], []).append(dict(id=(i["name"], x["cost"], i["text"]), name=i["name"], price=x["cost"], text=i["text"], listed=i["price"], base=i["base"], mods=i["mods"]))
        if not cands: self.sets = None; return
        a, b = fullset.PAIR
        if self.weapon == "shared" and (a in cands or b in cands): cands[a] = cands[b] = list({c["id"]: c for c in cands.get(a, []) + cands.get(b, [])}.values())
        S = fullset.Search(self.t, self.pr, cands, self.now, self.g, self.charms, self.weapon, stop=stop); chosen = [{s: next((c for c in S.C[s] if c["name"] == n.get(s)), S.C[s][0]) for s in S.S} for n in [self.g.get("chosen_set")] if n]
        out, L = {}, []
        for b in sorted(self.g.get("set_budgets") or [self.g.get("limit") or math.inf]):
            r = S.best(b, [*chosen, *(x["set"] for x in out.values())])
            if stop(): return
            if r:
                for n in chosen:   # a near tie doesn't change a list the player is already buying from
                    if S.legal(n, b) and r["value"] - S.exact([n])[0]["value"] < 1: r = dict(S.exact([n])[0], finished=r["finished"], met=S.broken(S.exact([n])[0]["v"]) < 1e-6)
                out[b] = r
        for b, r in out.items():
            same = next((x for x in L if S.key(x["set"]) == S.key(r["set"])), None)
            if same: same["budgets"].append(b); continue
            picks = {s: c for s, c in r["set"].items() if c["text"]}; real = self.pr.score(self.t, [dict(item={}, items={s: c["text"] for s, c in picks.items()})])[0]   # loaded for real, not swapped in
            L.append(dict(r, m=real, budgets=[b], picks=picks, backups={s: S.backup(r, s, b) for s in picks}, gap=max(abs(real["goal"][k] / max(r["m"]["goal"][k], 1e-9) - 1) for k in real["goal"] if real["goal"][k])))
        self.sets, self.evals = L, S.evals

    def cash(self, price):
        """The price as listed, and what it is worth in Exalted when that differs."""
        if not price: return "?"
        n, cur = price; return f"{n:g} {cur}" + (f" (about {n * self.rates[cur]:.3g} Exalted)" if cur != "exalted" and cur in self.rates else "")

    def seller(self, slot, c):
        """The account name on the saved page. Only when exactly one listing has this name and price."""
        found = set()
        for f, x in self.F.items():
            path = self.dir / f"{f}.txt"
            if x.slot != slot or not path.exists(): continue
            page = path.read_text("utf-8", "replace")
            for m in re.finditer(rf"^{re.escape(c['name'])}\n", page, re.M):
                end = re.compile(r"^(.+#\d+) listed ", re.M).search(page, m.end())
                if end and listings.price_of([listings.clean(l) for l in page[m.end():end.start()].splitlines()]) == tuple(c["listed"]): found.add(end[1])
        return f"`{found.pop()}`" if len(found) == 1 else "not read, see the page"

    # ---- results.md
    def rate_lines(self):
        used = {x["i"]["price"][1] for r in self.done.values() for x in r["rows"] if x["i"]["price"]} - {"exalted"}
        if not used: return []
        day = self.g.get("rates_date"); known = sorted(used & set(self.rates)); L = []
        if known: L.append("Prices in other orbs are converted to Exalted: " + ", ".join(f"1 {c} = {self.rates[c]:g}" for c in known) + (f" (rates from {day})" if day else "") + ".")
        if day and known and (time.time() - time.mktime(day.timetuple())) / 86400 > 3: L.append("**These rates are more than 3 days old.** Update rates and rates_date in profile.toml.")
        if used - set(self.rates): L.append("No rate yet for: " + ", ".join(sorted(used - set(self.rates))) + ". Those items rank last until you add one to rates in profile.toml.")
        return [" ".join(L), ""]

    def set_lines(self):
        if self.busy: return ["## Best full set", "", "Working it out. This part updates by itself in a minute or two.", ""]
        out, title, now = [], {x.slot: x.title for x in self.F.values()}, self.now; full = lambda c: cell(f"{c['base']}, {c['name']}")
        for r in self.sets or []:
            m, picks = r["m"], r["picks"]; cap = " or ".join(f"{b:g}" for b in r["budgets"])
            out += [f"## Best full set" + ("" if cap == "inf" else f" for {cap} Exalted") + (f": costs {r['cost']:g} Exalted" if picks else ""), ""]
            if not picks: out += ["Nothing on the saved pages beats what you wear within this budget.", ""]; continue
            def other(s):
                b = r["backups"].get(s)
                if not b or not b["met"]: return "ask first, the set depends on it"
                return f"{full(b['c'])}, {self.cash(b['c']['listed'])}" if b["c"]["text"] else "keep yours"
            out += ["| Slot | Buy | Price | If it is gone |", "|---|---|---|---|"] + [f"| {title[s]} | {full(c)} | {self.cash(c['listed'])} | {other(s)} |" for s, c in picks.items()]
            pay = {}
            for c in picks.values(): n, cur = c["listed"]; pay[cur] = pay.get(cur, 0) + n
            if set(pay) - {"exalted"}: out += ["", "To pay: " + ", ".join(f"{n:g} {c}" for c, n in sorted(pay.items(), key=lambda x: x[0] != "exalted")) + ". Sellers want the listed orb. If you don't have it or want to keep yours, swap Exalted for it at the in-game Currency Exchange, which also takes gold."]
            out += ["", "Match these stats before you pay:", ""] + [f"- **{full(c)}** ({title[s]}), {self.cash(c['listed'])}, seller {self.seller(s, c)}: {cell('; '.join(c['mods']))}" for s, c in picks.items()]
            kept = [title[s] for s in title if s not in picks and s != "Jewel"]
            if kept: out += ["", "Keep what you wear: " + ", ".join(kept) + "."]
            out += ["", "Together: " + ", ".join(f"{self.name(k)} {gain(m['goal'][k], now['goal'][k])}" for k in self.pr.goals) + f", effective health {gain(ehp(m), ehp(now))}.",
                    "", "Now and after: " + ", ".join(f"{n} {low(now, k):.0f} to {low(m, k):.0f}" + ("%" if u else "") for n, k, u in SURV) + f", move speed {100 * low(now, SPEED) - 100:+.0f}% to {100 * low(m, SPEED) - 100:+.0f}%.", ""]
            warn = [f"{self.name(k)} is {gain(m['goal'][k], now['goal'][k])}" for k in self.pr.goals if m["goal"][k] < now["goal"][k] * .98]
            for n, k in (("mana regeneration", "ManaRegenRecovery"), ("life regeneration", "LifeRegenRecovery")):
                if low(now, k) > 0 and low(m, k) < low(now, k) * .85: warn.append(f"{n} falls from {low(now, k):.0f} to {low(m, k):.0f} per second")
            if not r["met"]: warn.append("this set breaks a limit: " + ("; ".join(x for x, _ in self.pr.broken(m, now)) or "see the numbers above"))
            if r["gap"] > .005: warn.append(f"Path of Building gives {r['gap']:.1%} different damage when the set is worn for real, so another set may be better")
            if not r["finished"]: warn.append("the search ran out of time, so a better set may exist")
            out += [f"- **Check:** {cell(w)}" for w in warn] + ([""] if warn else [])
        return out

    def name(self, k): return f"{C.show(k)} ({self.pr.goals[k]['skill']['gem']})"

    def write(self):
        cash = lambda i: self.cash(i["price"]); goals = list(self.pr.goals)
        out = ["# Market results", "", f"Updated {time.strftime('%H:%M:%S')}. Changes are against what you wear now, one item at a time. Score 0 is no change, higher is better.", ""] + self.rate_lines() + self.set_lines()
        for f, r in ((f, self.done.get(f)) for f in self.F):
            if not r or r["empty"]: continue
            old = (time.time() - r["when"]) / 86400; out += [f"## {r['title']}" + (f" (up to {r['limit']:g} Exalted)" if r["limit"] else ""), ""]
            if old > 1: out += [f"You saved this page {old:.0f} day(s) ago, so these may be sold. Copy it again.", ""]
            if r["slot"] == "Jewel": out += ["Counted by their stats alone, as if you had a free jewel socket.", ""]
            if r["rows"]:
                b = next((x for x in r["rows"] if not x["stop"]), None)
                best = f"**Best: {cell(b['i']['name'])}, {cash(b['i'])}**" if b and b["score"] > 0 else "**Nothing here is worth buying.** " + ("The best one you can buy is no better than what you wear." if b else "Every item has a problem, see the last column.")
                out += [best, "", "| | Item | Price | Score | " + " | ".join(self.name(k) for k in goals) + " | Effective health | Also changes | Check |", "|" + "---|" * (7 + len(goals))]
                for n, x in enumerate(r["rows"][:self.top], 1):
                    i, m = x["i"], x["m"]
                    out.append("| " + " | ".join([str(n), f"{cell(i['name'])}, {i['base']}", cash(i), f"{x['score']:+.1f}"] + [gain(m["goal"][k], self.now["goal"][k]) for k in goals]
                               + [gain(ehp(m), ehp(self.now)), cell(", ".join(x["diff"])) or "-", cell("; ".join(["**" + s + "**" for s in x["stop"]] + x["check"])) or "-"]) + " |")
                if len(r["rows"]) > self.top: out += ["", f"{len(r['rows']) - self.top} more items ranked lower."]
                out.append("")
            out += [n + "\n" for n in r["notes"]]
        left = [f"`{f}.txt`" for f, r in self.done.items() if r["empty"]]
        if left: out += ["## Still empty", "", ", ".join(left), ""]
        tmp = self.dir / "results.tmp"; tmp.write_text("\n".join(out), "utf-8"); tmp.replace(self.dir / "results.md")


def cmd_market(a, t, pr):
    C.assume(t, pr); m = Market(t, pr, Path(a.folder).resolve() if a.folder else paths.home() / "markets", a.top); seen, idle = {}, time.time(); clock = lambda: time.strftime("%H:%M:%S")
    if not a.once: print(f"Watching {paths.shown(m.dir)}\nPaste a results page into the file for its slot and save. The ranking is in results.md. Press Ctrl+C to stop.", flush=True)
    try:
        while True:
            cur = m.stamps(); todo = [f for f in cur if cur[f] != seen.get(f, 0)]
            if todo:
                if seen: time.sleep(.4)  # let the editor finish writing
                cur = m.stamps(); t1 = time.time()
                for f in todo: m.rank(f)
                seen.update({f: cur[f] for f in todo}); m.busy = any(r["rows"] for r in m.done.values()) and not a.no_set; m.write()
                for f in todo:
                    r = m.done[f]; ok = [x for x in r["rows"] if not x["stop"]]
                    if not r["empty"]: print(f"{clock()}  {f}: " + (f"{len(r['rows'])} items, " + (f"best {ok[0]['i']['name']} ({ok[0]['score']:+.1f})" if ok else "none you can buy") if r["rows"] else "") + "".join(" " + n for n in r["notes"]), flush=True)
                if m.busy:
                    m.find_sets(lambda: not a.once and m.stamps() != seen)   # a newer save starts over
                    if a.once or m.stamps() == seen:
                        m.busy = False; m.write(); print(f"{clock()}  best full set: " + ("; ".join(f"{' or '.join('any price' if b == math.inf else f'{b:g} ex' for b in x['budgets'])}: {len(x['picks'])} items for {x['cost']:g}" for x in m.sets or []) or "none") + f"  [{time.time() - t1:.0f}s]", flush=True)
                idle = time.time()
            if a.once: print(f"wrote {paths.shown(m.dir / 'results.md')}"); break
            if t.pool.w and time.time() - idle > 60: t.pool.close()  # frees the memory. PoB starts again in 2 seconds
            time.sleep(1)
    except KeyboardInterrupt: print("\nStopped.")
