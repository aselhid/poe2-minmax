"""Makes the trade search links for the gear and passives you have now. It only builds links and never opens the trade site.

The weights come from Path of Building: take the worn item out, add one stat at a time, and see how much the score of ./minmax market rises."""
import base64, gzip, json, math, re, subprocess, time
from urllib.parse import quote
import minmax as M, character as C, gear, listings, paths

ATTR = {"Str": "explicit.stat_4080418644", "Dex": "explicit.stat_3261801346", "Int": "explicit.stat_328541901"}
MOVE, MOST = "explicit.stat_2250533757", 28   # the trade site refuses very long queries


def mods():
    out = subprocess.run([str(M.LUAJIT), str(M.ENGINE / "trade-mods.lua"), str(M.POB / "src/Data/QueryMods.lua")], capture_output=True, text=True, check=True).stdout
    L = {}
    for m in map(json.loads, out.splitlines()):
        if m["id"].split(".")[0] not in ("explicit", "implicit") or m["text"].startswith("Legacy of"): continue
        L.setdefault(m["id"], m)["on"].update(m["on"])   # one stat can be listed once per item type
    # PoB's data has only a few stats for quarterstaves. What rolls on all other two-handed melee weapons rolls on them too
    two = ("2HAxe", "2HMace", "2HSword")
    for m in L.values():
        if "Quarterstaff" not in m["on"] and all(k in m["on"] for k in two): m["on"]["Quarterstaff"] = m["on"]["2HMace"]
    return list(L.values())


def line(m, v):
    n = f"{v:g}"; s = m["text"].replace("(Local)", "").strip()
    return ("+" if m["plus"] and s.startswith("#") else "") + s.replace("#", n)


def shape(s): return re.sub(r"\s+", " ", re.sub(r"[+-]?\d[\d,]*(?:\.\d+)?|#", "#", s.replace("(Local)", "")).replace("+#", "#")).strip().lower()


def label(s): return re.sub(r"^(#%? )?(to |increased |of )?", "", s.replace("Adds # to # ", "added ").replace(" (Local)", ""))


def bare(state, slot):
    """The worn item with every stat taken off."""
    L = state.text(slot).split("\n"); at = next(i for i, l in enumerate(L) if l.startswith("Implicits:"))
    return "\n".join([l for l in L[:at] if not re.match(r"(Quality|Sockets|Rune|LevelReq|Item Level):", l)] + ["Implicits: 0"])


def move(state, slot):
    """Movement speed on the worn item."""
    m = re.search(r"(\d+)% increased Movement Speed", state.worn.get(slot, "")); return int(m[1]) if m else 0


def total(item, w):
    """What the trade site would show as Sum."""
    s = 0
    for l in item["mods"]:
        if shape(l) in w: n = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", l)]; s += w[shape(l)] * (sum(n) / len(n) if n else 1)
    return s


def link(q):
    code = base64.urlsafe_b64encode(gzip.compress(json.dumps(q, separators=(",", ":")).encode(), 9, mtime=0)).decode()
    assert json.loads(gzip.decompress(base64.urlsafe_b64decode(code))) == q
    return code


def command(a, t, pr):
    g = pr.p.get("gear", {}); g.get("league") or M.die("write your league under [gear] in profile.toml first, spelled as on the trade site"); M_, base, eh = mods(), C.State(t, pr), g.get("ehp_weight", .7); jobs, zero, probe, F = {}, {}, [], gear.places(C.State(t, pr), g)
    for f, pl in F.items():
        slot = pl.slot; s = base.copy(); kind = gear.TRADE[pl.kind][0]; loose = slot == "Jewel" or slot not in base.worn   # nothing to put the stats on
        if not loose: s.items[slot] = bare(base, slot)
        zero[f] = len(probe); probe.append(s); rows = [(m, max(1, int(sum(m["on"][kind]) / 2))) for m in M_ if kind in m["on"]]
        known = t.ask(None, "lines", lines=[line(m, v) for m, v in rows]); rows = [r for r, k in zip(rows, known) if k.get("mod")]; jobs[f] = []
        for m, v in rows:
            x = s.copy()
            if loose: x.config["customMods"] = line(m, v)
            else: x.items[slot] += "\n" + line(m, v)
            jobs[f].append((m, v, len(probe))); probe.append(x)
    level = int(base.level); R = C.score(probe); worth = lambda m, b: pr.worth(m, b) + eh * 100 * math.log(M.ehp(m) / M.ehp(b)); now = C.score([base])[0]
    head = f"https://www.pathofexile.com/trade2/search/poe2/{quote(g['league'])}/"; out = []
    for f, pl in F.items():
        slot, title = pl.slot, pl.title
        b = R[zero[f]]; W = sorted(((worth(R[i], b) / v, v, m) for m, v, i in jobs[f] if "error" not in R[i]), key=lambda x: -x[0] * x[1]); W = [x for x in W if x[0] * x[1] > .15][:MOST]
        if not W: print(f"{f}: no stat on this item type helps your goals or your effective health, so there is no search for it"); continue
        top = max(w for w, _, _ in W); need = []
        for k, v in g.get("attributes", {}).items():
            if slot != "Jewel" and (short := v - M.low(b, k)) > 0: need.append(dict(id=ATTR[k], value=dict(min=math.ceil(short))))
        if slot == "Boots" and (speed := g.get("move_speed") or move(base, slot)): need.append(dict(id=MOVE, value=dict(min=speed)))
        w = {}
        for x, _, m in W:
            if m["id"].startswith("explicit") or shape(m["text"]) not in w: w[shape(m["text"])] = round(100 * x / top, 3) or .001
        page = paths.home() / "markets" / f"{f}.txt"; txt = page.read_text("utf-8", "replace") if page.exists() else ""; want = pl.kind
        old = sorted(total(i, w) for i in listings.parse(txt, lambda L: t.ask(None, "lines", lines=L)) if i["type"] == want) if txt.strip() else []
        least = old[len(old) // 10] if old else .8 * min(1, level / 70) * max(100 * x / top * v for x, v, _ in W)   # low levels can't wear the high rolls
        limit = gear.limit(g, f)
        flt = [dict(id=m["id"], value=dict(weight=round(100 * x / top, 3) or .001)) for x, _, m in W]
        q = dict(filters=dict(req_filters=dict(disabled=False, filters=dict(lvl=dict(max=level))), **({"trade_filters": dict(filters=dict(price=dict(max=limit)))} if limit else {}), type_filters=dict(filters=dict(category=dict(option=gear.TRADE[want][1]), rarity=dict(option="nonunique")))),
                 stats=[dict(type="weight", filters=flt, value=dict(min=round(least))), {"type": "and", "filters": need}, {"type": "not", "filters": []}], status=dict(option="available"))
        spirit = M.low(b, "SpiritUnreserved")
        if slot == "Amulet" and spirit < 0: q["type"] = "Solar Amulet"
        have = base.worn.get(slot, "").strip().split("\n"); have = have[1].strip() if len(have) > 1 else "empty"
        out.append(dict(f=f, title=title, have=have, url=head + link(q), limit=limit, least=round(least), best=list(dict.fromkeys(label(m["text"]) for _, _, m in W)), need=need, solar="type" in q, n=len(W), saved=len(old), now=worth(now, b), sp=spirit))
        print(f"{f}: {len(W)} stats, min Sum {round(least)}, needs {[(n['id'][-4:], n['value']['min']) for n in need]}, worn is worth {out[-1]['now']:.1f}, best {'; '.join(f'{line(m, v)} {x * v:.1f}' for x, v, m in W[:7])}")
    D = ["# Trade searches", "", f"Made with `./minmax searches` on {time.strftime('%d %B %Y')} for level {level}. Run it again after you change gear or passives." + (f" Counts \"{g['assume']}\" as done." if g.get("assume") else ""), "",
         "1. Open a search and click **Sum** on any listing, so the best ones come first.", "2. Scroll down until about 50 listings have loaded, then copy the whole page.", "3. Paste it over everything in the file named in the table, in `markets/`. Or paste it in the chat with the file name.", "",
         "| File | You wear now | Search | Up to | Most useful stats |", "|---|---|---|---|---|"]
    for o in out:
        extra = ("Solar Amulets only. " if o["solar"] else "") + "".join(f"At least {n['value']['min']}{'% movement speed' if n['id'] == MOVE else ' ' + next(k for k, v in ATTR.items() if v == n['id'])}. " for n in o["need"])
        D.append(f"| `{o['f']}.txt` | {o['have']} | [{o['title']}]({o['url']}) | {str(o['limit']) + ' Exalted' if o['limit'] else 'any price'} | {extra}{', '.join(o['best'][:4])} |")
    D += ["", "If a search shows almost nothing, lower the minimum Sum on the search form. Sum only helps to sort the page. `./minmax market` does the real ranking."]
    o = paths.home() / "trade-searches.md"; o.write_text("\n".join(D) + "\n"); print(f"wrote {paths.shown(o)}")
