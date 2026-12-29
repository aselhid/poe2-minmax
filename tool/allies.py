"""What fights next to the player in the simulator: minions that attack by themselves, and Meta gems that collect Energy and cast the spells in them.
Their numbers come from Path of Building, so no rules file is needed."""
import math

EVENTS = {"minion_death": "skill", "block": None, "charm_use": "charges", "incoming_hit": "life_damage"}   # what can be scripted under events in a loop, and what each needs


class Minions:
    """Persistent minions attack all the time. Killed ones come back together: every death renews the timer a little less than the one before."""
    def __init__(self, f): self.f, self.live, self.back = f, {}, {}; self.weapons()

    def weapons(self):
        """The weapon set changed: minions of skills that only work in the other one are gone."""
        for n in self.f.k.minions:
            if not self.f.k.skills[n][f"set{self.f.ws}"]: self.live.pop(n, None)
            elif n not in self.live: self.add(n, int(self.f.k.actor(self.f, n)["count"]))

    def add(self, skill, count, until=math.inf, limit=None):
        a = self.f.k.actor(self.f, skill); wait = 1 / a["Speed"] if a.get("Speed") else math.inf
        L = self.live.setdefault(skill, []); L += [dict(next=self.f.t + wait, until=until, ws=self.f.ws, down=False) for _ in range(count)]
        if limit is not None: self.live[skill] = L[-int(limit):] if limit >= 1 else []

    def advance(self):
        f = self.f
        for skill, L in list(self.live.items()):
            for m in L:
                while m["next"] <= min(f.t, m["until"]) + 1e-9:
                    a = f.k.actor(f, skill, m["ws"])
                    if m["down"]: m["down"] = False; f.say(f"{skill}: one is back")
                    else: f.ally(skill, a)
                    m["next"] += 1 / a["Speed"] if a.get("Speed") else math.inf
            self.live[skill] = [m for m in L if m["until"] > f.t]

    def kill(self, skill, count, power):
        f = self.f; L = [m for m in self.live.get(skill, []) if not m["down"]][:count]; a = f.k.actor(f, skill) if L else {}
        for m in L:
            if a.get("persistent") and a.get("revival"):
                kind = a.get("companion", False); old = self.back.get(kind)   # companions have a timer of their own
                if not old or old["at"] <= f.t: old = self.back[kind] = dict(deaths=0, at=f.t)
                old["deaths"] += 1; old["at"] = min(f.t + a["revival"], old["at"] + a["revival"] / old["deaths"]); m["down"] = True
                for n, M in self.live.items():
                    if f.k.actor(f, n).get("companion", False) == kind:
                        for x in M:
                            if x["down"]: x["next"] = old["at"]
            else: m["until"] = f.t
            f.say(f"{skill}: one died")
            if a.get("persistent"): f.energy.gain("minion_death", power)


class Energy:
    """Every Meta gem has its own Energy. When it is full, each spell in it is cast once, if its cost can be paid and it isn't on cooldown."""
    def __init__(self, f): self.f, self.have, self.cool, self.casts = f, {}, {}, {}

    def meta(self, n): return (self.f.k.skills[n]["meta"] or {}).get(str(self.f.ws)) if self.f.k.skills[n][f"set{self.f.ws}"] else None
    def waits(self, what): return any(what in m["gives"] for n in self.f.k.metas if (m := self.meta(n)))

    def hits(self, p, hits, power=None, crit=None, melee=False, tough=1):
        """The player's own hits. Bigger hits and stronger enemies give more, up to the enemy's Monster Power."""
        limit = (p.get("EnemyAilmentThreshold") or 0) * tough; power = self.f.power if power is None else power; rng = self.f.rng
        if not limit or not (self.waits("crit") or melee and self.waits("melee")): return
        for _ in range(round(hits)):
            landed = crit is not None or rng.random() < p.get("HitChance", 100) / 100
            if melee and landed: self.gain("melee", power * p.get("HitEnergyDamage", 0) / limit, power)
            if crit if crit is not None else rng.random() < p.get("CritChance", 0) / 100: self.gain("crit", power * p.get("CritEnergyDamage", 0) / limit, power)

    def gain(self, what, units, most=math.inf):
        f = self.f
        for n in f.k.metas if units > 0 else ():
            m = self.meta(n)
            if not m or not m["gives"].get(what): continue
            self.have[n] = self.have.get(n, 0) + math.floor(min(most, units * m["gives"][what]) * m["factor"] * 100 + 1e-9) / 100
            if self.have[n] < m["threshold"] - 1e-9: continue
            self.have[n] = m["threshold"] / 2 if f.rng.random() < (m.get("refund") or 0) / 100 else 0
            for i, s in enumerate(m["spells"]):
                if f.t < self.cool.get((n, i), 0) - 1e-9 or not s.get("AverageDamage"): continue
                if not f.afford(s, s["name"]): continue
                self.cool[n, i] = f.t + s.get("Cooldown", 0); self.casts[s["name"]] = self.casts.get(s["name"], 0) + 1; f.say(f"{n} casts {s['name']}"); f.ally(s["name"], f.k.spell(f, n, i))


def check(loop, k, die):
    """Refuses settings of a loop and events that can't be."""
    if loop.get("weapon_set", 1) not in (1, 2): die("weapon_set in a loop is 1 or 2, the one you start with")
    if any(str(x).split(" ")[0] == "dodge" for x in [*loop.get("steps", []), *loop.get("after", [])]) and not isinstance(loop.get("dodge_seconds"), (int, float)): die("a loop with a dodge step needs dodge_seconds, how long a dodge roll takes. dodge_metres is how far it goes, for Energy")
    for e in loop.get("events", []):
        what = e.get("type"); need = EVENTS.get(what); num = lambda x, least=0: isinstance(x, (int, float)) and not isinstance(x, bool) and x >= least
        if what not in EVENTS or not num(e.get("at")): die(f"every event in a loop needs at = seconds and type = one of {', '.join(EVENTS)}")
        if need == "skill" and e.get("skill") not in k.minions: die(f"a minion_death needs skill = the name of a minion skill of this build. There are: {', '.join(k.minions) or 'none'}")
        if need in ("charges", "life_damage") and not num(e.get(need)): die(f"{what} needs {need} = a number" + (", the Life you lose after all your defences" if need == "life_damage" else ""))
        if not isinstance(e.get("count", 1), int) or e.get("count", 1) < 1 or not num(e.get("power", 1)): die(f"{what}: count is a whole number from 1, and power is 0 or more")
