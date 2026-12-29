"""Sorts items the player copied in the game: keep, sell to a player, scrap or sell to a vendor. `./minmax loot`.
Every item is tried on every character in my/. Prices only come from trade pages the player saved by hand. It never reads the clipboard, the game or the trade site."""
import collections, datetime as dt, html, math, re, sys, time
from pathlib import Path
import minmax as M, character as C, listings, paths

# [loot] in profile.toml changes any of these
DEFAULT = dict(upgrade_ratio=1.05, trade_min_exalted=3, market_matches=3, market_days=3, roll_tolerance=.15, price_check_item_level=75, targets={}, trade_signals=[
    dict(mods={"to maximum Life": 150}), dict(mods={"increased Movement Speed": 30}), dict(mods={"to Level of all": 4}), dict(type="Amulet", mods={"to Level of all": 2}), dict(type="Belt", mods={"Charm Slots": 2, "to maximum Life": 100})])
RULE = {"name": str, "base": str, "type": str, "item_level": (int, float), "mods": dict}
NUMBER = re.compile(r"\d+(?:\.\d+)?")
START = re.compile(r"(?im)^(?:Item Class:[^\n]*\n)?Rarity:[^\n]*")


def blocks(text):
    """One text per item. The game puts eight dashes between the parts of an item, exactly three can stand between two items."""
    out = []
    for part in re.split(r"(?m)^---[ \t]*$", text.lstrip("\ufeff").replace("\r\n", "\n")):
        at = [m.start() for m in START.finditer(part)]; out += [part[a:b].strip() for a, b in zip([0] + at, at + [len(part)])]
    return [x for x in out if x]


def settings(pr):
    own = pr.p.get("loot", {}); c = {**DEFAULT, **own}
    for k, v in own.items():
        if k not in DEFAULT: M.die(f"[loot] in profile.toml has '{k}', which isn't a setting. There are: {', '.join(DEFAULT)}")
        if type(DEFAULT[k]) in (int, float) and (isinstance(v, bool) or not isinstance(v, (int, float))) or not isinstance(DEFAULT[k], (int, float)) and not isinstance(v, type(DEFAULT[k])): M.die(f"[loot] {k} in profile.toml can't be {v!r}")
    for r in [*c["trade_signals"], *(x for L in c["targets"].values() for x in (L if isinstance(L, list) else [L]))]:
        if not isinstance(r, dict) or not r or any(k not in RULE or not isinstance(v, RULE[k]) for k, v in r.items()): M.die(f"[loot] in profile.toml: {r!r} isn't a rule. A rule has one or more of {', '.join(RULE)}, and mods is a table such as {{ \"to maximum Life\" = 100 }}")
    return c


def matches(it, rule):
    """Name, base and type have to be the same, and every mod at least this high."""
    if any(k in rule and rule[k].casefold() != it[k].casefold() for k in ("name", "base", "type")) or it.get("item_level", 0) < rule.get("item_level", 0): return False
    best = lambda text: max((float(m[0]) for l in it["mods"] if text.casefold() in l.casefold() and (m := re.search(r"[+-]?\d+(?:\.\d+)?", l))), default=-math.inf)
    return all(best(text) >= least for text, least in rule.get("mods", {}).items())


# ---------------------------------------------------------------- your characters
def characters(t, pr):
    """(name, profile, state) of every character in my/, the active one first."""
    first = paths.active(); out = []
    for n in [first] + [x for x in paths.names() if x != first]:
        paths.PICK = n
        try:
            p = pr if n == first else M.Profile(paths.home() / "profile.toml")
            if p is not pr: C.use(t, p)
            s = C.State(t, p); p.changes, p.items = {**p.weapon_sets(p.xml), **p.p.get("gear", {}).get("changes", {})}, {}; out.append((n, p, s))
        finally: paths.PICK = None
    return out


def compare(t, who, L, c):
    """Tries every item in every slot where this character wears the same kind."""
    name, pr, s = who; cls = (re.search(r'<Build [^>]*className="([^"]*)"', pr.xml) or [0, None])[1]; tries = []; low = M.low
    for i in L:
        if i["only"] and i["only"] != cls: continue
        tries += [(i, sl) for sl in s.places(i["type"]) if not sl.startswith("Weapon") or s.kind(sl) == i["type"]]   # another weapon type belongs to another build
    if not tries: return
    now, *got = pr.wear(t, [{}] + [{sl: i["text"]} for i, sl in tries]); best = {}
    if "error" in now: M.die(f"{name}: {now['error']}")
    for (i, sl), m in zip(tries, got):
        if "error" in m: i["review"].append(f"{name}: Path of Building couldn't score it"); continue
        dmg, life = math.exp(pr.worth(m, now) / 100), M.ehp(m) / max(M.ehp(now), 1e-9); score = dmg * life ** pr.p.get("gear", {}).get("ehp_weight", .7); move = low(m, M.SPEED) - low(now, M.SPEED)
        stop = list(dict.fromkeys(re.sub(r" \(weapon set \d+\)", "", x) for x, _ in pr.broken(m, now))) + ([f"movement speed {move:+.0%}"] if move < -.001 else [])
        worn = next((html.unescape(l.strip()) for l in s.worn[sl].strip().splitlines()[1:2]), "what you wear") if sl in s.worn else "an empty slot"
        text = f"{name}: {C.label(sl)}, instead of {worn}, {score:.2f}x ({dmg:.2f}x damage, {life:.2f}x effective health" + (f", movement speed {move:+.0%}" if move > .001 else "") + ")"
        if id(i) not in best or (not stop, score) > best[id(i)][0]: best[id(i)] = ((not stop, score), i, text, stop)
    for (_, score), i, text, stop in best.values():
        i["tried"].append(text + "".join("; " + x for x in stop) + ("" if score >= c["upgrade_ratio"] else f"; less than {c['upgrade_ratio']:g}x"))
        if score < c["upgrade_ratio"]: continue
        if stop: i["review"].append(f"{text}, but {'; '.join(stop)}")
        else: i["keep"].append(text + (f". Stash it until level {i['level']:.0f}" if i["level"] > s.level else ""))


# ---------------------------------------------------------------- prices
def rolls(lines):
    out = collections.defaultdict(list)
    for l in lines: l = listings.clean(l).casefold(); out[NUMBER.sub("#", l)].append(tuple(map(float, NUMBER.findall(l))))
    return out


def alike(a, b, tolerance):
    """The same mods, with nearly the same rolls. One more or one less mod is another price."""
    return a.keys() == b.keys() and all(len(a[k]) == len(b[k]) and all(len(x) == len(y) and all(abs(p - q) <= max(1, tolerance * abs(p)) for p, q in zip(x, y)) for x, y in zip(sorted(a[k]), sorted(b[k]))) for k in a)


def market(t, folders, L, c, rates):
    """The listings on saved pages that aren't too old, by item type."""
    want, out = {i["base"] for i in L}, collections.defaultdict(list)
    for f in sorted(x for d in folders if d.exists() for x in d.glob("*.txt")):
        when = f.stat().st_mtime; text = f.read_text("utf-8-sig", "replace")
        if time.time() - when > c["market_days"] * 86400 or not any(n in text for n in want): continue
        for x in listings.parse(text, lambda lines: t.ask(None, "lines", lines=lines)):
            if x["base"] in want and x["price"] and not x["unknown"] and x["price"][1] in rates:
                out[x["base"]].append(dict(x, cost=round(x["price"][0] * rates[x["price"][1]], 2), day=dt.date.fromtimestamp(when), rolls=rolls(x["mods"]), quality=x["shown"].get("quality", [0])[0], sockets=x["shown"].get("sockets", [0])[0]))
    return out


def price(i, pages, c):
    """(lowest price in Exalted, how it was found) from listings like this one, or None when there are too few."""
    if i["fractured"]: return None   # a page doesn't say which mod is fractured
    mine = rolls(i["mods"]); same = {}
    for x in pages.get(i["base"], []):
        if any(x[k] != i[k] for k in ("corrupted", "quality", "sockets")) or i["rarity"] in ("UNIQUE", "RELIC") and x["name"] != i["name"] or not alike(mine, x["rolls"], c["roll_tolerance"]): continue
        k = (x["name"], x["text"], x["cost"])
        if k not in same or x["day"] > same[k]["day"]: same[k] = x
    if len(same) < c["market_matches"]: return None
    P, D = [x["cost"] for x in same.values()], [x["day"] for x in same.values()]
    return min(P), f"{len(same)} listings like it ask {min(P):g} to {max(P):g} Exalted, on pages saved {min(D)}" + (f" to {max(D)}" if max(D) != min(D) else "")


def signs(i, c):
    """Why it may be worth something although no saved page has its price."""
    L = ["it is unique"] if i["rarity"] in ("UNIQUE", "RELIC") else []
    if i["fractured"]: L.append("it is fractured")
    if i["item_level"] >= c["price_check_item_level"]: L.append(f"its item level is {i['item_level']:.0f}")
    return L + list(dict.fromkeys(l for r in c["trade_signals"] if matches(i, r) for l in i["mods"] if any(x.casefold() in l.casefold() for x in r.get("mods", {}))))


def verdict(i, ask, c):
    """(what to do, reasons)"""
    if i["keep"]: return "KEEP", i["keep"] + [f"check: {x}" for x in i["review"]] + ([ask[1]] if ask else [])
    if i["review"]: return "REVIEW", i["review"] + ([ask[1]] if ask else [])
    if ask and ask[0] >= c["trade_min_exalted"]: return "SELL TO PLAYER", [ask[1]]
    if not ask and (L := signs(i, c)): return "REVIEW", ["look up its price, because " + ", ".join(L) + ". The saved pages have too few items like it"]
    if i["gear"] and (i["sockets"] or i["quality"]): return "SCRAP", [" and ".join(([f"{i['sockets']:.0f} socket(s) for Artificer's Shards"] if i["sockets"] else []) + ([f"{i['quality']:.0f}% quality for quality currency"] if i["quality"] else []))] + ([ask[1]] if ask else [])
    return "VENDOR", ["sell it for gold" + (", or disenchant it for shards" if i["rarity"] != "NORMAL" else "")] + ([ask[1]] if ask else [])


def options(s):
    p = s.add_parser("loot", help="what to do with items you copied in the game: keep, sell, scrap or vendor"); p.add_argument("file", help="a file with the items as the game copies them, or - to pipe them in"); p.add_argument("--explain", action="store_true", help="show the comparison with what every character wears")


def cmd_loot(a, t, pr):
    text = sys.stdin.read() if a.file == "-" else C.item_file(a.file).read_text("utf-8-sig"); B = blocks(text); c = settings(pr)
    if not B: M.die("no items in there. Copy an item in the game with Ctrl+C and paste it into the file, one after the other")
    L, say = [], []
    for b in B:
        if not re.match(r"(?i)(Item Class:[^\n]*\n)?Rarity:", b): say.append(("REVIEW", b.splitlines()[0], ["copy the whole item, with its Rarity line"])); continue
        i = t.ask(None, "loot_item", text=b)
        if "error" in i or not (i["gear"] or i["type"] in ("Ring", "Amulet", "Belt")): say.append(("REVIEW", i.get("name") or (b[b.lower().index("rarity:"):].splitlines() + ["item"])[1], ["not a piece of gear that this can judge"])); continue
        i.update(text=b, keep=[], review=[], tried=[]); say.append(i)
        if re.search(r"(?im)^Unidentified\s*$", b): i["review"].append("identify it first"); continue
        if "item_level" not in i: i["review"].append("copy the whole item, with its Item Level"); i["item_level"] = 0; continue
        if i["unknown"]: i["review"].append("Path of Building can't read " + "; ".join(i["unknown"][:3]))
        for who, R in c["targets"].items():
            if any(matches(i, r) for r in (R if isinstance(R, list) else [R])): i["keep"].append(f"{who}: matches your target, stash it")
        L.append(i)
    W = characters(t, pr); league = pr.p.get("gear", {}).get("league", "")
    for w in W: compare(t, w, L, c)
    pages = market(t, [paths.MY / n / "markets" for n, p, _ in W if p.p.get("gear", {}).get("league", "") == league], L, c, {"exalted": 1, **pr.p.get("gear", {}).get("rates", {})})
    print("Checked for " + ", ".join(f"{n} (level {s.level:.0f})" for n, _, s in W) + "".join(f", targets of {n}" for n in c["targets"]) + "\n")
    for i in say:
        word, name, why = i if isinstance(i, tuple) else (lambda v: (v[0], i["name"], v[1]))(verdict(i, price(i, pages, c) if i in L else None, c)); print(f"{word}: {name}\n" + "\n".join(f"    {x}" for x in why))
        if a.explain and isinstance(i, dict): print("\n".join(f"    tried on {x}" for x in i["tried"]) or "    no character wears this kind of item")
