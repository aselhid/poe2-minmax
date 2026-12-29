-- Long-lived Path of Building process. Reads one JSON request per line on stdin and
-- answers with one JSON line on stdout. PoB's own logging goes to stderr.
-- Run by minmax.py with cwd = PathOfBuilding-PoE2/src.
local out = io.stdout
function print(...)
	local t = { ... }
	for i = 1, select("#", ...) do t[i] = tostring(t[i]) end
	io.stderr:write(table.concat(t, "\t"), "\n")
end
dofile("HeadlessWrapper.lua")
local json = require("dkjson")
local ATTR = { "Strength", "Dexterity", "Intelligence" }

-- PoB lists Overwhelming Presence's stats without the "_final" they have in the game data, so it ignores the aura. Final means "less", so MORE here
for _, x in ipairs({ "ailment", "stun" }) do
	local key = "skill_overwhelming_pressure_aura_enemy_" .. x .. "_threshold_+%"
	if data.skillStatMap[key] and not data.skillStatMap[key .. "_final"] then
		local m = copyTable(data.skillStatMap[key]); m[1].type = "MORE"; data.skillStatMap[key .. "_final"] = m
	end
end

-- Lines on items that this version of PoB can't read yet
local parseMod, ownParser = modLib.parseMod, false -- ownParser = only what the PoB app reads, for ./minmax test
function modLib.parseMod(line, ...)
	-- PoB reads this one, but as a flag that nothing looks at
	if not ownParser and line == "Lightning damage from Hits Contributes to Electrocution Buildup" then return { modLib.createMod("LightningCanElectrocute", "FLAG", true) } end
	local mods, extra = parseMod(line, ...)
	if ownParser or mods and #mods > 0 and not extra then return mods, extra end
	local n = line:match("^(%d+)%% of Damage with Werewolf and Ice Fragment Skills Converted to Lightning Damage$")
	if not n then return mods, extra end
	local L = {}
	for _, from in ipairs({ "Physical", "Fire", "Cold", "Chaos" }) do for _, kind in ipairs({ "Wolf", "IceFragment" }) do
		L[#L + 1] = modLib.createMod(from .. "DamageConvertToLightning", "BASE", tonumber(n), { type = "SkillType", skillType = SkillType[kind] })
	end end
	return L
end

local GEM = {} -- gem name -> gem data, current version preferred over legacy
for _, gd in pairs(data.gems) do
	local old = GEM[gd.name]
	if not gd.uniqueTriggered and (not old or old.grantedEffect.legacy) then GEM[gd.name] = gd end
end

local ST = {} -- the build currently loaded

local function frame() build.buildFlag = true; runCallback("OnFrame") end
local function groups() return build.skillsTab.socketGroupList end
local function findGroup(name)
	for i, g in ipairs(groups()) do
		local a = g.gemList[1]
		if a and a.nameSpec == name then return g, i end
	end
end
local function gemReq(gd, level)
	local l = gd.grantedEffect.levels[level]
	return l and l.levelRequirement or 0
end
-- PoB calculates illegal gem levels without complaint, so they are refused here.
local function checkGem(gd, level)
	if gd.grantedEffect.support then return end
	if level < (gd.Tier or 1) then error(gd.name .. " starts at level " .. gd.Tier .. ", so level " .. level .. " does not exist", 0) end
	local need = gemReq(gd, level)
	if need > build.characterLevel then error(gd.name .. " level " .. level .. " needs character level " .. need, 0) end
end
local function makeGem(name, level, quality)
	local gd = GEM[name] or error("no gem called " .. tostring(name), 0)
	level = level or (gd.grantedEffect.support and 1 or gd.Tier or 1)
	checkGem(gd, level)
	return { level = level, quality = quality or 0, count = 1, enabled = true, enableGlobal1 = true, enableGlobal2 = true,
		gemId = gd.id, nameSpec = gd.name, skillId = gd.grantedEffectId, gemData = gd }
end
local function setSupports(g, names)
	for j = #g.gemList, 2, -1 do g.gemList[j] = nil end
	for _, n in ipairs(names) do g.gemList[#g.gemList + 1] = makeGem(n) end
	build.skillsTab:ProcessSocketGroup(g)
end
local function applyChanges(changes)
	local names = {}
	for n in pairs(changes or {}) do names[#names + 1] = n end
	table.sort(names)
	for _, n in ipairs(names) do
		local c, g = changes[n], (findGroup(n))
		if c.remove then
			local _, i = findGroup(n)
			if i then table.remove(groups(), i) end
			goto next
		end
		if c.add and not g then
			g = { gemList = { makeGem(n, c.level, c.quality) }, enabled = true, set1 = true, set2 = true, set3 = true }
			groups()[#groups() + 1] = g
		end
		if not g then error("the build has no skill called " .. n, 0) end
		local a = g.gemList[1]
		if c.level then checkGem(a.gemData, c.level); a.level = c.level end
		if c.quality then a.quality = c.quality end
		if c.count then a.count, g.groupCount = c.count, c.count end
		if c.socketed then -- the spells in a Meta gem, such as Cast on Critical
			for j = #g.gemList, 2, -1 do g.gemList[j] = nil end
			for _, x in ipairs(c.socketed) do g.gemList[#g.gemList + 1] = makeGem(x.gem, x.level, x.quality) end
			for _, x in ipairs(c.supports or {}) do g.gemList[#g.gemList + 1] = makeGem(x) end
			build.skillsTab:ProcessSocketGroup(g)
		elseif c.supports then setSupports(g, c.supports) else build.skillsTab:ProcessSocketGroup(g) end
		if c.weapon_set then for k = 1, 3 do g["set" .. k] = c.weapon_set == 0 or k == c.weapon_set end end
		::next::
	end
end
local function applyItems(items)
	local tab, slots = build.itemsTab, {}
	for slot in pairs(items or {}) do slots[#slots + 1] = slot end
	table.sort(slots)
	for _, slot in ipairs(slots) do
		local text, from = items[slot], items[slot]:match("^copy (.+)$")
		if not tab.slots[slot] then error("no gear slot called " .. slot, 0) end
		if from then text = tab.items[tab.slots[from].selItemId]:BuildRaw() end
		local item = new("Item"):Item(text)
		if not item.base then error("PoB does not recognise the item for " .. slot, 0) end
		item:BuildModList(); tab:AddItem(item, true); tab.slots[slot]:SetSelItemId(item.id)
	end
	if next(slots) then tab:PopulateSlots(); frame() end
end
local COUNT = {}
for _, v in ipairs(LoadModule("Modules/ConfigOptions")) do if v.var and v.type == "count" and v.apply then COUNT[v.var] = v.apply end end
local function applyConfig(cfg)
	local tab = build.configTab
	for k, v in pairs(cfg or {}) do tab.input[k] = v end
	tab:BuildModList()
	-- PoB treats a count of 0 as "not filled in" and then assumes the most, such as 8 Living Lightning minions
	for k, v in pairs(cfg or {}) do if v == 0 and COUNT[k] then COUNT[k](0, tab.modList, tab.enemyModList, build) end end
end

-- Every part of a gem. Crossbow bolts, traps and what a skill triggers are hidden skills behind the gem, each with parts of its own.
-- follows = it comes along with a use of the gem and takes no time itself. main = where PoB has it in the list of the gem's skills
local function labelled(gd)
	local ge, L, seen, bolts = gd.grantedEffect, {}, {}, gd.grantedEffect.skillTypes[SkillType.CrossbowAmmoSkill]
	local E = { ge }
	for _, e in ipairs(gd.additionalGrantedEffects or {}) do if not e.support and e.statSets and e.skillTypes and e.skillTypes[SkillType.Damage] then E[#E + 1] = e end end
	if bolts and #E > 1 then table.remove(E, 1) end -- loading the bolts does nothing by itself
	for i, e in ipairs(E) do for ix, set in ipairs(e.statSets) do
		local n = set.label
		if seen[n] then n = e.name .. ": " .. n end
		seen[n] = true
		L[#L + 1] = { label = n, effect = e, ix = ix, set = set, follows = i > 1 }
	end end
	return L, #E > 1 or bolts
end
local ORDER = setmetatable({}, { __mode = "k" })
local function partsOf(g, gi)
	local gd = g.gemList[1].gemData
	local L, hidden = labelled(gd)
	if hidden and not ORDER[g] then
		build.mainSocketGroup = gi; frame(); ORDER[g] = {}
		for i, s in ipairs(g.displaySkillList or {}) do local id = s.activeEffect.grantedEffect.id; ORDER[g][id] = ORDER[g][id] or i end
	end
	local R = {}
	for _, p in ipairs(L) do p.main = not hidden and 1 or ORDER[g][p.effect.id]; if p.main then R[#R + 1] = p end end
	return R
end
local function choose(g, gi, p)
	g.gemList[1].statSet = { [p.effect.id] = p.ix }; g.mainActiveSkill = p.main; build.mainSocketGroup = gi
end

-- Turns a skill from the profile into the list of PoB calculations it needs.
local function resolveSkill(s)
	local g, gi = findGroup(s.gem)
	if not g then error("the build has no skill called " .. s.gem, 0) end
	local all, parts, led = partsOf(g, gi), {}, false
	for _, p in ipairs(s.parts) do
		local of
		if not p.part then of = all[1] end
		for _, x in ipairs(all) do if x.label == p.part then of = x end end
		if not of then error(s.gem .. " has no part called " .. tostring(p.part), 0) end
		parts[#parts + 1] = { of = of, uses = p.uses or 1, hits = p.hits or 1, repeatWith = p.repeat_with }
		led = led or not of.follows
	end
	if not led then table.insert(parts, 1, { of = all[1], uses = 1, hits = 0 }) end -- what comes along takes as long as the use that caused it
	return { gi = gi, g = g, gem = g.gemList[1], parts = parts }
end
local function select_(sk, part) choose(sk.g, sk.gi, part.of) end
local KEEP = { "TotalEHP", "Life", "EnergyShield", "Mana", "ManaRegenRecovery", "LifeRegenRecovery", "SpiritUnreserved", "Str", "Dex", "Int", "ReqStr", "ReqDex", "ReqInt",
	"FireResist", "ColdResist", "LightningResist", "ChaosResist", "HitChance", "EffectiveMovementSpeedMod", "PhysicalMaximumHitTaken", "CharmLimit" }

-- Hits, ailments and other damage over time per second, plus the minions of the skill
local function everything(o, count)
	local m = o.Minion
	return (o.CombinedDPS or 0) + (m and (m.CombinedDPS or m.TotalDPS or 0) or 0) * math.max(count or 1, 1)
end

-- For some skills PoB adds up damage per hit instead of per second. Turned into per second here, so skills can be compared.
-- Speed becomes the number of uses per second, also for skills that wind up first
local WRAPPED
local function perSecond()
	local calcs = build.calcsTab.calcs
	if WRAPPED == calcs then return end
	WRAPPED = calcs
	local offence = calcs.offence
	calcs.offence = function(env, actor, skill)
		offence(env, actor, skill)
		local o = actor.output
		if skill.skillData.hitTimeMultiplier and o.HitSpeed and (o.Speed or 0) > 0 then o.Speed = o.HitSpeed end -- a wind-up: one use is one release
		if skill.skillData.showAverage and o.CombinedDPS then o.CombinedDPS = o.CombinedDPS * (o.Speed or 0) + (o.TotalDotDPS or 0) end
	end
end

-- PoB shows stun buildup for skills that can't build any, such as Wing Blast
local function buildsStun(set)
	for _, n in ipairs(set.stats or {}) do if n == "cannot_stun" or n == "cannot_heavy_stun" then return false end end
	return true
end

-- Scores a list of overrides. Every number comes from PoB's calculator.
-- fast = PoB's own shortcut for passive changes: it reuses the skill list, so passives that add gem levels
-- can be misjudged. Only used to scan single passives, never for a number that is reported.
local function score(ovs, sk, stats, fast, wear)
	local R, dmg, time, stun, all, keep, main = {}, {}, {}, {}, {}, sk.gem.statSet, sk.g.mainActiveSkill
	for i = 1, #ovs do R[i], dmg[i], time[i], stun[i], all[i] = {}, 0, 0, 0, 0 end
	for pi, p in ipairs(sk.parts) do
		select_(sk, p)
		local calc, baseOut = build.calcsTab.calcs.getMiscCalculator(build)
		local uses = p.uses
		if p.repeatWith then for j = 2, #sk.g.gemList do if sk.g.gemList[j].nameSpec:find(p.repeatWith, 1, true) then uses = uses * 2; break end end end
		local want, stuns = stats and pi == 1, buildsStun(p.of.set)
		for i, ov in ipairs(ovs) do
			local o = baseOut
			if wear then wear(ov); o = calc({}, false, nil, not want)
			elseif next(ov) then o = calc(ov, false, fast and { skills = true, skipEHP = not want } or nil, not want) end
			local per, bar = everything(o, sk.gem.count), stuns and o.HeavyStunBuildupAvg or 0
			if #sk.parts == 1 then all[i] = per else all[i] = all[i] + uses * p.hits * per / math.max(o.Speed or 0, 1e-6) end
			if #sk.parts == 1 then dmg[i], time[i], stun[i] = o.TotalDPS or 0, 1, p.hits * bar
			else
				dmg[i] = dmg[i] + uses * p.hits * (o.AverageDamage or 0)
				stun[i] = stun[i] + uses * p.hits * bar * (o.HitChance or 100) / 100
				if not p.of.follows then time[i] = time[i] + uses / math.max(o.Speed or 0, 1e-6) end
			end
			if want then for _, k in ipairs(KEEP) do R[i][k] = o[k] or 0 end end
		end
	end
	for i = 1, #ovs do R[i].dps = dmg[i] / time[i]; R[i].all = all[i] / time[i]; R[i].stun = stun[i] / time[i] end
	sk.gem.statSet, sk.g.mainActiveSkill = keep, main
	return R
end

local attrNodes = {} -- [id][1..3] = the attribute node set to Str, Dex or Int
local function attrNode(id, k)
	local spec = ST.spec
	attrNodes[id] = attrNodes[id] or {}
	if not attrNodes[id][k] then
		local keep = spec.hashOverrides[id]
		spec:SwitchAttributeNode(id, spec:GetAttributeIndexForNodeId(id, ATTR[k]))
		local n = setmetatable({}, { __index = spec.nodes[id] })
		local o = spec.hashOverrides[id]
		n.id, n.dn, n.sd, n.mods, n.modKey, n.modList, n.type, n.allocMode, n.isAttribute = id, o.dn, o.sd, o.mods, o.modKey, o.modList, spec.nodes[id].type, 0, true
		spec.hashOverrides[id] = keep
		attrNodes[id][k] = n
	end
	return attrNodes[id][k]
end
-- The same passive, but allocated to weapon set 0 (both), 1 or 2
local modeNodes = {}
local function modeNode(n, mode)
	local k = n.id * 4 + mode
	if not modeNodes[k] then modeNodes[k] = setmetatable({ allocMode = mode }, { __index = n }) end
	return modeNodes[k]
end
-- An empty jewel socket, counted as if it held a jewel with these lines
local jewelNodes = {}
local function jewelNode(n, mode, lines)
	local k = n.id .. "/" .. mode .. "/" .. table.concat(lines, "\n")
	if not jewelNodes[k] then
		local L = new("ModList"):ModList()
		for _, l in ipairs(lines) do
			local mods, extra = modLib.parseMod(l)
			if not mods or extra then error("PoB can't read the jewel line: " .. l, 0) end
			for _, m in ipairs(mods) do L:AddMod(modLib.setSource(copyTable(m), "Jewel:" .. n.id)) end
		end
		jewelNodes[k] = setmetatable({ allocMode = mode, modList = L, sd = lines }, { __index = n })
	end
	return jewelNodes[k]
end
-- A tree is {nodes, set1, set2 = {id...}, attrs = {[id] = 1|2|3}}: the full wanted list, so results never depend on order.
local function modes(t)
	local want = {}
	for _, id in ipairs(t.nodes) do want[id] = 0 end
	for _, id in ipairs(t.set1) do want[id] = 1 end
	for _, id in ipairs(t.set2) do want[id] = 2 end
	return want
end
local function treeOverride(t)
	if not t then return {} end
	local add, rem, want, any = {}, {}, modes(t), false
	for id, n in pairs(ST.spec.allocNodes) do if ST.movable[id] and not want[id] then rem[n] = true; any = true end end
	for id, mode in pairs(want) do
		local n = ST.spec.nodes[id] or error("no passive " .. id, 0)
		local k = t.attrs and t.attrs[tostring(id)]
		if t.jewel and n.type == "Socket" and not n.alloc then add[jewelNode(n, mode, t.jewel)] = true; any = true
		elseif n.isAttribute and k then
			if not n.alloc then add[attrNode(id, k)] = true; any = true
			elseif n.dn ~= ATTR[k] then rem[n] = true; add[attrNode(id, k)] = true; any = true end
		elseif not n.alloc then add[modeNode(n, mode)] = true; any = true
		elseif (n.allocMode or 0) ~= mode then rem[n] = true; add[modeNode(n, mode)] = true; any = true end
	end
	return any and { addNodes = add, removeNodes = rem } or {}
end


local OPS = {}
function OPS.setup(r)
	if ST.key == r.key then return { cached = true } end
	if ST.base and ST.base == r.base and next(r.items) then -- only the worn items differ
		ST.key, ST.base, ST.core = nil, nil, nil -- if an item fails, the next request loads everything again
		for _, slot in pairs(build.itemsTab.slots) do if slot.selItemId and r.items[slot.slotName] then slot:SetSelItemId(0) end end
		applyItems(r.items)
		ST.key, ST.base, ST.core = r.key, r.base, r.core
		return { swapped = true }
	end
	if ST.core and ST.core == r.core then -- only the fight differs
		ST.key = nil
		local set = build.configTab.configSets[build.configTab.activeConfigSetId]
		for _, k in ipairs({ "input", "placeholder" }) do wipeTable(set[k]); for n, v in pairs(ST.fight[k]) do set[k][n] = v end end
		applyConfig(r.config)
		frame()
		ST.key, ST.base = r.key, r.base
		return { switched = true }
	end
	ST = { key = r.key }
	ownParser = r.plain or false
	attrNodes, modeNodes, jewelNodes = {}, {}, {}
	loadBuildFromXML(r.xml, "build")
	perSecond()
	ST.fight = { input = copyTable(build.configTab.input), placeholder = copyTable(build.configTab.placeholder) } -- as saved in the build
	applyConfig(r.config)
	applyItems(r.items)
	applyChanges(r.changes)
	ST.spec = build.spec
	frame()
	ST.base, ST.core = r.base, r.core
	ST.movable = {}
	for id, n in pairs(ST.spec.allocNodes) do
		if not n.ascendancyName and n.type ~= "ClassStart" and n.type ~= "AscendClassStart"
			and n.linked and #n.linked > 0 then ST.movable[id] = true end -- quest rewards have no links and cost no points
	end
	return { level = build.characterLevel }
end
function OPS.score(r)
	local ovs = {}
	for i, t in ipairs(r.trees) do ovs[i] = treeOverride(t ~= json.null and t.nodes and t or nil) end
	return score(ovs, resolveSkill(r.skill), r.stats, r.fast)
end
-- Whole sets of gear on the loaded build. A set is {[slot] = item text}. Slots that aren't named keep what is worn, and "" empties one.
function OPS.score_sets(r)
	local tab, worn = build.itemsTab, {}
	for name, slot in pairs(tab.slots) do worn[name] = slot.selItemId end
	ST.made = ST.made or {}
	local function id(slot, text)
		if text == "" then return 0 end
		if not ST.made[text] then
			local item = new("Item"):Item(text)
			if not item.base then error("PoB does not recognise the item for " .. slot, 0) end
			item:BuildModList(); tab:AddItem(item, true); ST.made[text] = item.id
		end
		return ST.made[text]
	end
	local function wear(set)
		for name, was in pairs(worn) do tab.slots[name].selItemId = set[name] and id(name, set[name]) or was end
		if not next(set) then return end
		for _, x in ipairs({ "", " Swap" }) do -- an off-hand that doesn't go with the new weapon comes off, as in the game
			local off = tab.slots["Weapon 2" .. x]
			if off and (off.selItemId or 0) ~= 0 and not tab:IsItemValidForSlot(tab.items[off.selItemId], "Weapon 2" .. x, tab.slots) then off.selItemId = 0 end
		end
	end
	local ok, R = pcall(score, r.sets, resolveSkill(r.skill), r.stats, nil, wear)
	wear({})
	if not ok then error(R, 0) end
	return R
end
-- Some passives only exist with another one taken, such as Oracle's The Unseen Path. Only counted when the search can't take that one away
local function unlocked(n)
	for _, id in ipairs(n.unlockConstraint and n.unlockConstraint.nodes or {}) do if not ST.spec.allocNodes[id] or ST.movable[id] then return false end end
	return true
end
-- Every node within reach, for the search. Nodes with identical text share one calculation.
function OPS.graph(r)
	local spec, dist, q = ST.spec, {}, {}
	for id, n in pairs(spec.allocNodes) do if not n.ascendancyName then dist[id] = 0; q[#q + 1] = n end end
	table.sort(q, function(a, b) return a.id < b.id end)
	local i, N = 1, {}
	while q[i] do
		local n = q[i]; i = i + 1
		if dist[n.id] < (r.reach or 8) then
			for _, m in ipairs(n.linked or {}) do
				if not dist[m.id] and not m.ascendancyName and m.type ~= "ClassStart" and m.type ~= "AscendClassStart" and unlocked(m)
					and not m.isMultipleChoice and not m.isMultipleChoiceOption and not m.isMultipleChoiceVariant and not m.isGrantedPassive then
					dist[m.id] = dist[n.id] + 1; q[#q + 1] = m
				end
			end
		end
	end
	for _, n in ipairs(q) do
		local L = {}
		for _, m in ipairs(n.linked or {}) do if dist[m.id] and not m.ascendancyName then L[#L + 1] = m.id end end
		table.sort(L)
		N[#N + 1] = { id = n.id, type = n.type, name = n.dn, alloc = n.alloc and true or false, set = n.alloc and (n.allocMode or 0) or 0, movable = ST.movable[n.id] or false,
			attr = n.isAttribute and true or false, links = L, sd = table.concat(n.sd or {}, " / "),
			fixed = (n.alloc and (n.isMultipleChoice or n.isMultipleChoiceVariant or n.isMultipleChoiceOption)) and true or false }
	end
	return { nodes = N, start = spec.curClass and spec.curClass.startNodeId }
end
-- Writes the wanted tree and gems into a real build and saves it as PoB XML.
function OPS.export(r)
	local spec, t = ST.spec, r.tree
	if t then
		local want = modes(t)
		for id in pairs(ST.movable) do if not want[id] then local n = spec.nodes[id]; n.alloc = false; n.allocMode = 0; spec.allocNodes[id] = nil; spec.hashOverrides[id] = nil end end
		for id, mode in pairs(want) do local n = spec.nodes[id]; n.alloc = true; n.allocMode = mode; spec.allocNodes[id] = n end
		for id, k in pairs(t.attrs or {}) do
			id = tonumber(id)
			spec:SwitchAttributeNode(id, spec:GetAttributeIndexForNodeId(id, ATTR[k])); spec:ReplaceNode(spec.nodes[id], spec.hashOverrides[id])
		end
		build.treeTab.modFlag = true
	end
	build.mainSocketGroup = r.main or 1
	for k in pairs(r.clear or {}) do build.configTab.input[k] = nil end
	build.configTab:BuildModList()
	frame()
	ST = {} -- the loaded build has been changed, so the next request must load it again
	return { xml = build:SaveDB("code"), dps = build.calcsTab.mainOutput.TotalDPS, ehp = build.calcsTab.mainOutput.TotalEHP }
end
local function family(a, b)
	for _, x in ipairs(a.grantedEffect.gemFamily or {}) do for _, y in ipairs(b.grantedEffect.gemFamily or {}) do if x == y then return true end end end
end
function OPS.supports(r) -- supports that fit a skill
	local g, gi = findGroup(r.gem)
	if not g then error("the build has no skill called " .. r.gem, 0) end
	build.mainSocketGroup = gi; frame()
	local main, L = build.calcsTab.mainEnv.player.mainSkill, {}
	for _, gd in pairs(GEM) do
		local e = gd.grantedEffect
		if e.support and not gd.lineage and not e.isLineage and not e.legacy and not e.fromItem and calcLib.canGrantedEffectSupportActiveSkill(e, main) then
			L[#L + 1] = { name = gd.name, tier = gd.Tier, attr = gd.reqStr > 0 and "Str" or gd.reqDex > 0 and "Dex" or "Int", text = e.description, family = e.gemFamily or {} }
		end
	end
	table.sort(L, function(a, b) return a.name < b.name end)
	local now = {}
	for j = 2, #g.gemList do now[#now + 1] = g.gemList[j].nameSpec end
	return { supports = L, now = now }
end
function OPS.score_supports(r) -- r.sets = list of support name lists for r.gem
	local g = findGroup(r.gem)
	local keep, R, ov = { unpack(g.gemList) }, {}, treeOverride(r.tree)
	for i, names in ipairs(r.sets) do
		local ok, err = pcall(function() setSupports(g, names); R[i] = score({ ov }, resolveSkill(r.skill), r.stats)[1] end)
		if not ok then R[i] = { error = tostring(err) } end
	end
	for j = #g.gemList, 1, -1 do g.gemList[j] = nil end
	for j, x in ipairs(keep) do g.gemList[j] = x end
	build.skillsTab:ProcessSocketGroup(g)
	return R
end

local FEW = { "AverageDamage", "TotalDPS", "Speed", "HitChance", "ManaCost", "ManaPerSecondCost", "LifeCost", "LifePerSecondCost", "RageCost", "Duration", "DurationMod", "Cooldown", "StoredUses", "CastRate", "HeavyStunBuildupAvg", "FreezeBuildupAvg", "ElectrocuteBuildupAvg", "ESCost", "TotemDuration", "SpiritUnreserved", "EnemyAilmentThreshold",
	"Mana", "ManaRegenRecovery", "Life", "LifeRegenRecovery", "EnergyShield", "MaximumRage", "RageRegenRecovery", "PowerChargesMax", "PowerChargesDuration", "FrenzyChargesMax", "FrenzyChargesDuration", "EnduranceChargesMax", "EnduranceChargesDuration",
	"CritChance", "CritMultiplier", "AreaOfEffectRadius", "AreaOfEffectMod", "ChainMax", "PierceCount", "ForkCountMax", "ProjectileCount", "TotalDot", "TotemPlacementTime", "ActiveTotemLimit",
	"IgniteDPS", "IgniteDuration", "IgniteUnmitigatedDamage", "IgniteChance", "BleedDPS", "BleedDuration", "PoisonDPS", "PoisonDuration", "PoisonChance", "BleedChance", "IgniteStackPotential", "IgniteStacksMax", "BleedStackPotential", "BleedStacksMax", "PoisonStackPotential", "PoisonStacksMax", "ShockChance", "EnergyShieldRegenRecovery" }

-- What a skill does at one level, by PoB's stat names: the constants, and the numbers that grow with the level and quality
local function statsOf(gd, ge, set, level, quality)
	local k = {}
	local function take(st, lv)
		for _, c in ipairs(st.constantStats or {}) do k[c[1]] = (k[c[1]] or 0) + c[2] end
		local row = st.levels and st.levels[lv]
		for i, n in ipairs(st.stats or {}) do local v = row and row[i]; k[n] = (k[n] or 0) + (type(v) == "number" and v or 1) end
	end
	take(set, level)
	for _, q in ipairs(ge.qualityStats or {}) do k[q[1]] = (k[q[1]] or 0) + math.floor(q[2] * (quality or 0)) end
	for _, e in ipairs(gd and gd.grantedEffectList or {}) do if e ~= ge then
		local own = k; k = {}
		for _, st in ipairs(e.statSets or {}) do take(st, level) end
		for _, q in ipairs(e.qualityStats or {}) do k[q[1]] = (k[q[1]] or 0) + math.floor(q[2] * (quality or 0)) end
		for n, v in pairs(own) do k[n] = v end
	end end
	return k
end

-- The numbers of one result that a fight needs
local function few(o)
	local p = {}
	for _, n in ipairs(FEW) do if type(o[n]) == "number" and o[n] == o[n] and math.abs(o[n]) < 1e300 and not (o[n] == 0 and n:match("Totem")) then p[n] = o[n] end end
	p.CastRate = p.CastRate or o.MainHand and o.MainHand.CastRate
	for _, n in ipairs({ "ShockChanceOnHit", "ShockChanceOnCrit" }) do p[n] = o[n] or o.MainHand and o.MainHand[n] end
	-- Damage before the enemy's defences, which decides how much Energy a hit gives
	local function sum(t, field)
		local n = 0
		for _, k in ipairs({ "Physical", "Fire", "Cold", "Lightning", "Chaos" }) do n = n + (t and t[k .. field] or 0) end
		return n
	end
	for n, field in pairs({ CritEnergyDamage = "StoredCritAvg", HitEnergyDamage = "StoredCombinedAvg" }) do
		local x, y = sum(o.MainHand, field), sum(o.OffHand, field)
		p[n] = x > 0 and y > 0 and (x + y) / 2 or math.max(x, y, sum(o, field))
	end
	return p
end

-- A full calculation with a weapon set in hand, for minions and Meta gems, whose numbers PoB's calculator doesn't renew
local function inSet(gi, ov, ws)
	local calcs, request, items = build.calcsTab.calcs, copyTable(ov, true), build.itemsTab.activeItemSet
	request.weaponSet, request.mainSocketGroup = ws, gi
	local saved = items.weaponSet
	items.weaponSet = ws
	local ok, env = pcall(function() local e = calcs.initEnv(build, "CALCULATOR", request); calcs.perform(e, true); return e end)
	items.weaponSet = saved
	if not ok then error(env, 0) end
	return env
end

-- Meta gems collect Energy and cast the spells in them when it is full. What gives how much Energy, the threshold, and the spells
local ENERGY = { crit = "energyPerPowerOnCrit", melee = "energyPerPowerOnMeleeHit", ignite = "energyPerPowerOnIgnite", freeze = "energyPerPowerOnFreeze", shock = "energyPerPowerOnShock",
	dodge = "energyPerMetreDodgeRolling", block = "energyOnBlock", charm_use = "energyPerCharmCharge" }
local function metaOf(gi, g, ov, ws)
	local env = inSet(gi, ov, ws)
	local meta = env.player.mainSkill
	if not meta or not meta.skillTypes[SkillType.GeneratesEnergy] or not meta.skillData.triggersAtMaxEnergy then return nil end
	local d, R, any = meta.skillData, { gives = {}, spells = {} }, false
	for k, n in pairs(ENERGY) do if d[n] then R.gives[k] = d[n]; any = true end end
	if meta.activeEffect.grantedEffect.id == "MetaCastOnMinionDeathPlayer" then R.gives.minion_death = 50; any = true end -- in the gem's text, not in PoB's numbers
	if not any then return nil end
	R.factor = calcLib.mod(meta.skillModList, meta.skillCfg, "EnergyGenerated")
	R.refund = meta.skillModList:Sum("BASE", meta.skillCfg, "EnergyRefundChance")
	R.threshold = d.maxEnergy or 0
	local index, main = 0, g.mainActiveSkill
	for _, x in ipairs(env.player.activeSkillList) do if x.socketGroup == meta.socketGroup then
		index = index + 1
		local flags = x.activeEffect.statSet and x.activeEffect.statSet.skillFlags or {}
		if x.skillData.energyPerCastTimeMs and not flags.disable then
			if d.maxEnergyFromSocketedSkills then
				R.threshold = R.threshold + ((x.activeEffect.grantedEffect.castTime or 0) + 2 * x.skillModList:Sum("BASE", x.skillCfg, "TotalCastTime")) * 1000 / x.skillData.energyPerCastTimeMs
			end
			g.mainActiveSkill = index
			local p = few(inSet(gi, ov, ws).player.output)
			p.name, p.index, p.const, p.part = x.activeEffect.grantedEffect.name, index, {}, x.activeEffect.grantedEffect.name
			p.leaves = {} -- what the spell leaves behind and a fight doesn't count
			for k, text in pairs({ CreatesMinion = "minions", AppliesCurse = "a curse", CreatesGroundEffect = "a ground effect" }) do if SkillType[k] and x.skillTypes[SkillType[k]] then p.leaves[#p.leaves + 1] = text end end
			table.sort(p.leaves)
			R.spells[#R.spells + 1] = p
		end
	end end
	g.mainActiveSkill = main
	return R.threshold > 0 and #R.spells > 0 and R or nil
end

-- What the fight simulator needs: costs, speeds and damage of every part of the skills in r.only (or all), the pools of each weapon set, and every line on passives and items.
-- A second gem of the same name is called "Name #2". bySet = the numbers in the other weapon set, for skills that work in both
function OPS.resources(r)
	local S, L, P, ov, only, either, seen, swaps = {}, {}, {}, treeOverride(r.tree), r.only and {}, nil, {}, r.both or false
	for _, n in ipairs(r.only or {}) do only[n] = true end
	for _, g in ipairs(groups()) do if g.enabled and g.set1 == false and g.set2 ~= false then swaps = true end end
	for gi, g in ipairs(groups()) do
		local a = g.gemList[1]
		local id = a and a.nameSpec
		if g.enabled and a and a.gemData and not a.gemData.grantedEffect.support then seen[id] = (seen[id] or 0) + 1; if seen[id] > 1 then id = id .. " #" .. seen[id] end end
		-- Mana, Life and charges of each weapon set. A skill that only works in one set shows that set, one that works in both is calculated with the first
		local own = g.set1 == false and "2" or g.set2 == false and "1"
		local pool = own and not P[own] or not own and not either
		if g.enabled and a and a.gemData and not a.gemData.grantedEffect.support and (not only or only[id] or pool) then
			local ge, parts, sup, names, keep, main, T = a.gemData.grantedEffect, {}, {}, {}, a.statSet, g.mainActiveSkill, a.gemData.grantedEffect.skillTypes
			local fresh, meta = T[SkillType.Minion] or T[SkillType.CreatesMinion] or T[SkillType.GeneratesEnergy], nil
			for j = 2, #g.gemList do if g.gemList[j].enabled ~= false then
				local e = g.gemList[j].gemData and g.gemList[j].gemData.grantedEffect
				if e and e.support then
					names[#names + 1] = g.gemList[j].nameSpec
					for _, set in ipairs(e.statSets or {}) do for n, v in pairs(statsOf(nil, e, set, g.gemList[j].level or 1, g.gemList[j].quality)) do sup[n] = (sup[n] or 0) + v end end
				end
			end end
			for _, x in ipairs(partsOf(g, gi)) do
				choose(g, gi, x)
				local calc, now = build.calcsTab.calcs.getMiscCalculator(build)
				local hand = own and tonumber(own) or build.skillsTab:GetSocketGroupWeaponSet(g)
				local function with(ws)
					if ws == hand and not next(ov) then return now end
					if ws == hand or not fresh then local request = copyTable(ov, true); if ws ~= hand then request.weaponSet = ws end; return calc(request, false, nil, true) end
					return inSet(gi, ov, ws).player.output -- PoB's calculator doesn't renew minions for another weapon set
				end
				local function read(o, ws)
					local p = few(o)
					p.part, p.follows = x.label, x.follows or nil
					p.melee = x.effect.skillTypes and x.effect.skillTypes[SkillType.Melee] or false
					if not buildsStun(x.set) then p.HeavyStunBuildupAvg = 0 end
					p.const = statsOf(a.gemData, x.effect, x.set, a.level, a.quality)
					if o.Minion then
						local m, n = few(o.Minion), g.groupCount or a.count or 1
						p.minion = everything({ Minion = o.Minion }, n)
						m.part, m.const, m.count, m.limit, m.revival = x.label, {}, n, o.ActiveMinionLimit, o.MinionRevivalSpeed
						m.companion, m.persistent = T[SkillType.CreatesCompanion] or false, T[SkillType.Persistent] or false
						p.actor = m
					end
					-- PoB leaves out that attack speed also raises the cost of a channelled attack, so pass on how much faster than the bare weapon this is
					local w = build.itemsTab.items[build.itemsTab.slots[ws == 2 and "Weapon 1 Swap" or "Weapon 1"].selItemId]
					local aps = w and w.weaponData and w.weaponData[1] and w.weaponData[1].AttackRate
					local asm = x.effect.levels[a.level] and x.effect.levels[a.level].attackSpeedMultiplier or 0
					if aps and o.Speed then p.speedMod = o.Speed / (aps * (1 + asm / 100)) end
					return p
				end
				local first = own and tonumber(own) or 1
				local p = read(with(first), first)
				if swaps and not own then p.bySet = { ["2"] = read(with(2), 2) } end -- the other set can have other weapons and passives
				parts[#parts + 1] = p
				if own then P[own] = P[own] or p else either = either or p end
			end
			a.statSet, g.mainActiveSkill = keep, main
			if T[SkillType.GeneratesEnergy] and T[SkillType.Meta] then
				g.mainActiveSkill = 1; build.mainSocketGroup = gi; meta = {}
				for ws = 1, swaps and 2 or 1 do if g["set" .. ws] ~= false then meta[tostring(ws)] = metaOf(gi, g, ov, ws) end end
				g.mainActiveSkill = main
			end
			if not only or only[id] then
				S[id] = { level = a.level, parts = parts, supports = sup, names = names, castTime = ge.castTime, melee = T[SkillType.Melee] or false, attack = T[SkillType.Attack] or false, area = (T[SkillType.Area] or false),
					projectile = T[SkillType.Projectile] or false, set1 = g.set1 ~= false, set2 = g.set2 ~= false, meta = meta, energy = (T[SkillType.GeneratesEnergy] and T[SkillType.Meta]) or false }
			end
		end
	end
	if either and either.bySet then P["2"] = P["2"] or either.bySet["2"] end
	P["1"] = P["1"] or either or P["2"]; P["2"] = P["2"] or either or P["1"]
	if r.only then return { skills = S, pools = P } end
	local want = r.tree and r.tree.nodes and modes(r.tree)
	for id, n in pairs(ST.spec.allocNodes) do if not want or not ST.movable[id] then for _, l in ipairs(n.sd or {}) do L[#L + 1] = { text = l, set = n.allocMode or 0, from = n.dn } end end end
	for id, mode in pairs(want or {}) do local n = ST.spec.nodes[id]; for _, l in ipairs(n and n.sd or {}) do L[#L + 1] = { text = l, set = mode, from = n.dn } end end
	for name, slot in pairs(build.itemsTab.slots) do
		local it = slot.selItemId and build.itemsTab.items[slot.selItemId]
		if it and not name:find("Flask") then for _, k in ipairs({ "enchantModLines", "runeModLines", "implicitModLines", "explicitModLines" }) do for _, l in ipairs(it[k] or {}) do
			L[#L + 1] = { text = l.line, set = name == "Weapon 1" and 1 or name == "Weapon 1 Swap" and 2 or 0, from = it.name } end end end
	end
	table.sort(L, function(a, b) return a.text .. a.from .. a.set < b.text .. b.from .. b.set end)
	return { skills = S, pools = P, lines = L }
end

-- A skill by name: from the gems, or one that an item grants
local function effectOf(name)
	if GEM[name] then return GEM[name].grantedEffect, GEM[name] end
	local best
	for id, e in pairs(data.skills) do if e.name == name and not e.support and not e.hidden and (id:find("Player") or e.fromItem) and (not best or id < best) then best = id end end
	return best and data.skills[best]
end
function OPS.facts(r) -- everything PoB knows about some skills, to write rules for them
	local L = {}
	for i, name in ipairs(r.names) do
		local e, gd = effectOf(name); L[i] = { name = name }
		if e then
			local types, sets, lv = {}, {}, r.level or gd and gd.naturalMaxLevel or 20
			for k, v in pairs(SkillType) do if e.skillTypes and e.skillTypes[v] then types[#types + 1] = k end end; table.sort(types)
			for ix, x in ipairs(gd and not e.support and labelled(gd) or {}) do sets[ix] = { label = x.label, follows = x.follows, stats = statsOf(gd, x.effect, x.set, lv, 0) } end
			if #sets == 0 then for ix, st in ipairs(e.statSets or {}) do sets[ix] = { label = st.label, stats = statsOf(gd, e, st, lv, 0) } end end
			L[i] = { name = name, description = e.description or "", types = types, sets = sets, support = e.support or false }
		end
	end
	return L
end
function OPS.stat_names()
	local seen, L = {}, {}
	for _, e in pairs(data.skills) do
		for _, st in ipairs(e.statSets or {}) do for _, c in ipairs(st.constantStats or {}) do seen[c[1]] = true end; for _, n in ipairs(st.stats or {}) do seen[n] = true end end
		for _, q in ipairs(e.qualityStats or {}) do seen[q[1]] = true end
	end
	for n in pairs(seen) do L[#L + 1] = n end; table.sort(L); return L
end
function OPS.outputs() return FEW end
-- Every skill of the build with the damage of each of its parts, to choose goals from
function OPS.overview()
	local L = {}
	for gi, g in ipairs(groups()) do
		local a = g.gemList[1]
		if g.enabled and a and a.gemData and not a.gemData.grantedEffect.support then
			local keep, main, parts, T, rate = a.statSet, g.mainActiveSkill, {}, a.gemData.grantedEffect.skillTypes, 0
			for ix, x in ipairs(partsOf(g, gi)) do
				choose(g, gi, x)
				local _, o = build.calcsTab.calcs.getMiscCalculator(build)
				if not x.follows then rate = o.Speed or 0 end
				local per = x.follows and rate / math.max(o.Speed or 0, 1e-6) or 1 -- once per use of the gem
				parts[ix] = { part = x.label, all = everything(o, a.count) * per, hit = (o.TotalDPS or 0) * per, minion = o.Minion and (o.Minion.CombinedDPS or 0) or nil }
			end
			a.statSet, g.mainActiveSkill = keep, main
			L[#L + 1] = { gem = a.nameSpec, level = a.level, set1 = g.set1 ~= false, set2 = g.set2 ~= false, parts = parts,
				basic = (a.gemId or a.gemData.id or ""):find("PlayerDefault") and true or a.nameSpec == "Parry" or a.nameSpec == "Spear Throw",
				area = (T[SkillType.Area] or T[SkillType.Projectile] or T[SkillType.Chains]) and true or false }
		end
	end
	return L
end
function OPS.gems() -- offline gem facts
	local L = {}
	for name, gd in pairs(GEM) do
		local e = gd.grantedEffect
		local lv = {}
		for i = 1, gd.naturalMaxLevel or 1 do lv[i] = gemReq(gd, i) end
		L[name] = { support = e.support or false, min_level = gd.Tier, max_level = gd.naturalMaxLevel, character_level = lv, str = gd.reqStr, dex = gd.reqDex, int = gd.reqInt,
			spirit = e.levels[1] and e.levels[1].spiritReservationFlat, text = e.description, tags = gd.tagString, family = e.gemFamily, legacy = e.legacy or nil }
	end
	return L
end
function OPS.info() -- what is in the build
	local G, unknown = {}, {}
	for i, g in ipairs(groups()) do
		local s = {}
		for _, x in ipairs(g.gemList) do if not x.gemData and (x.nameSpec or "") ~= "" then unknown[#unknown + 1] = x.nameSpec end end
		for j = 2, #g.gemList do s[#s + 1] = g.gemList[j].nameSpec end
		local a, parts = g.gemList[1], {}
		if a then for _, x in ipairs(a.gemData and not a.gemData.grantedEffect.support and labelled(a.gemData) or {}) do parts[#parts + 1] = x.label end
			G[#G + 1] = { gem = a.nameSpec, level = a.level, quality = a.quality, supports = s, parts = parts, enabled = g.enabled } end
	end
	return { class = build.spec.curClassName, ascendancy = build.spec.curAscendClassName, level = build.characterLevel, groups = G, unknown = unknown }
end
-- Every setting of the Configuration tab. PoB ignores a name it doesn't know
function OPS.config_names()
	local L = {}
	for _, x in ipairs(require("Modules.ConfigOptions")) do if x.var then L[#L + 1] = x.var end end
	table.sort(L); return L
end
-- Which copied lines are item bases, and which are mods PoB can calculate
local BASE
function OPS.lines(r)
	if not BASE then BASE = {}; for k, b in pairs(data.itemBases) do BASE[b.name or k] = b end end
	local L = {}
	for i, l in ipairs(r.lines) do
		local b, name = BASE[l], l
		if not b then -- magic items carry the base inside a longer name
			for n, x in pairs(BASE) do if #l < 70 and #n > 6 and l:find(n, 1, true) and not l:find("%d") and (not b or #n > #name) then b, name = x, n end end
			if not b then name = nil end
		end
		if b then L[i] = { base = name, type = b.type } else
			local ok, mods, extra = pcall(modLib.parseMod, l)
			L[i] = { mod = ok and mods and #mods > 0 and not (extra and extra:match("%S")) or false }
		end
	end
	return L
end
-- What PoB makes of one item, to compare with the numbers printed on the page
function OPS.item(r)
	local it = new("Item"):Item(r.text)
	if not it.base then error("PoB does not recognise this item", 0) end
	it:BuildModList()
	local w, a = it.weaponData and it.weaponData[1] or {}, it.armourData or {}
	return { phys_min = w.PhysicalMin, phys_max = w.PhysicalMax, aps = w.AttackRate, crit = w.CritChance, armour = a.Armour, evasion = a.Evasion, es = a.EnergyShield, level = it.requirements and it.requirements.level }
end
-- An item copied from the game, for ./minmax loot. only = the class it is for
function OPS.loot_item(r)
	local it = new("Item"):Item(r.text)
	if not it.base then return { error = "PoB does not recognise this item" } end
	it:BuildModList()
	local mods, unknown = {}, {}
	for _, lines in ipairs({it.implicitModLines, it.explicitModLines, it.enchantModLines, it.runeModLines}) do
		for _, mod in ipairs(lines) do
			if it:CheckModLineVariant(mod) then
				local line = itemLib.formatModLine(mod):gsub("%^x%x%x%x%x%x%x", ""):gsub("%^%d", "")
				mods[#mods + 1] = line
				if (mod.extra and mod.extra:match("%S")) or not mod.modList or #mod.modList == 0 then
					unknown[#unknown + 1] = line
				end
			end
		end
	end
	local primary, r = it:GetPrimarySlot(), it.classRestriction
	return { name = it.title or it.name, base = it.baseName, type = it.type, only = r or false,
		rarity = it.rarity, level = it.requirements.level or 0,
		item_level = it.itemLevel, sockets = it.itemSocketCount, quality = it.quality or 0,
		corrupted = it.corrupted or false, fractured = it.fractured or false, mods = mods, unknown = unknown,
		gear = it.base.armour ~= nil or primary == "Weapon 1" or primary == "Weapon 2" or it.type == "Focus" }
end
-- Every unique in PoB's own data that fits these item types, with average rolls, as item text. One per choice when it comes in several versions
function OPS.uniques(r)
	for _ = 1, 200 do if not main.uniqueDB.loading then break end; runCallback("OnFrame") end
	local L, want = {}, {}
	for _, t in ipairs(r.types) do want[t] = true end
	for name, it in pairs(main.uniqueDB.list) do
		if want[it.type] then
			local V, picks = it.variantList or {}, {}
			for i, v in ipairs(V) do if v:find("^Current") then picks[#picks + 1] = i end end
			if #picks == 0 then for i, v in ipairs(V) do if not v:find("^Pre ") then picks[#picks + 1] = i end end end
			if #picks == 0 then picks[1] = false end
			for _, v in ipairs(picks) do
				if v then it.variant = v end
				local x = new("Item"):Item(it:BuildRaw())
				if x.base then
					x:BuildModList()
					local bad, mods = {}, {}
					for _, k in ipairs({ "implicitModLines", "explicitModLines" }) do for _, l in ipairs(x[k] or {}) do if x:CheckModLineVariant(l) then
						local s = itemLib.formatModLine and itemLib.formatModLine(l) or l.line
						s = tostring(s or l.line):gsub("%^x%x%x%x%x%x%x", ""):gsub("%^%d", "")
						mods[#mods + 1] = s
						if l.extra or not l.modList or #l.modList == 0 then bad[#bad + 1] = s end
					end end end
					L[#L + 1] = { name = x.title or name, base = x.baseName, type = x.type, pick = #picks > 1 and V[v] or nil, text = x:BuildRaw(), level = x.requirements and x.requirements.level or 0, mods = mods, bad = bad, source = it.source, league = it.league }
				end
			end
		end
	end
	table.sort(L, function(a, b) return a.name .. a.base .. (a.pick or "") < b.name .. b.base .. (b.pick or "") end)
	return L
end
-- One item at a time in place of the worn one, with PoB's own item comparison. Much faster than putting each one on
local ITEM = {}
function OPS.score_items(r)
	local sk, R = resolveSkill(r.skill), {}
	for i, w in ipairs(r.items) do
		local ok, err = pcall(function()
			local it = ITEM[w.text]
			if not it then it = new("Item"):Item(w.text); if not it.base then error("PoB does not recognise this item", 0) end; it:BuildModList(); ITEM[w.text] = it end
			R[i] = score({ { repSlotName = w.slot, repItem = it } }, sk, r.stats)[1]
		end)
		if not ok then R[i] = { error = tostring(err) } end
	end
	return R
end
loadfile(os.getenv("MINMAX_ENGINE") .. "/search.lua")(OPS)

out:write('{"ready":true}\n'); out:flush()
for line in io.stdin:lines() do
	local r = json.decode(line)
	local ok, res = xpcall(function() return OPS[r.op](r) end, function(e) if type(e) == "string" and not e:find(":%d+:") then return e end return debug.traceback(tostring(e), 2) end)
	out:write(json.encode(ok and { ok = res } or { error = tostring(res) }), "\n"); out:flush()
end
