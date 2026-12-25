-- Scores a wolf/wyvern Druid loop: Shred (set 1), charged Oil Barrage on a stunned enemy and Rolling Magma (set 2).
dofile(os.getenv("GEAR_DIR") .. "/common.lua")
local inp = build.configTab.input
inp.enemyIsBoss = "Boss"; inp.enemyLevel = 65; inp.conditionEnemyShocked = true
inp.multiplierChannelling = 1.5; inp.multiplierRage = 30; inp.multiplierSummonedMinion = 0; inp.multiplierMinionPresenceCount = 0
local MODS = {}
for _, on in ipairs{ false, true } do
	inp.conditionEnemyImmobilised = on or nil; inp.conditionEnemyHeavyStunned = on or nil
	build.configTab:BuildModList(); MODS[on] = { build.configTab.modList, build.configTab.enemyModList }
end
local G, IX = build.skillsTab.socketGroupList, {}
for i, g in ipairs(G) do IX[g.gemList[1].nameSpec] = i end
local function use(p)
	build.configTab.modList, build.configTab.enemyModList = MODS[p.stunned][1], MODS[p.stunned][2]
	local a = G[IX[p.skill]].gemList[1]; a.statSet = { [a.gemData.grantedEffectId] = p.set }
	build.mainSocketGroup = IX[p.skill]
end
PARTS = {
	{ k = "s1", form = "wolf", skill = "Shred", set = 1, stunned = false, ehp = true }, { k = "s2", form = "wolf", skill = "Shred", set = 2, stunned = false }, { k = "s3", form = "wolf", skill = "Shred", set = 3, stunned = false },
	{ k = "wing", form = "wolf", skill = "Wing Blast", set = 1, stunned = false }, -- used from weapon set 1, before the enemy is down
	{ k = "laser", form = "wyvern", skill = "Oil Barrage", set = 3, stunned = true, ehp = true }, { k = "magma", form = "wyvern", skill = "Rolling Magma", set = 1, stunned = false },
}
local calcs = build.calcsTab.calcs
use(PARTS[1]); rebuild()
local raw = calcs.getMiscCalculator(build)
local function stun(o) return (o.HeavyStunBuildupAvg or 0) * (o.HitChance or 100) / 100 end
local function mix(v, set)
	local r = {}
	if v.s1 then local a, b, c = v.s1, v.s2, v.s3
		r.shred = (2*a.AverageDamage + 3*b.AverageDamage + 4*c.AverageDamage) / (2/a.Speed + 3/b.Speed + 2/c.Speed)
		r.shredStun = (2*stun(a) + 3*stun(b) + 4*stun(c)) / (2/a.Speed + 3/b.Speed + 2/c.Speed); r.wingStun = stun(v.wing)
		r.ehp = a.TotalEHP; r.w1 = a end
	if v.laser then r.laser = v.laser.AverageDamage * v.laser.Speed; r.magma = v.magma.AverageDamage * v.magma.Speed; r.ehp2 = v.laser.TotalEHP; r.w2 = v.laser end
	return r
end
-- which: "wolf" (set 1 only), "wyvern" (set 2 only) or "all"
function score(override, which)
	local v = {}
	for _, p in ipairs(PARTS) do if which == "all" or which == p.form then use(p); v[p.k] = raw(override or {}, false, nil, not p.ehp) end end
	return mix(v)
end
BASE = score(nil, "all")
function composite(r)
	local d
	if r.shred and r.laser then d = 0.4 * r.shred / BASE.shred + 0.4 * r.laser / BASE.laser + 0.2 * r.magma / BASE.magma
	elseif r.shred then d = r.shred / BASE.shred
	else d = 0.7 * r.laser / BASE.laser + 0.3 * r.magma / BASE.magma end
	return d, ((r.ehp or r.ehp2) / (r.ehp and BASE.ehp or BASE.ehp2) + (r.ehp2 or r.ehp) / (r.ehp2 and BASE.ehp2 or BASE.ehp)) / 2
end
WHICH = { ["Weapon 1"] = "wolf", ["Weapon 1 Swap"] = "wyvern" }
