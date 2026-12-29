#!/usr/bin/env python3
"""PoE 2 min-max tool. Every score comes from Path of Building's own calculator.
Run `./minmax help` for the commands. Assumptions live in profile.toml."""
import argparse, base64, collections, hashlib, json, math, os, queue, re, sqlite3, subprocess, sys, threading, time, tomllib, zlib
from pathlib import Path

import paths
from paths import ROOT, ENGINE, POB, LUAJIT, CACHE

sys.modules.setdefault("minmax", sys.modules[__name__])   # so the other modules share this one instead of loading a second copy
for _s in (sys.stdout, sys.stderr): _s.reconfigure(encoding="utf-8", errors="replace")
sha = lambda *a: hashlib.sha256("\0".join(x if isinstance(x, str) else json.dumps(x, sort_keys=True) for x in a).encode()).hexdigest()
ATTRS = ("Str", "Dex", "Int")


def die(msg):
    raise SystemExit("error: " + str(msg))


def engine_id():
    head = (POB / ".git/HEAD").read_text().strip()
    if head.startswith("ref: "):
        ref = POB / ".git" / head[5:]
        head = ref.read_text().strip() if ref.exists() else (POB / ".git/packed-refs").read_text()
    return sha(head, *(p.read_text("utf-8") for p in sorted(ENGINE.glob("*.lua"))))


# ---------------------------------------------------------------- cache
class Cache:
    """Remembers every PoB answer. The key covers the PoB version, build, assumptions and question."""

    def __init__(self):
        CACHE.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(CACHE / "results.sqlite", check_same_thread=False)
        self.db.execute("create table if not exists r(k text primary key, v text)")
        self.lock, self.hits, self.misses, self.off = threading.Lock(), 0, 0, False

    def get(self, k):
        if self.off:
            return None
        with self.lock:
            row = self.db.execute("select v from r where k=?", (k,)).fetchone()
            self.hits += row is not None
            return json.loads(row[0]) if row else None

    def put(self, items):
        with self.lock:
            self.misses += len(items)
            self.db.executemany("insert or replace into r values(?,?)", [(k, json.dumps(v)) for k, v in items])
            self.db.commit()


# ---------------------------------------------------------------- PoB processes
class Worker:
    def __init__(self, i):
        env = dict(os.environ, MINMAX_ENGINE=str(ENGINE),
                   LUA_PATH=f"{ENGINE}/?.lua;../runtime/lua/?.lua;../runtime/lua/?/init.lua;./?.lua;;")
        env.pop("CI", None)
        self.log = open(CACHE / f"worker{i}.log", "w", encoding="utf-8")
        # PoB outgrows LuaJIT's default compiler cache and keeps recompiling. A bigger one is about 5 times faster.
        self.p = subprocess.Popen([str(LUAJIT), "-Omaxmcode=65536,maxtrace=10000,maxrecord=8000,sizemcode=1024", str(ENGINE / "worker.lua")], cwd=POB / "src", env=env, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=self.log, text=True, encoding="utf-8")
        self.ready = False

    def call(self, op, **kw):
        if not self.ready:
            if not self.p.stdout.readline():
                raise RuntimeError(f"PoB did not start, see {self.log.name}")
            self.ready = True
        self.p.stdin.write(json.dumps(dict(op=op, **kw)) + "\n")
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        if not line:
            raise RuntimeError(f"PoB stopped, see {self.log.name}")
        r = json.loads(line)
        if "error" in r:
            raise RuntimeError(r["error"])
        return r["ok"]


class Pool:
    def __init__(self, n):
        self.n, self.w = n, []

    def run(self, jobs):
        """jobs: list of (context or None, op, kwargs). Returns answers in order."""
        if not jobs:
            return []
        while len(self.w) < min(self.n, len(jobs)):
            self.w.append(Worker(len(self.w)))
        res, errs, todo = [None] * len(jobs), [], collections.deque(enumerate(jobs))
        lock = threading.Lock()

        def loop(w):
            last = core = base = None
            while not errs:
                with lock:
                    if not todo:
                        return
                    # stay on the build that is already loaded when possible
                    like = lambda k, v: next((x for x in todo if x[1][0] is not None and getattr(x[1][0], k) == v), None)
                    pick = like("key", last) or like("core", core) or like("base", base) or todo[0]
                    todo.remove(pick)
                i, (ctx, op, kw) = pick
                try:
                    if ctx is not None:
                        w.call("setup", **ctx.payload); last, core, base = ctx.key, ctx.core, ctx.base
                    res[i] = w.call(op, **kw)
                    if op == "export":
                        last = core = base = None
                except Exception as e:
                    errs.append(e)
        ts = [threading.Thread(target=loop, args=(w,)) for w in self.w[:len(jobs)]]
        [t.start() for t in ts]; [t.join() for t in ts]
        if errs:
            die(errs[0])
        return res

    def close(self):
        for w in self.w:
            w.p.stdin.close()
        for w in self.w:
            w.p.wait(); w.log.close()
        self.w = []


class Context:
    """One build under one set of fight conditions, gem changes and gear."""

    def __init__(self, xml, config, changes, items, plain=False):
        self.key = sha(xml, config, changes, items, plain)
        # Same build, fight and gear slots: PoB can swap the items without loading everything again
        self.base = sha(xml, config, changes, sorted(items), plain)
        # Same build and gear, another fight: PoB only has to read the fight conditions again
        self.core = sha(xml, changes, items, plain)
        self.payload = dict(key=self.key, base=self.base, core=self.core, xml=xml, config=config, changes=changes, items=items, plain=plain)   # plain: only what the PoB app itself can read


class Tool:
    def __init__(self, a):
        self.cache, self.pool, self.engine = Cache(), Pool(a.workers), engine_id()
        self.cache.off = a.no_cache
        self.t0 = time.time()

    def ask(self, ctx, op, **kw):
        k = sha(self.engine, ctx.key if ctx else "", op, kw)
        v = self.cache.get(k)
        if v is None:
            v = self.pool.run([(ctx, op, kw)])[0]
            self.cache.put([(k, v)])
        return v

    def ask_many(self, jobs):
        keys = [sha(self.engine, c.key if c else "", op, kw) for c, op, kw in jobs]
        res = [self.cache.get(k) for k in keys]
        miss = [i for i, r in enumerate(res) if r is None]
        got = self.pool.run([jobs[i] for i in miss])
        self.cache.put([(keys[i], g) for i, g in zip(miss, got)])
        for i, g in zip(miss, got):
            res[i] = g
        return res

    def score(self, asks, chunk=10, op="score", field="trees", extra=None):
        """asks: list of (context, item, skill, want stats). Each answer is cached on its own, and misses are batched."""
        extra = extra or {}
        keys = [sha(self.engine, c.key, op, extra, x, sk, str(st)) for c, x, sk, st in asks]
        res = [self.cache.get(k) for k in keys]
        by, uniq = collections.defaultdict(list), set()
        for i, r in enumerate(res):
            if r is None and keys[i] not in uniq:
                uniq.add(keys[i])
                c, _, sk, st = asks[i]
                by[(c.key, json.dumps(sk), st)].append(i)
        jobs, idx = [], []
        for ids in by.values():
            c, _, sk, st = asks[ids[0]]
            for j in range(0, len(ids), chunk):
                part = ids[j:j + chunk]
                jobs.append((c, op, {field: [asks[i][1] for i in part], "skill": sk, "stats": st, **extra})); idx.append(part)
        new = {keys[i]: x for part, r in zip(idx, self.pool.run(jobs)) for i, x in zip(part, r)}
        self.cache.put(list(new.items()))
        return [new[k] if r is None else r for k, r in zip(keys, res)]

    def close(self): self.pool.close(); self.cache.db.close()

    def footer(self):
        n = self.cache.hits + self.cache.misses
        print(f"\n{time.time() - self.t0:.1f}s, {self.cache.misses} new PoB answers, {self.cache.hits} of {n} from cache")


# ---------------------------------------------------------------- profile
# damage = hits only. all damage = also ignite, poison, bleed, other damage over time, and minions. stun = heavy stun buildup
FIELD = {"damage": "dps", "all damage": "all", "stun": "stun"}


class Profile:
    def __init__(self, path):
        try:
            p = tomllib.loads(Path(path).read_text())
        except FileNotFoundError:
            die(f"no profile at {path}")
        except tomllib.TOMLDecodeError as e:
            die(f"{path} has a mistake: {e}")
        if not p.get("goals"): die(f"{path} has no goals. Set them with ./minmax goals --boss SKILL --pack SKILL")
        self.p = p
        self.xml = ""
        self.fight, self.changes, self.items = p.get("fight", {}), {k: dict(v) for k, v in p.get("changes", {}).items()}, p.get("items", {})
        self.goals = {}
        for k, v in p["goals"].items():
            if v.get("measure", "damage") not in FIELD:
                die(f"goals.{k}.measure must be one of: {', '.join(FIELD)}")
            self.goals[k] = dict(skill=dict(gem=v["gem"], parts=v.get("parts", [{}])), field=FIELD[v.get("measure", "damage")],
                                 w=float(v.get("weight", 0)), floor=v.get("floor"), fight=v.get("fight", {}))
        tot = sum(g["w"] for g in self.goals.values()) or die("every goal has weight 0")
        for g in self.goals.values():
            g["w"] /= tot
        self.sets = {g["skill"]["gem"]: self.changes.get(g["skill"]["gem"], {}).get("weapon_set", 1) for g in self.goals.values()}
        # Stats such as life are read once per weapon set
        self.stat_goal = {}
        for k, g in self.goals.items():
            self.stat_goal.setdefault(self.sets[g["skill"]["gem"]], k)
        self.tune, self.floors, self.tree = p.get("tuning", {}), p.get("floors", {}), p.get("tree", {})

    def weapon_sets(self, xml):
        return {k: {"weapon_set": v["weapon_set"]} for k, v in self.changes.items() if "weapon_set" in v and not v.get("add") and f'nameSpec="{k}"' in xml[slice(*active(xml, "Skill"))].replace("&apos;", "'")}

    def asks(self, item, changes=True, config=None, xml=None, items=None):
        """The PoB questions that score one tree."""
        out = []
        # changes=False: the build as it is. PoB imports don't say which weapon set a skill uses, so that is still filled in
        plain = self.weapon_sets(xml or self.xml)
        for k, g in self.goals.items():
            c = Context(xml or self.xml, {**self.fight, **g["fight"], **(config or {})}, self.changes if changes else plain, items or (self.items if changes else {}))
            out.append((c, item, g["skill"], k in self.stat_goal.values()))
        return out

    def read(self, answers):
        m = dict(goal={}, stats={})
        for (k, g), a in zip(self.goals.items(), answers):
            if "error" in a: m["error"] = a["error"]; continue
            m["goal"][k] = a[g["field"]]
            for s, sk in self.stat_goal.items():
                if sk == k: m["stats"][s] = a
        return m

    def score(self, tool, reqs, **kw):
        """reqs: list of dicts of arguments for asks()"""
        L = [self.asks(**r) for r in reqs]; n = len(self.goals)
        got = tool.score([x for a in L for x in a], **kw)
        return [self.read(got[i * n:i * n + n]) for i in range(len(L))]

    def wear(self, tool, sets):
        """Scores sets of gear, each {slot: item text}, on the build as it is. Much faster than loading every item, with the same numbers."""
        asks = self.asks(None); n = len(asks); got = tool.score([(c, w, sk, st) for w in sets for c, _, sk, st in asks], op="score_sets", field="sets")
        return [self.read(got[i * n:i * n + n]) for i in range(len(sets))]

    def only(self, goal):
        if goal not in self.goals: die(f"no goal '{goal}', only {', '.join(self.goals)}")
        for k, g in self.goals.items(): g["w"] = float(k == goal)

    def worth(self, m, base, sets=(1, 2)):  # in log-percent, weighted over goals
        return sum(g["w"] * 100 * math.log(max(m["goal"][k], 1e-9) / max(base["goal"][k], 1e-9)) for k, g in self.goals.items() if g["w"] and self.sets[g["skill"]["gem"]] in sets)

    def sockets(self, gem, now):
        """How many supports a skill can hold. Exports only list the filled sockets, and every skill gem starts with two."""
        return max(len(now), self.p.get("supports", {}).get("sockets", {}).get(gem, 2))

    def limits(self, now, s=None):
        """Hard limits as {stat: minimum}. "current" means no lower than the build has now, in weapon set s or in the worse one."""
        st = now["stats"][s] if s in now["stats"] else {k: min(x.get(k, 0) for x in now["stats"].values()) for k in next(iter(now["stats"].values()))}
        for k in self.floors:
            if k not in st: die(f"[floors] in profile.toml names '{k}', which isn't a stat. There are: {', '.join(sorted(st))}")
        return {k: st[k] if v == "current" else float(v) for k, v in self.floors.items()}

    def broken(self, m, now, slack=0.005):
        L = []
        for k, g in self.goals.items():
            f = now["goal"][k] if g["floor"] == "current" else g["floor"]
            if f and m["goal"][k] < f * (1 - slack): L.append((f"{k} {m['goal'][k]:,.1f}, limit {f:,.1f}", 100 * (1 - m["goal"][k] / f)))
        for s, st in m["stats"].items():
            tag = f" (weapon set {s})" if len(m["stats"]) > 1 else ""
            for k, v in self.limits(now, s).items():
                if st[k] < v - abs(v) * slack: L.append((f"{k} {st[k]:.0f}{tag}, limit {v:.0f}", 100 * (v - st[k]) / max(abs(v), 1)))
            for a in ATTRS:
                if st[a] < st["Req" + a]: L.append((f"{a} {st[a]:.0f}{tag}, needs {st['Req' + a]:.0f}", st["Req" + a] - st[a]))
            if st["SpiritUnreserved"] < 0: L.append((f"Spirit short by {-st['SpiritUnreserved']:.0f}{tag}", -st["SpiritUnreserved"]))
        return L


ehp = lambda m: min(s["TotalEHP"] for s in m["stats"].values())


def gain(a, b):
    return f"{a / b:.2f}x" if b else "-"


def table(rows, base, pr):
    """rows: list of (label, numbers)"""
    head = [""] + list(pr.goals) + ["EHP"]
    body = [[n] + [f"{m['goal'][k]:,.0f} {gain(m['goal'][k], base['goal'][k])}" if m["goal"][k] >= 100 else f"{m['goal'][k]:,.1f} {gain(m['goal'][k], base['goal'][k])}" for k in pr.goals]
            + [f"{ehp(m):,.0f} {gain(ehp(m), ehp(base))}"] for n, m in rows]
    w = [max(len(r[i]) for r in [head] + body) for i in range(len(head))]
    for r in [head] + body: print("  " + r[0].ljust(w[0]) + "  " + "  ".join(x.rjust(y) for x, y in zip(r[1:], w[1:])))


# ---------------------------------------------------------------- tree search
class Plan:
    """A tree: which passives, which weapon set each belongs to (0 = both), and attribute choices."""

    jewel = None   # stat lines counted in every empty jewel socket the tree takes

    def __init__(self, mode, attrs):
        self.mode, self.attrs = mode, attrs

    def spec(self):
        by = lambda k: sorted(i for i, m in self.mode.items() if m == k)
        return dict(nodes=sorted(self.mode), set1=by(1), set2=by(2), attrs={str(i): self.attrs[i] for i in sorted(self.attrs) if i in self.mode}, **({"jewel": self.jewel} if self.jewel else {}))

    def but(self, **kw):
        m = dict(self.mode); a = dict(self.attrs)
        for i in kw.get("drop", ()): m.pop(i, None); a.pop(i, None)
        m.update(kw.get("put", {})); a.update(kw.get("attrs", {}))
        return Plan(m, a)


class Tree:
    extra = 0   # passive points on top of the ones you have

    def __init__(self, tool, pr):
        self.t, self.pr = tool, pr
        g = tool.ask(pr.asks(None)[0][0], "graph", reach=pr.tree.get("reach", 8))
        self.start, self.N = g["start"], {n["id"]: n for n in g["nodes"] if n["links"]}
        self.adj = {i: set() for i in self.N}
        for i, n in self.N.items():
            for j in n["links"]:
                if j in self.N: self.adj[i].add(j); self.adj[j].add(i)
        self.mine = {i: n["set"] for i, n in self.N.items() if n["movable"]}
        self.per_set = min(sum(m == 1 for m in self.mine.values()), sum(m == 2 for m in self.mine.values()))
        if sum(m == 1 for m in self.mine.values()) != sum(m == 2 for m in self.mine.values()):
            print("note: your two weapon sets hold different numbers of passives, so some weapon set points may be unspent", file=sys.stderr)
        self.attr_now = {i: ("Strength", "Dexterity", "Intelligence").index(self.N[i]["name"]) + 1 for i in self.mine if self.N[i]["attr"]}
        byname = collections.defaultdict(set)
        for i, n in self.N.items(): byname[n["name"].lower()].add(i)
        def ids(names):
            out = set()
            for x in names:
                if str(x).isdigit() and int(x) in self.N: out.add(int(x))
                elif str(x).lower() in byname: out |= byname[str(x).lower()]
                else: die(f"profile names a passive that is not nearby: {x}")
            return out
        self.keep, self.avoid = ids(pr.tree.get("keep", [])) & set(self.mine), ids(pr.tree.get("avoid", []))
        self.fixed = {i for i in self.mine if self.N[i]["type"] == "Socket" or self.N[i]["fixed"]}
        self.home = Plan(self.mine, self.attr_now)
        self.now = pr.score(tool, [dict(item={}, changes=False)])[0]   # exactly as imported
        self.base = self.pob([self.home])[0]                            # with gem and gear changes

    def pob(self, plans, fast=False):
        return self.pr.score(self.t, [dict(item=p.spec()) for p in plans], chunk=25 if fast else 8, extra=dict(fast=True) if fast else {})

    def moved(self, plan):
        """Points to refund: passives dropped, or moved to another weapon set."""
        return sum(plan.mode.get(i) != m for i, m in self.mine.items())

    def total(self, m, moved=0):
        """The number being maximised, in log-percent. Built only from PoB outputs and profile weights."""
        t = self.pr.tune
        return self.pr.worth(m, self.now) + t.get("ehp_weight", 0.25) * 100 * math.log(ehp(m) / ehp(self.now)) - 5 * sum(x for _, x in self.pr.broken(m, self.now)) - t.get("move_cost", 0.3) * moved

    def fit_attrs(self, mode, have, req):
        """Set attribute passives to cover gem and gear requirements with the fewest changes."""
        at = {i: self.attr_now.get(i) for i in mode if self.N[i]["attr"]}
        tot = [have[k] + 5 * sum(v == k + 1 for v in at.values()) for k in range(3)]
        for i in sorted(i for i in at if at[i] is None):
            k = max(range(3), key=lambda k: (max(0, req[k] - tot[k]), k == self.best_attr))
            at[i] = k + 1; tot[k] += 5
        for _ in range(len(at)):
            k = max(range(3), key=lambda k: req[k] - tot[k])
            if tot[k] >= req[k]: break
            src = sorted((i for i in at if tot[at[i] - 1] - 5 >= req[at[i] - 1]), key=lambda i: (-(tot[at[i] - 1] - req[at[i] - 1]), i))
            if not src: break
            tot[at[src[0]] - 1] -= 5; tot[k] += 5; at[src[0]] = k + 1
        return at

    def effects(self, plan, among):
        """What PoB says each single passive is worth around this tree, if both weapon sets had it."""
        rep, plans = {}, [plan]
        def key(i):
            n = self.N[i]; return (plan.mode.get(i, -1), n["attr"], n["type"], n["sd"] or i)
        for i in among:
            k = key(i)
            if k in rep or self.N[i]["attr"] or i == self.start: continue
            with_ = without = 0
            if i in plan.mode:
                plans.append(plan.but(drop=[i])); without = len(plans) - 1
                if plan.mode[i]: plans.append(plan.but(put={i: 0})); with_ = len(plans) - 1
            else:
                plans.append(plan.but(put={i: 0})); with_ = len(plans) - 1
            rep[k] = (with_, without)
        r = self.pob(plans, fast=True); out = {}
        for i in among:
            if key(i) not in rep: out[i] = dict(v1=0, v2=0, ehp=0, d=[0, 0, 0], goals={}); continue
            a, b = (r[j] for j in rep[key(i)]); s = min(a["stats"])
            out[i] = dict(v1=self.pr.worth(a, b, (1,)), v2=self.pr.worth(a, b, (2,)), ehp=100 * math.log(a["stats"][s]["TotalEHP"] / b["stats"][s]["TotalEHP"]),
                          d=[a["stats"][s][x] - b["stats"][s][x] for x in ATTRS],
                          goals={g: 100 * (a["goal"][g] / b["goal"][g] - 1) if b["goal"][g] else 0 for g in a["goal"]})
        return out, r[0]

    def last_ones(self, plan):
        """Passives that look worthless one at a time but not all at once, such as your only sources of Rage."""
        by = collections.defaultdict(set)
        for i in plan.mode:
            for line in self.N[i]["sd"].split(" / "):
                if line: by[re.sub(r"[\d.]+", "#", line)].add(i)
        groups = [sorted(g) for g in by.values() if len(g) > 1]
        r = self.pob([plan] + [plan.but(drop=g) for g in groups] + [plan.but(drop=g[1:]) for g in groups]); n = len(groups)
        out = []
        for k, g in enumerate(groups):
            none, one = r[1 + k], r[1 + n + k]
            jump, step = self.pr.worth(one, none), self.pr.worth(r[0], one) / (len(g) - 1)
            if jump > step + 3: out.append(dict(ids=g, loss=jump - step))
        return out

    def optimise(self, max_moves, start=None, quiet=False):
        """One climb can get stuck on a good tree that is not the best one. So climb from several places: your tree,
        then trees made for lopsided versions of your goals. Climb again from each with the real goals, and keep the best."""
        n = self.pr.tune.get("starts", 1)
        ends = [self.climb(max_moves, start, quiet)]
        real = {k: g["w"] for k, g in self.pr.goals.items()}
        for k in sorted((k for k in real if real[k]), key=lambda k: real[k])[:n - 1] if sum(w > 0 for w in real.values()) > 1 else []:
            if not quiet: print(f"  another start, from a tree that favours {k}", file=sys.stderr, flush=True)
            self.reweigh({g: w * (4 if g == k else 1) for g, w in real.items()})
            try: other = self.climb(max_moves, None, quiet)
            finally: self.reweigh(real)
            ends.append(self.climb(max_moves, other, quiet))
        self.ends = [p.score for p in ends]
        return max(ends, key=lambda p: p.score)

    def reweigh(self, w):
        tot = sum(w.values())
        for k, g in self.pr.goals.items(): g["w"] = w[k] / tot
        if hasattr(self, "best_attr"): del self.best_attr  # everything measured with the old weights is measured again, mostly from cache

    def climb(self, max_moves, start=None, quiet=False):
        pr, tn = self.pr, self.pr.tune
        plan = start or self.home; best_m = self.pob([plan])[0]; best = self.total(best_m, self.moved(plan))
        up = tn.get("ehp_weight", .25)
        if not hasattr(self, "best_attr"):
            a_id = min(self.attr_now, default=None); self.best_attr, self.attr_val = 0, 0
            if a_id:
                r = self.pob([self.home.but(attrs={a_id: k}) for k in (1, 2, 3)] + [self.home.but(drop=[a_id])])
                v = [pr.worth(x, r[3]) + up * 100 * math.log(ehp(x) / ehp(r[3])) for x in r[:3]]
                self.best_attr = max(range(3), key=lambda k: v[k]); self.attr_val = max(0, max(v))
            self.first, _ = self.effects(self.home, sorted(self.N))
            big = sorted(self.N, key=lambda i: -max(self.first[i]["v1"], self.first[i]["v2"], .3 * self.first[i]["ehp"]))
            self.groups = self.last_ones(self.home)
            self.near = set(big[:tn.get("rescan", 160)])
        plan = Plan(dict(plan.mode), dict(plan.attrs))
        eff, m0 = (self.first, self.base) if plan.mode == self.home.mode and plan.attrs == self.home.attrs else (None, None)
        # The estimate is only good near the tree it was measured on. When a round fails to improve on it,
        # look closer to the current tree instead. When it succeeds, measure again from the new tree.
        step, rnd = tn.get("step", 24), -1
        while step >= 3 and rnd < tn.get("rounds", 14):
            rnd += 1
            if eff is None:
                got, m0 = self.effects(plan, sorted(self.near | set(plan.mode)))
                eff = {**self.first, **got}
            stats = m0["stats"]; n_attr = [sum(v == k + 1 for i, v in plan.attrs.items() if i in plan.mode) for k in range(3)]
            fixed = [min(st[a] - sum(eff[i]["d"][k] for i, md in plan.mode.items() if md in (0, s)) for s, st in stats.items()) - 5 * n_attr[k] for k, a in enumerate(ATTRS)]
            req = [max(st["Req" + a] for st in stats.values()) for a in ATTRS]
            lim = pr.limits(self.now).get("TotalEHP", 0)
            nodes = [dict(id=i, links=sorted(self.adj[i]), v1=eff[i]["v1"], v2=eff[i]["v2"], ehp=eff[i]["ehp"], attr=self.N[i]["attr"], str=eff[i]["d"][0], dex=eff[i]["d"][1], int=eff[i]["d"][2],
                          was=self.mine.get(i, -1), can=i not in self.avoid and i != self.start and (self.N[i]["type"] != "Socket" or bool(Plan.jewel)) and (self.N[i]["type"] != "Keystone" or pr.tree.get("keystones", False)))
                     for i in sorted(self.N)]
            ask = dict(nodes=nodes, groups=self.groups, start=self.start, forced=sorted(self.fixed | self.keep), init=sorted(plan.mode), budget=len(self.mine) + self.extra, per_set=self.per_set, ehp_up=up,
                       ehp_floor=100 * math.log(lim / ehp(self.now)) if lim > 0 else -1e3, ehp_now=[sum(eff[i]["ehp"] for i, md in plan.mode.items() if md in (0, s)) - 100 * math.log(m0["stats"].get(s, m0["stats"][min(m0["stats"])])["TotalEHP"] / ehp(self.now)) for s in (1, 2)],
                       max_moves=max_moves, move_cost=tn.get("move_cost", .3), step=step, need=req, base_attrs=fixed, attr_value=self.attr_val,
                       iters=tn.get("iterations", 12000), keep=25)
            props = self.t.ask_many([(None, "search", dict(ask, seed=k + 1 + 100 * rnd + tn.get('seed', 0), hold=k % 2 == 0, retype=(3, .6)[k % 4 > 1])) for k in range(tn.get("seeds", 8))])
            cand = {}
            for t in sorted((t for p in props for t in p["trees"]), key=lambda t: -t["s"]):
                cand.setdefault(tuple(t["nodes"]), t)
            plans = []
            picked = []
            for ids, t in cand.items():  # near copies of one tree would waste PoB time
                if len(picked) < tn.get("proposals", 32) and all(len(set(ids) ^ o) > step // 4 for o in picked):
                    picked.append(set(ids))
                else: continue
                mode = {i: 0 for i in t["nodes"]}; mode.update({i: 1 for i in t["set1"]}); mode.update({i: 2 for i in t["set2"]})
                have = [fixed[k] + sum(eff[i]["d"][k] for i, md in mode.items() if md == 0) for k in range(3)]
                plans.append(Plan(mode, self.fit_attrs(mode, have, req)))
            old = best
            for p, m in zip(plans, self.pob(plans)):
                mv = self.moved(p); z = self.total(m, mv)
                if z > best + 1e-6 and mv <= max_moves and self.legal(p): best, plan, best_m = z, p, m
            if not quiet: print(f"  up to {max_moves}: round {rnd + 1}, {len(plans)} trees within {ask['step']} swaps scored in PoB, score {best:.1f}", file=sys.stderr, flush=True)
            if best - old < 0.2: step //= 2
            if best > old: eff = None
        plan.m, plan.score = best_m, best
        return plan

    def legal(self, p):
        """Checked apart from the search: right number of points, and each weapon set's tree joins up on its own."""
        if len(p.mode) != len(self.mine) + self.extra or any(sum(m == s for m in p.mode.values()) != self.per_set for s in (1, 2)): return False
        if any(m and self.N[i]["attr"] for i, m in p.mode.items() if self.mine.get(i) != m): return False
        for s in (0, 1, 2):
            want = {i for i, m in p.mode.items() if m in (0, s)}; seen, q = {self.start}, [self.start]
            while q:
                for y in self.adj[q.pop()]:
                    if y in want and y not in seen: seen.add(y); q.append(y)
            if not want <= seen: return False
        return True


def encode(xml):
    return base64.urlsafe_b64encode(zlib.compress(xml.encode(), 9)).decode()


def active(xml, kind):
    """The set PoB uses, as (start, end) in the text. kind: Skill or Item. A build can hold several, such as one per level range."""
    top = re.search(rf"<{kind}s\b[^>]*>", xml)
    if not top: return 0, 0
    n = re.search(rf'active{kind}Set="(\d+)"', top[0]); L = [m for m in re.finditer(rf"<{kind}Set\b[^>]*?(?:/>|>.*?</{kind}Set>)", xml, re.S)]
    m = next((m for m in L if n and re.match(rf'<{kind}Set\b[^>]*?\bid="{n[1]}"', m[0])), L[0] if L else None)
    return m.span() if m else (top.start(), (xml.find(f"</{kind}s>") + 1 or len(xml) + 1) - 1)


def worn_items(xml):
    """{slot: item text} of the item set in use."""
    tag = lambda t, k: (m[1] if (m := re.search(rf'\b{k}="([^"]*)"', t)) else ""); a, b = active(xml, "Item")
    raw = {tag(h, "id"): body for h, body in re.findall(r"<Item\b([^>]*[^/])>(.*?)</Item>", xml, re.S)}
    return {tag(h, "name"): raw[tag(h, "itemId")] for h in re.findall(r"<Slot\b([^>]*)>", xml[a:b]) if tag(h, "itemId") in raw and tag(h, "name")}


def read_build(x):
    """PoB XML from a code, or from a file that holds a code or the XML."""
    raw = Path(x).read_text("utf-8") if len(x) < 400 and Path(x).is_file() else x
    if "pobb.in/" in raw or "poe.ninja/" in raw: die("that is a link. Open it, copy the Path of Building code itself, and paste that")
    if not raw.lstrip("\ufeff \r\n\t").startswith("<"): return decode(raw)
    if "<PathOfBuilding2" not in raw: die("that is a Path of Exile 1 build. This tool is for Path of Exile 2" if "<PathOfBuilding" in raw else "that file isn't a Path of Building 2 build. In PoB use Import/Export, Generate, and copy the whole code")
    if "</PathOfBuilding2>" not in raw: die("that build is cut off at the end. Copy or save it again, all of it")
    return raw


def decode(code):
    code = "".join(code.split())
    try:
        z = zlib.decompressobj(); x = z.decompress(base64.b64decode(code.replace("-", "+").replace("_", "/") + "=" * (-len(code) % 4)), 50_000_000).decode()   # a real build is far below 50 MB
        if not z.eof: raise ValueError
    except Exception:
        die("that is not a PoB code. In PoB use Import/Export, Generate, and copy the whole code")
    if "<PathOfBuilding2" not in x:
        die("that code is not a Path of Building 2 build")
    return x


# ---------------------------------------------------------------- commands
def cmd_show(a, t, pr):
    i = t.ask(Context(pr.xml, {}, {}, {}), "info")
    print(f"level {i['level']} {i['ascendancy'] if i['ascendancy'] not in (None, '', 'None') else i['class']}")
    for g in i["groups"]:
        print(f"  {g['gem']} {g['level']}" + (f" q{g['quality']}" if g["quality"] else "") + (": " + ", ".join(g["supports"]) if g["supports"] else ""))
    now, new = pr.score(t, [dict(item={}, changes=False), dict(item={})])
    print("\nWith the assumptions in the profile, compared with now (stun goals are % of a heavy stun):")
    table([("now", now), ("with [changes] and [items]", new)], now, pr)
    for x, _ in pr.broken(new, now): print("  PROBLEM:", x)


def cmd_compare(a, t, pr):
    """Score finished builds as they are, with the profile's goals and fight but none of its [changes] or [items]."""
    import start
    def checked(b): x = read_build(b); start.check(x); return x
    now = pr.score(t, [dict(item={}, changes=False)])[0]; rows = [("now", now)]
    for b in a.builds:
        rows.append((Path(b).stem[:30] if len(b) < 400 else "pasted code", pr.score(t, [dict(item={}, changes=False, xml=checked(b))])[0]))
    table(rows, now, pr); print()
    for n, m in rows[1:]:
        s = pr.worth(m, now) + pr.tune.get("ehp_weight", .25) * 100 * math.log(ehp(m) / ehp(now))
        print(f"  {n}: score {s:.1f}, limits " + ("all met" if not pr.broken(m, now) else "BROKEN: " + "; ".join(x for x, _ in pr.broken(m, now))))


SURV = (("fire res", "FireResist", 1), ("cold res", "ColdResist", 1), ("lightning res", "LightningResist", 1), ("chaos res", "ChaosResist", 1), ("life", "Life", 0), ("energy shield", "EnergyShield", 0),
        ("life regen", "LifeRegenRecovery", 0), ("mana regen", "ManaRegenRecovery", 0))
SPEED = "EffectiveMovementSpeedMod"
low = lambda m, k: min(s[k] for s in m["stats"].values())  # the worse of the two weapon sets


def cmd_searches(a, t, pr):
    import character, searches
    character.assume(t, pr); searches.command(a, t, pr)


def cmd_tree(a, t, pr):
    if a.only: pr.only(a.only)
    if a.starts: pr.tune["starts"] = a.starts
    if a.jewel: Plan.jewel = [x.strip() for x in a.jewel.split(";") if x.strip()]; pr.tree["reach"] = 12
    tr = Tree(t, pr); tr.extra = a.points or 0
    if a.hold: tr.fixed = set(tr.mine)
    caps = [int(x) for x in a.moves.split(",")] if a.moves else pr.tree.get("moves", [10, 20, 99])
    print(f"{len(tr.mine)} passives, {tr.per_set} in each weapon set. Goals: " + ", ".join(f"{k} {g['w']:.0%}" for k, g in pr.goals.items() if g["w"]))
    rows, p, plans = [("now", tr.now), ("+ gem and gear changes", tr.base)], None, []
    for c in caps:
        p = tr.optimise(c, p, a.quiet); plans.append(p)
        rows.append((f"+ {tr.moved(p)} points moved", p.m))
    print(); table(rows, tr.now, pr)
    tree_report(t, pr, tr, p, a.only)


def tree_report(t, pr, tr, p, tag=None):
    """What to refund and take, and whether to trust it."""
    out = lambda i, m: {0: "", 1: " set 1", 2: " set 2"}[m]
    name = lambda i, m: f"{tr.N[i]['name']} ({'notable' if tr.N[i]['type'] == 'Notable' else tr.N[i]['type'].lower() if tr.N[i]['type'] != 'Normal' else 'small'}, {i}){out(i, m)}"
    rem = {i: m for i, m in tr.mine.items() if p.mode.get(i) != m}; add = {i: m for i, m in p.mode.items() if tr.mine.get(i) != m}
    after, _ = tr.effects(p, sorted(set(tr.mine) | set(p.mode)))
    def lines(ids, eff, sign):
        for i in sorted(ids, key=lambda i: (tr.N[i]["type"] != "Notable", -abs(eff[i]["v1"] + eff[i]["v2"]), i)):
            n, e = tr.N[i], eff[i]
            big = [f"{g} {sign * v:+.1f}%" for g, v in e["goals"].items() if abs(v) >= .1 and ids[i] in (0, pr.sets[pr.goals[g]["skill"]["gem"]])] + ([f"EHP {sign * e['ehp']:+.1f}%"] if abs(e["ehp"]) >= .1 else [])
            print(f"  {name(i, ids[i]):<52} {'attribute' if n['attr'] else ', '.join(big) or '-'}")
    print(f"\nRefund {len(rem)} (what losing each one alone does):"); lines(rem, tr.first, -1)
    print(f"\nTake {len(add)} (what each one adds in the new tree):"); lines(add, after, 1)
    N3 = ("Strength", "Dexterity", "Intelligence")
    flips = {i: v for i, v in p.attrs.items() if i in p.mode and i in tr.attr_now and tr.attr_now[i] != v}
    if flips: print("\nSwitch attribute passives: " + ", ".join(f"{i} {N3[tr.attr_now[i] - 1]} to {N3[v - 1]}" for i, v in sorted(flips.items())))
    new_at = {i: v for i, v in p.attrs.items() if i in p.mode and i not in tr.attr_now}
    if new_at: print("New attribute passives: " + ", ".join(f"{i} {N3[v - 1]}" for i, v in sorted(new_at.items())))
    gone = [i for i in rem if i not in p.mode]
    blind = [i for i in gone if not tr.N[i]["attr"] and not any(abs(v) >= .05 for v in tr.first[i]["goals"].values()) and abs(tr.first[i]["ehp"]) < .05 and not any(tr.first[i]["d"])]
    if blind:
        print("\nGiven up, and your goals count these as worth nothing. Put any you want in tree.keep:")
        for i in sorted(blind, key=lambda i: (tr.N[i]["type"] != "Notable", i)): print(f"  {name(i, rem[i])}: {tr.N[i]['sd']}")
    # Trust checks: load the exported build from scratch and score it again
    ctx = pr.asks(None)[0][0]; keys = set(pr.fight) | {k for g in pr.goals.values() for k in g["fight"]}
    exp = t.ask(ctx, "export", tree=p.spec(), clear={k: 1 for k in sorted(keys)})
    held = [m for i, m in p.mode.items() if tr.N[i]["type"] == "Socket"] if Plan.jewel else []   # the exported build has the sockets but not the jewels
    fresh = pr.score(t, [dict(item={}, changes=False, xml=exp["xml"], config={"customMods": "\n".join(Plan.jewel * len(held))} if held else None)])[0]
    if any(held): print("\nA jewel sits in a weapon set socket, so the check below can't match exactly")
    off = max([abs(fresh["goal"][k] / p.m["goal"][k] - 1) for k in pr.goals if p.m["goal"][k]] + [abs(ehp(fresh) / ehp(p.m) - 1)])
    bad = pr.broken(p.m, tr.now)
    print(f"\nTrust checks\n  exported build loaded from scratch: numbers {'match' if off < .001 else 'DO NOT MATCH'} (largest gap {off * 100:.2f}%)")
    if len(getattr(tr, "ends", [])) > 1: print(f"  best score from each start: {', '.join(f'{x:.1f}' for x in tr.ends)} (far apart means a better tree may still be out there)")
    print("  limits:", "all met" if not bad else "BROKEN: " + "; ".join(x for x, _ in bad))
    s0 = next(iter(tr.now["stats"].values()))
    for s, st in p.m["stats"].items():
        diff = ", ".join(f"{k} {s0[k]:.0f} to {st[k]:.0f}" for k in ("Life", "EnergyShield", "LifeRegenRecovery", "ManaRegenRecovery", "Str", "Dex", "Int", "SpiritUnreserved") if round(s0[k]) != round(st[k]) and not (k == "SpiritUnreserved" and s != min(p.m["stats"])))
        if diff: print(f"  weapon set {s}: {diff}")
    ch = pr.p.get("checks", {})
    if ch:
        r = pr.score(t, [x for c in ch.values() for x in (dict(item={}, changes=False, config=c), dict(item=p.spec(), config=c))])
        print("  the same plan if the fight is not what I assumed (1x = your build now, in the same fight):")
        for k, n in enumerate(ch): print(f"    {n}: " + ", ".join(f"{g} {gain(r[2 * k + 1]['goal'][g], r[2 * k]['goal'][g])}" for g in pr.goals))
    o = paths.home() / "out" / f"tree{'-' + tag if tag else ''}.txt"; o.parent.mkdir(exist_ok=True); o.write_text(encode(exp["xml"]))
    print(f"\nPoB code: {paths.shown(o)}")


def cmd_supports(a, t, pr):
    import itertools
    ks = [k for k, g in pr.goals.items() if a.skill.lower() in (k, g["skill"]["gem"].lower())]
    if not ks: die(f"add {a.skill} to [goals] in profile.toml first")
    gem = pr.goals[ks[0]]["skill"]["gem"]; ks = [k for k, g in pr.goals.items() if g["skill"]["gem"] == gem]
    if not any(pr.goals[k]["w"] for k in ks):
        for k in ks: pr.goals[k]["w"] = 1
    asks = {k: pr.asks(None)[list(pr.goals).index(k)] for k in ks}; tot = sum(pr.goals[k]["w"] for k in ks)
    info = t.ask(asks[ks[0]][0], "supports", gem=gem); L = {x["name"]: x for x in info["supports"]}
    skip = set(pr.p.get("supports", {}).get("avoid", [])); maxt = a.tier or 99
    names = [n for n, x in L.items() if n not in skip and (x["tier"] or 0) <= maxt]
    def run(sets):
        r = iter(t.score([(asks[k][0], s, asks[k][2], True) for s in sets for k in ks], op="score_supports", field="sets", extra=dict(gem=gem))); out = []
        for s in sets:
            ms = [next(r) for _ in ks]
            if any("error" in m for m in ms): out.append(None); continue
            g = {k: m[pr.goals[k]["field"]] for k, m in zip(ks, ms)}
            out.append(dict(v=math.exp(sum(pr.goals[k]["w"] / tot * math.log(max(x, 1e-9)) for k, x in g.items())), goal=g, st=ms[0]))
        return out
    now, bare = run([info["now"], []])
    say = lambda x, b: ", ".join(f"{k} {gain(x['goal'][k], b['goal'][k])}" for k in ks)
    print(f"{gem} now: {', '.join(info['now']) or 'no supports'}\n\nBest single supports, compared with none:")
    one = sorted(((n, x) for n, x in zip(names, run([[n] for n in names])) if x), key=lambda x: -x[1]["v"])
    for n, x in one[:12]: print(f"  {n:<26} {L[n]['attr']}  {say(x, bare):<32} {L[n]['text'][:95]}")
    slots = a.slots or pr.sockets(gem, info["now"])
    fam = lambda c: all(not set(L[x]["family"]) & set(L[y]["family"]) for x, y in itertools.combinations(c, 2))
    pool = list(dict.fromkeys([n for n, x in one[:a.top] if x["v"] > bare["v"] * 1.005] + [n for n in info["now"] if n in L]))
    combos = [list(c) for c in itertools.combinations(sorted(pool), min(slots, len(pool))) if fam(c)]
    res = sorted(((c, x) for c, x in zip(combos, run(combos)) if x), key=lambda x: -x[1]["v"])
    def bad(x):
        st = x["st"]; return [f"{q} {st[q]:.0f}, needs {st['Req' + q]:.0f}" for q in ATTRS if st[q] < st["Req" + q]]
    print(f"\n{gem} is counted as having {slots} support sockets. If it has more, use --slots or supports.sockets in profile.toml.\nBest sets of {slots} against what you have now ({len(combos)} tried):")
    for c, x in res[:10]: print(f"  {say(x, now):<32} {', '.join(c)}" + (f"   needs more: {'; '.join(bad(x))}" if bad(x) else ""))


def notes():
    f = paths.LOOKUPS
    return f, json.loads(f.read_text()) if f.exists() else {}


def cmd_lookup(a, t, pr):
    """Offline facts: PoB's gem data first, then saved web lookups."""
    q = " ".join(a.name).lower(); gems = t.ask(None, "gems"); hit = [n for n in gems if n.lower() == q] or [n for n in gems if q in n.lower()]
    for n in sorted(hit)[:12]:
        g = gems[n]
        if len(hit) > 3: print(f"{n} ({'support' if g['support'] else 'skill'}, tier {g['min_level']})"); continue
        print(f"{n} ({'support' if g['support'] else 'skill'})\n  {g['text']}")
        if g["support"]: print(f"  tier {g['min_level']}")
        else:
            lv = g["min_level"] or 1; i = t.ask(Context(pr.xml, {}, {}, {}), "info")["level"]; top = max((k + 1 for k, c in enumerate(g["character_level"]) if c <= i), default=0)
            print(f"  lowest gem level {lv} (character level {g['character_level'][lv - 1]}). At level {i} you can use up to gem level {top}" + (" - too early for you" if top < lv else ""))
        if g.get("spirit"): print(f"  reserves {g['spirit']} Spirit")
    _, saved = notes(); found = {k: v for k, v in saved.items() if q in k.lower()}
    for k, v in found.items(): print(f"saved: {k}: {v['fact']}\n  {v['source']}, {v['date']}")
    if not hit and not found: print("nothing saved. After looking it up: ./minmax note \"name\" \"fact\" \"source\"")


def cmd_note(a, t, pr):
    f, d = notes(); d[a.name] = dict(fact=a.fact, source=a.source, date=time.strftime("%Y-%m-%d")); f.write_text(json.dumps(d, indent=1, sort_keys=True)); print("saved")


def cmd_test(a, t, pr):
    """Is the engine still telling the truth? Compares with numbers PoB itself saved in the build."""
    f = paths.home() / "as-exported.xml"   # untouched, so its saved numbers still fit
    pr.xml = (f if f.exists() else paths.home() / "build.xml").read_text()
    want = {k: float(v) for k, v in re.findall(r'<PlayerStat stat="(TotalDPS|TotalEHP|Life|EnergyShield|Str)" value="([-\d.]+)"', pr.xml)}
    r = t.pool.run([(Context(pr.xml, {}, {}, {}, plain=True), "export", {})])[0]
    got = {k: float(v) for k, v in re.findall(r'<PlayerStat stat="(TotalDPS|TotalEHP|Life|EnergyShield|Str)" value="([-\d.]+)"', r["xml"])}
    bad = [k for k in want if abs(want[k] - got.get(k, 0)) > 1e-6 * max(1, abs(want[k]))]
    for k in want: print(f"  {k:<13} PoB app {want[k]:>10,.2f}   here {got.get(k, 0):>10,.2f}  {'DIFFERENT' if k in bad else 'same'}")
    if bad: die("numbers differ from the PoB app. It may be a different PoB version")


def main(argv, tool=None):
    """Runs one command. Tests pass a tool that is already warm."""
    if not argv or argv[0] == "help": argv = ["-h"]
    p = argparse.ArgumentParser(prog="minmax", description="PoE 2 min-max tool. Assumptions are in profile.toml.")
    p.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1), help="how many copies of Path of Building to run at once")
    p.add_argument("--no-cache", action="store_true", help="recalculate everything")
    s = p.add_subparsers(dest="cmd", required=True)
    import start as ST
    ST.options(s)
    s.add_parser("show", help="the build, and its numbers under the profile's assumptions")
    c = s.add_parser("tree", help="better passive tree, at several respec sizes"); c.add_argument("--moves", help="most points to move, e.g. 10,20,99"); c.add_argument("--only", help="optimise one goal only"); c.add_argument("--points", type=int, help="plan with this many more passive points"); c.add_argument("--hold", action="store_true", help="refund nothing, only add"); c.add_argument("--jewel", metavar="LINES", help="also use jewel sockets, each holding a jewel with these stats, separated by ;"); c.add_argument("--starts", type=int, help="places to search from; use 4 before a real respec"); c.add_argument("--quiet", action="store_true")
    c = s.add_parser("supports", help="best supports for a skill"); c.add_argument("skill"); c.add_argument("--slots", type=int); c.add_argument("--top", type=int, default=14); c.add_argument("--tier", type=int, help="highest support tier you own")
    c = s.add_parser("lookup", help="gem facts, offline"); c.add_argument("name", nargs="+")
    c = s.add_parser("note", help="save a web lookup so it is never repeated"); c.add_argument("name"); c.add_argument("fact"); c.add_argument("source")
    c = s.add_parser("compare", help="score finished builds next to the one you have"); c.add_argument("builds", nargs="+", help="PoB code or file")
    c = s.add_parser("market", help="rank the trade pages you saved, again each time you save one"); c.add_argument("--once", action="store_true", help="rank once and stop"); c.add_argument("--no-set", action="store_true", help="only rank single items, without the best full set"); c.add_argument("--top", type=int, default=5); c.add_argument("--folder", help="where the pages are, normally the markets folder of the character")
    s.add_parser("searches", help="make the trade search links again for the gear you wear now")
    import character as C
    import sim as S
    import hunt as H
    import market as K, rules as RU, loot as LO
    raw = argparse.RawDescriptionHelpFormatter
    c = s.add_parser("try", help="test items, gems, supports or passives on the character, as 1x, 2x", description=C.HELP, formatter_class=raw); c.add_argument("change", nargs="+"); c.add_argument("--buff", action="append", metavar="NAME", help="with a buff from character.toml running, e.g. \"Savage Fury\""); c.add_argument("--assume", action="append", metavar="IDEA", help="as if this suggested idea was done"); c.add_argument("--no-shock", action="store_true", help="the enemy is not shocked")
    c = s.add_parser("next", help="ranked list of suggested upgrades, and the best next passives"); c.add_argument("--points", type=int, help="also plan this many passive points"); c.add_argument("--set", type=int, choices=(1, 2), help="weapon set points instead of normal ones"); c.add_argument("--with-stun", action="store_true", help="rank on all goals. Without it, on damage only")
    c = s.add_parser("mark", help="an idea was done, rejected or is open again"); c.add_argument("name"); c.add_argument("status", choices=("done", "in build", "rejected", "suggested")); c.add_argument("--why")
    c = s.add_parser("idea", help="save a suggestion, so next can rank it"); c.add_argument("name"); c.add_argument("--try", dest="change", help="the change, as in try"); c.add_argument("--price", type=float, help="in Exalted"); c.add_argument("--source"); c.add_argument("--note")
    c = s.add_parser("sim", help="play your loops second by second: do Mana, Rage, Power Charges and Life hold up?"); c.add_argument("loop", nargs="*", help="names under [loops] in profile.toml. Without one: all that are not extra"); c.add_argument("--with", dest="change", action="append", metavar="CHANGE", help="also with a change, written as in try, or the name of a suggestion"); c.add_argument("--timeline", type=int, nargs="?", const=60, metavar="LINES", help="show one fight step by step")
    c = s.add_parser("rules", help="which skills of your build have rules for the simulator, and what PoB knows about a skill"); c.add_argument("skill", nargs="*", help="show everything PoB knows about these skills, to write rules for them"); c.add_argument("--check", action="store_true", help="check every rules file against PoB")
    H.options(s); LO.options(s)
    s.add_parser("test", help="check the engine against the numbers PoB saved in the build")
    s.add_parser("setup", help="download Path of Building and LuaJIT. Every command does this by itself when needed"); s.add_parser("update", help="get the newest version of this tool, and the Path of Building it is made for")
    a = p.parse_args(argv); import install
    if a.cmd in ("setup", "update"): return getattr(install, "cmd_" + a.cmd)()
    install.ensure(); t = tool or Tool(a)
    pr = None if a.cmd in ST.BEFORE or a.cmd == "rules" and (a.check or a.skill) else Profile(paths.home() / "profile.toml")
    if pr and a.cmd != "test": C.use(t, pr)
    try: next(f for m in (sys.modules[__name__], C, S, H, K, ST, RU, LO) if (f := getattr(m, "cmd_" + a.cmd, None)))(a, t, pr)
    except (FileNotFoundError, IsADirectoryError, PermissionError) as e: die(f"can't read {e.filename}")
    except UnicodeDecodeError: die("that file isn't plain text. Save it as UTF-8 text")
    except Exception as e:
        if os.environ.get("MINMAX_DEBUG"): raise
        at = e.__traceback__
        while at.tb_next: at = at.tb_next
        die(f"something went wrong that this tool should have caught: {type(e).__name__}: {e} ({Path(at.tb_frame.f_code.co_filename).name}, line {at.tb_lineno}). Check the last change to profile.toml or character.toml. If they are fine, it's a bug: MINMAX_DEBUG=1 shows all of it")
    t.footer()
    if not tool: t.close()


if __name__ == "__main__":
    if not sys.flags.utf8_mode: sys.exit(subprocess.call([sys.executable, "-X", "utf8", *sys.argv]))   # builds and pages are UTF-8 on every system
    main(sys.argv[1:])
