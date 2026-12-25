-- Best full gear set per budget for the wolf/wyvern loop. Every reported number comes from PoB's calculator.
-- config: candidates (JSON [{slots, name, price, text}], price in Exalted or null), budgets, out; build defaults to loop-gear-build.xml
-- optional: slots, floors {Str, Dex, Int, Spirit, CharmSlots, StunPct, LifeRegenPct}, weights, resTarget, ehpWeight, resWeight, speedWeight, seconds, keep, stale, shortlist, start, tie, seed, bruteForce, verify
dofile(os.getenv("GEAR_DIR") .. "/loop-gear-score.lua")
math.randomseed(CFG.seed or 7)
local ORDER = CFG.slots or { "Weapon 1", "Weapon 1 Swap", "Helmet", "Body Armour", "Gloves", "Boots", "Amulet", "Ring 1", "Ring 2", "Belt" }
local F = { Str = 103, Dex = 35, Int = 57, Spirit = 30, CharmSlots = 2, -- 103 Str and 30 spare Spirit leave room for Berserk
	StunPct = 95, -- Shred and Wing Blast stun buildup, as a percentage of what current gear does
	LifeRegenPct = 0 } -- life regeneration per second as a percentage of maximum life; 3 covers Berserk's cost at 30 Rage
for k, v in pairs(CFG.floors or {}) do F[k] = v end
-- What matters, as shares of 100. A guess, the same as the goals in the Mac tool's profile.toml.
local W = { laser = 50, wingStun = 15, shredStun = 15, shred = 10, magma = 10 }
for k, v in pairs(CFG.weights or {}) do assert(W[k], "unknown weight " .. k); W[k] = v end
local Wsum = 0; for _, v in pairs(W) do Wsum = Wsum + v end
local RES, RES_W, EHP_W = CFG.resTarget or 75, CFG.resWeight or 0.003, CFG.ehpWeight or 0.7
local SPEED_W = CFG.speedWeight or 0.2 -- 10 points of movement speed count like 2% damage
local PEN = 100 -- broken hard limits outweigh any gain

-- Candidates. The first one in each slot is the current item.
local cands, rejected = {}, {}
for _, s in ipairs(ORDER) do
	local it = itemsTab.items[itemsTab.slots[s].selItemId]
	cands[s] = { { id = s:match("^Weapon") and "current talisman" or "current " .. s, name = "keep current", price = 0, item = it, itemId = it and it.id or 0, keep = true } }
end
local function reject(c, why) rejected[#rejected + 1] = { name = c.name, why = why } end
-- The same listing can turn up in two searches (both ring slots, say). It is still one item.
local list, seenAt, noPrice, accepted = {}, {}, 0, 0
for _, c in ipairs(assert(json.decode(readFile(CFG.candidates)), "candidates file is not valid JSON")) do
	local k = tostring(c.price) .. "|" .. tostring(c.text)
	if type(c.price) ~= "number" then noPrice = noPrice + 1
	elseif seenAt[k] then for _, s in ipairs(c.slots or { c.slot }) do if not isValueInArray(seenAt[k].slots, s) then table.insert(seenAt[k].slots, s) end end
	else seenAt[k] = { slots = { unpack(c.slots or { c.slot }) }, name = c.name, price = c.price, text = c.text }; list[#list + 1] = seenAt[k] end
end
for i, c in ipairs(list) do
	local item = new("Item"):Item(c.text)
	if not item.base then reject(c, "PoB does not recognise the base type")
	elseif item.requirements and (item.requirements.level or 0) > build.characterLevel then reject(c, "level requirement too high")
	else
		item:BuildModList(); itemsTab:AddItem(item, true)
		local fits = false
		for _, s in ipairs(c.slots or { c.slot }) do
			if not itemsTab.slots[s] then reject(c, "unknown slot " .. tostring(s))
			elseif not cands[s] then -- slot not being optimised
			elseif itemsTab:IsItemValidForSlot(item, s) then table.insert(cands[s], { id = "c" .. i, name = c.name, price = c.price, item = item, itemId = item.id }); fits = true
			else reject(c, "does not fit " .. s) end
		end
		if fits then accepted = accepted + 1 end
	end
end
-- the player owns one talisman, so it can only fill one weapon set once there is something to buy for the other.
local oneTalisman = CFG.sharedTalisman ~= true and cands["Weapon 1"] and cands["Weapon 1 Swap"] and (#cands["Weapon 1"] > 1 or #cands["Weapon 1 Swap"] > 1)

local function flat(r)
	local v = { shred = math.log(r.shred), laser = math.log(r.laser), magma = math.log(r.magma), ehp = math.log(r.ehp), ehp2 = math.log(r.ehp2),
		shredStun = math.log(math.max(r.shredStun, 1e-6)), wingStun = math.log(math.max(r.wingStun, 1e-6)), lifePct = 100 * math.min(r.w1.LifeRegenRecovery / r.w1.Life, r.w2.LifeRegenRecovery / r.w2.Life),
		fire = r.w1.FireResistTotal or r.w1.FireResist, cold = r.w1.ColdResistTotal or r.w1.ColdResist, light = r.w1.LightningResistTotal or r.w1.LightningResist, charms = r.w1.CharmLimit or 0,
		spirit = r.w1.SpiritUnreserved, spirit2 = r.w2.SpiritUnreserved, move = r.w1.EffectiveMovementSpeedMod, move2 = r.w2.EffectiveMovementSpeedMod,
		chaos = r.w1.ChaosResistTotal or r.w1.ChaosResist, lifeRegen = r.w1.LifeRegenRecovery, lifeRegen2 = r.w2.LifeRegenRecovery, manaRegen = r.w1.ManaRegenRecovery, manaRegen2 = r.w2.ManaRegenRecovery }
	for _, a in ipairs{ "Str", "Dex", "Int" } do
		v[a] = math.min(r.w1[a] - math.max(F[a], r.w1["Req" .. a] or 0), r.w2[a] - math.max(F[a], r.w2["Req" .. a] or 0))
	end
	return v
end
local KEYS = { "shred", "laser", "magma", "shredStun", "wingStun", "lifePct", "ehp", "ehp2", "fire", "cold", "light", "charms", "spirit", "spirit2", "Str", "Dex", "Int", "move", "move2", "chaos", "lifeRegen", "lifeRegen2", "manaRegen", "manaRegen2" }
local B0 = flat(BASE)
local function broken(v) -- how far the hard limits are missed, 0 when all are met
	return (math.max(0, -v.Str) + math.max(0, -v.Dex) + math.max(0, -v.Int) + math.max(0, F.Spirit - v.spirit) + math.max(0, -v.spirit2)) / 10 + math.max(0, F.CharmSlots - v.charms)
		+ math.max(0, B0.move - v.move) + math.max(0, B0.move2 - v.move2) -- never slower than now
		+ math.max(0, math.log(math.max(F.StunPct, 1e-6) / 100) + math.max(B0.shredStun - v.shredStun, B0.wingStun - v.wingStun)) + math.max(0, F.LifeRegenPct - v.lifePct)
end
local function value(v)
	local dmg = 0; for k, w in pairs(W) do dmg = dmg + w / Wsum * (v[k] - B0[k]) end
	local ehp = 0.5 * (v.ehp - B0.ehp) + 0.5 * (v.ehp2 - B0.ehp2)
	local gap = math.max(0, RES - v.fire) + math.max(0, RES - v.cold) + math.max(0, RES - v.light)
	local b = broken(v)
	return dmg + EHP_W * ehp - RES_W * gap + SPEED_W * 0.5 * (v.move - B0.move + v.move2 - B0.move2) - (b > 1e-6 and 1 + PEN * b or 0)
end

local evals, cache = 0, {}
local function wear(set) for _, s in ipairs(ORDER) do itemsTab.slots[s].selItemId = set[s].itemId end end
local function key(set) local k = {} for i, s in ipairs(ORDER) do k[i] = set[s].id end return table.concat(k, "|") end
local function exact(set)
	local k = key(set); if cache[k] then return cache[k] end
	wear(set); evals = evals + 1
	local r = score(nil, "all"); cache[k] = { v = flat(r) }; cache[k].value = value(cache[k].v)
	return cache[k]
end
local function cost(set) local p = 0 for _, s in ipairs(ORDER) do p = p + set[s].price end return p end
local function clash(set) -- one physical item cannot be worn twice
	local seen = {}
	for _, s in ipairs(ORDER) do local id = set[s].id
		if seen[id] and (id ~= "current talisman" or oneTalisman) then return true end
		seen[id] = true end
end
local function with(set, s, c) local n = {} for k, v in pairs(set) do n[k] = v end if s then n[s] = c end return n end
local function better(a, b)
	if not b then return true end
	if math.abs(a.value - b.value) > 1e-6 then return a.value > b.value end
	return a.cost < b.cost
end
local function entry(set) local e = exact(set); return { set = set, v = e.v, value = e.value, cost = cost(set) } end

local rank = {} -- per slot, items ordered by the last estimate
-- Search the sum of single-item effects around a set with annealing, returning the few best sets on that estimate.
local function shortlist(s, budget) local out = {}
	for _, c in ipairs(rank[s] or cands[s]) do if c.keep or (c.price <= budget and #out < (CFG.shortlist or 15)) then out[#out + 1] = c end end
	return out end
local function estimate(set, budget, keepN, quick) -- quick: only the most promising items per slot, for shake-ups
	local pool = {}
	for i, s in ipairs(ORDER) do pool[i] = quick and shortlist(s, budget) or cands[s]
		if quick then local has = false; for _, c in ipairs(pool[i]) do has = has or c.id == set[s].id end; if not has then table.insert(pool[i], set[s]) end end end
	local v0, D = exact(set).v, {}
	for i, s in ipairs(ORDER) do D[i] = {}
		for j, c in ipairs(pool[i]) do local v = c.id == set[s].id and v0 or exact(with(set, s, c)).v; local d = {}
			for n, k in ipairs(KEYS) do d[n] = v[k] - v0[k] end; D[i][j] = d end end
	local tmp = {}
	if not quick then for i, s in ipairs(ORDER) do local worth = {}
		for j, c in ipairs(cands[s]) do local v = {} for n, k in ipairs(KEYS) do v[k] = v0[k] + D[i][j][n] end worth[c] = value(v) end
		rank[s] = { unpack(cands[s]) }; table.sort(rank[s], function(a, b) if worth[a] ~= worth[b] then return worth[a] > worth[b] end return a.id < b.id end) end end
	local function est(p) for n, k in ipairs(KEYS) do local x = v0[k]; for i = 1, #ORDER do x = x + D[i][p[i]][n] end; tmp[k] = x end return value(tmp) end
	local function legal(p)
		local spent, seen = 0, {}
		for i, s in ipairs(ORDER) do local c = pool[i][p[i]]; spent = spent + c.price
			if seen[c.id] and (c.id ~= "current talisman" or oneTalisman) then return false end; seen[c.id] = true end
		return spent <= budget + 1e-9
	end
	local top = {}
	local function offer(p, e)
		if #top == keepN and e <= top[#top].e then return end
		local k = table.concat(p, ","); for _, t in ipairs(top) do if t.k == k then return end end
		top[#top + 1] = { k = k, e = e, p = { unpack(p) } }; table.sort(top, function(a, b) return a.e > b.e end); top[keepN + 1] = nil
	end
	local start = {} for i, s in ipairs(ORDER) do start[i] = 1; for j, c in ipairs(pool[i]) do if c.id == set[s].id then start[i] = j end end end
	for _ = 1, 8 do
		local p = { unpack(start) }; local e = legal(p) and est(p) or -math.huge
		for step = 1, 5000 do
			local temp, old = 0.25 * (1 - step / 5000) + 0.001, {}
			for _ = 1, math.random(3) do local i = math.random(#ORDER); old[#old + 1] = { i, p[i] }; p[i] = math.random(#pool[i]) end
			local ne = legal(p) and est(p) or -math.huge
			if ne > -math.huge and (ne >= e or math.random() < math.exp((ne - e) / temp)) then e = ne; offer(p, e)
			else for n = #old, 1, -1 do p[old[n][1]] = old[n][2] end end
		end
	end
	local out = {}
	for _, t in ipairs(top) do local n = {} for i, s in ipairs(ORDER) do n[s] = pool[i][t.p[i]] end out[#out + 1] = n end
	return out
end
local function climb(e, budget)
	while true do local best = e
		for _, s in ipairs(ORDER) do for _, c in ipairs(shortlist(s, budget)) do local n = with(e.set, s, c)
			if c.id ~= e.set[s].id and cost(n) <= budget + 1e-9 and not clash(n) then local x = entry(n); if better(x, best) then best = x end end end end
		if best == e then return e end
		e = best end
end
-- Shown, not scored: regeneration. A drop is flagged against the same build with current gear.
local function warnings(v)
	local w = {}
	local function check(name, now, base, limit) if base > 0 and now < base * (1 - limit) then w[#w + 1] = string.format("%s falls from %.0f to %.0f per second (%.0f%% less)", name, base, now, (1 - now / base) * 100) end end
	check("mana regeneration", v.manaRegen, B0.manaRegen, 0.1); check("life regeneration", v.lifeRegen, B0.lifeRegen, 0.25)
	for _, x in ipairs{ { "Shred stun", v.shredStun - B0.shredStun }, { "Wing Blast stun", v.wingStun - B0.wingStun } } do
		if x[2] < math.log(0.995) then w[#w + 1] = string.format("%s falls %.0f%%", x[1], (1 - math.exp(x[2])) * 100) end end
	return w
end
local function pct(a, b) return math.floor((math.exp(a - b) - 1) * 100 + 0.5) end
local function describe(e)
	local v, picks = e.v, {}
	for _, s in ipairs(ORDER) do local c = e.set[s]; if not c.keep then picks[#picks + 1] = { slot = s, name = c.name, price = c.price } end end
	return { cost = e.cost, value = e.value, limitsMet = broken(v) < 1e-6, picks = picks, shred = pct(v.shred, B0.shred), laser = pct(v.laser, B0.laser), magma = pct(v.magma, B0.magma), shredStun = pct(v.shredStun, B0.shredStun), wingStun = pct(v.wingStun, B0.wingStun), lifeRegenPct = v.lifePct, ehpWolf = pct(v.ehp, B0.ehp), ehpWyvern = pct(v.ehp2, B0.ehp2),
		moveSpeed = { v.move, v.move2 }, chaosRes = v.chaos, lifeRegen = { v.lifeRegen, v.lifeRegen2 }, manaRegen = { v.manaRegen, v.manaRegen2 }, warnings = warnings(v),
		res = { v.fire, v.cold, v.light }, spare = { Str = v.Str, Dex = v.Dex, Int = v.Int, Spirit = v.spirit - F.Spirit, CharmSlots = v.charms } }
end
local function show(tag, d)
	print(string.format("%s cost %g | shred %+d%% laser %+d%% magma %+d%% stun %+d%% Shred, %+d%% Wing Blast | EHP %+d%%/%+d%% | res %d/%d/%d | limits %s | value %.4f", tag, d.cost, d.shred, d.laser, d.magma, d.shredStun, d.wingStun, d.ehpWolf, d.ehpWyvern, d.res[1], d.res[2], d.res[3], d.limitsMet and "met" or "BROKEN", d.value))
	print(string.format("    movement speed %+.0f%% wolf, %+.0f%% wyvern (now %+.0f%%, %+.0f%%) | chaos res %d | life regen %.0f (now %.0f), at least %.1f%% of life | mana regen %.0f (now %.0f)", (d.moveSpeed[1] - 1) * 100, (d.moveSpeed[2] - 1) * 100, (B0.move - 1) * 100, (B0.move2 - 1) * 100,
		d.chaosRes, d.lifeRegen[1], B0.lifeRegen, d.lifeRegenPct, d.manaRegen[1], B0.manaRegen))
	for _, w in ipairs(d.warnings) do print("    WARNING " .. w) end
end

local current = {} for _, s in ipairs(ORDER) do current[s] = cands[s][1] end
local results, seeds = {}, { current }
local chosen = {}
for _, names in ipairs(CFG.start or {}) do -- sets to start from as well, { slot = item name }
	local n = with(current)
	for s, name in pairs(names) do for _, c in ipairs(cands[s] or {}) do if c.name == name then n[s] = c end end end
	table.insert(seeds, 1, n); chosen[#chosen + 1] = n; if CFG.verify then print(string.format("start set: value %.4f, cost %g, limits missed by %.4f", entry(n).value, cost(n), broken(entry(n).v))) end
end
for _, budget in ipairs(CFG.budgets) do
	local best, t0, center = nil, os.clock(), seeds[#seeds]
	for _, s in ipairs(seeds) do if not clash(s) and cost(s) <= budget + 1e-9 then local e = entry(s); if better(e, best) then best = e end end end
	local tried, stale, quick = {}, 0, false
	repeat
		local before = best and best.value or -math.huge
		if not tried[key(center)] then tried[key(center)] = true
			for _, s in ipairs(estimate(center, budget, CFG.keep or 40, quick)) do local e = entry(s); if better(e, best) then best = e end end end
		if best then best = climb(best, budget) end
		if best and best.value > before + 1e-6 then stale = 0; center = best.set; quick = false
		else -- shake up the best set and estimate again from there
			stale = stale + 1; center = best and best.set or current; quick = next(rank) ~= nil
			for _ = 1, 3 do local s = ORDER[math.random(#ORDER)]; center = with(center, s, cands[s][math.random(#cands[s])]) end
		end
	until stale >= (CFG.stale or 8) or os.clock() - t0 > (CFG.seconds or 60)
	for _, n in ipairs(chosen) do -- a near tie doesn't change a set that was already recommended
		if best and cost(n) <= budget + 1e-9 and not clash(n) and best.value - entry(n).value < (CFG.tie or 0) then best = entry(n) end end
	if not best then print(string.format("budget %g: no affordable set. You own one talisman, so a second one must fit the budget.", budget)); results[#results + 1] = { budget = budget }
	else
		seeds[#seeds + 1] = best.set
		local d = describe(best); d.budget = budget; d.finished = stale >= (CFG.stale or 8); show("budget " .. budget, d)
		for _, p in ipairs(d.picks) do -- what to take instead if the listing is gone
			local alt
			for _, c in ipairs(shortlist(p.slot, budget)) do local n = with(best.set, p.slot, c)
				if c.id ~= best.set[p.slot].id and cost(n) <= budget + 1e-9 and not clash(n) then local x = entry(n); if better(x, alt) then alt = x end end end
			if alt then p.backup = { name = alt.set[p.slot].name, price = alt.set[p.slot].price, valueLost = best.value - alt.value, limitsMet = broken(alt.v) < 1e-6 } end
			print("   ", p.slot, p.name, p.price, alt and "backup: " .. p.backup.name .. (p.backup.limitsMet and "" or " (breaks a limit)") or "")
		end
		if not d.finished then print("    stopped on time; raise `seconds` for a surer answer") end
		if CFG.verify then -- equip for real, rebuild PoB and compare
			wear(best.set); rebuild(); local r = flat(score(nil, "all")); local worst = 0
			for _, k in ipairs(KEYS) do worst = math.max(worst, math.abs(r[k] - best.v[k])) end
			print(string.format("    VERIFY largest difference after a full rebuild: %.6f", worst))
		end
		results[#results + 1] = d
	end
end
if CFG.bruteForce then -- test only: every set within the last budget
	local budget, best, n = CFG.budgets[#CFG.budgets], nil, 0
	local function rec(i, set, spent)
		if spent > budget + 1e-9 then return end
		if i > #ORDER then if not clash(set) then n = n + 1; local e = entry(set); if better(e, best) then best = e end end return end
		for _, c in ipairs(cands[ORDER[i]]) do rec(i + 1, with(set, ORDER[i], c), spent + c.price) end
	end
	local before = evals; rec(1, with(current), 0)
	print(string.format("BRUTE %d sets, %d not seen by the search", n, evals - before)); show("BRUTE best", describe(best))
	print(math.abs(best.value - results[#results].value) < 1e-6 and "MATCH" or "MISMATCH")
end
print("evals", evals, "cpu", os.clock())
print(string.format("%d items compared, %d skipped without an Exalted price, %d skipped for other reasons", accepted, noPrice, #list - accepted))
for _, r in ipairs(rejected) do print("SKIPPED", r.name, r.why) end
writeFile(CFG.out, json.encode({ results = results, rejected = rejected, skippedNoPrice = noPrice }, { indent = true }))
