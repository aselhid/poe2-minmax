-- Tree search on a simple estimate: each passive's PoB-measured effect is added up.
-- It only proposes trees. minmax.py scores every proposal with PoB before believing it.
-- A passive is allocated to both weapon sets (0), only set 1 or only set 2. v1 and v2 are its worth to the
-- skills used with each set, so a set 1 passive loses its v2 and the other way round.
local OPS = ...
local ffi = require("ffi")
-- A tree has about 90 of the 1,100 nearby passives, so everything below walks the sorted list of taken passives
-- instead of all of them, and works in flat arrays that are reused instead of making new tables each step.
function OPS.search(r)
	math.randomseed(r.seed)
	local rnd, exp, ceil, max = math.random, math.exp, math.ceil, math.max
	local n = #r.nodes
	local function bytes() return ffi.new("int8_t[?]", n + 1) end
	local function ints(k) return ffi.new("int32_t[?]", k or n + 1) end
	local function nums() return ffi.new("double[?]", n + 1) end
	local ix = {}
	for i, x in ipairs(r.nodes) do ix[x.id] = i end
	local v1, v2, ehp, str, dex, int, worth = nums(), nums(), nums(), nums(), nums(), nums(), nums()
	local isAttr, can, was, init, forced = bytes(), bytes(), bytes(), bytes(), bytes() -- was = weapon set now, or -1
	local nl = 0
	for _, x in ipairs(r.nodes) do nl = nl + #x.links end
	local from_, adj = ints(n + 2), ints(nl + 1) -- the links of i are adj[from_[i]] .. adj[from_[i + 1] - 1]
	nl = 0
	local budget, cap = r.budget, r.per_set
	local up, floor, base, attrVal = r.ehp_up, r.ehp_floor, r.base_attrs, r.attr_value
	local need1, need2, need3 = r.need[1], r.need[2], r.need[3]
	local wasN = 0
	for i, x in ipairs(r.nodes) do
		v1[i], v2[i], ehp[i], was[i] = x.v1, x.v2, x.ehp, x.was
		isAttr[i], can[i] = x.attr and 1 or 0, x.can and 1 or 0
		str[i], dex[i], int[i] = x.str, x.dex, x.int
		worth[i] = x.attr and attrVal or x.v1 + x.v2 + up * x.ehp
		if x.was >= 0 then wasN = wasN + 1 end
		from_[i] = nl
		for _, id in ipairs(x.links) do if ix[id] then adj[nl] = ix[id]; nl = nl + 1 end end
	end
	from_[n + 1] = nl
	local start = ix[r.start]
	for _, id in ipairs(r.forced) do forced[ix[id]] = 1 end
	for _, id in ipairs(r.init) do init[ix[id]] = 1 end
	local groups = {}
	for k, g in ipairs(r.groups) do groups[k] = { loss = g.loss }; for j, id in ipairs(g.ids) do groups[k][j] = ix[id] end end

	-- A tree: has[i], the taken neighbours of each passive (the start counts), and the taken passives in order
	local function tree() return { has = bytes(), deg = bytes(), list = ints(), size = 0 } end
	local function copy(to, t)
		ffi.copy(to.has, t.has, n + 1); ffi.copy(to.deg, t.deg, n + 1); ffi.copy(to.list, t.list, 4 * (t.size + 1)); to.size = t.size
	end
	local function take(t, x)
		local L, k = t.list, t.size
		while k > 0 and L[k] > x do L[k + 1] = L[k]; k = k - 1 end
		L[k + 1] = x; t.size = t.size + 1; t.has[x] = 1
		for e = from_[x], from_[x + 1] - 1 do local y = adj[e]; t.deg[y] = t.deg[y] + 1 end
	end
	local function drop(t, x)
		local L, k = t.list, 1
		while L[k] ~= x do k = k + 1 end
		for j = k, t.size - 1 do L[j] = L[j + 1] end
		t.size = t.size - 1; t.has[x] = 0
		for e = from_[x], from_[x + 1] - 1 do local y = adj[e]; t.deg[y] = t.deg[y] - 1 end
	end

	local typ, left, deg, lock, keep = bytes(), bytes(), bytes(), bytes(), bytes() -- typ, lock and keep only hold for taken passives
	local vis, q, p, ends, mark = ints(), ints(), ints(), ints(4 * n + 4), 0 -- vis[i] == mark: seen in this walk
	-- Hands out the weapon set points from the branch ends inwards, giving up as little as possible.
	-- Anything behind a set 1 passive must be set 1 too.
	-- Keeps today's weapon set choices where the shared tree still joins up without them.
	local function hold(t)
		local T, L, m = t.has, t.list, t.size
		local a, b, size = 0, 0, 0
		for k = 1, m do
			local i = L[k]; local w = was[i]
			if w == 1 then a = a + 1; keep[i] = 1 elseif w == 2 then b = b + 1; keep[i] = 2 else size = size + 1; keep[i] = 0 end
		end
		mark = mark + 1
		local shared = mark
		vis[start] = shared; q[1] = start
		local h, tail = 1, 1
		while h <= tail do
			local x = q[h]; h = h + 1
			for e = from_[x], from_[x + 1] - 1 do
				local y = adj[e]
				if T[y] == 1 and keep[y] == 0 and vis[y] ~= shared then vis[y] = shared; size = size - 1; tail = tail + 1; q[tail] = y end
			end
		end
		if size ~= 0 then return 0, 0 end
		local got = 0
		for ty = 1, 2 do
			for k = 1, tail do p[k] = q[k] end
			local g, pt = 1, tail
			while g <= pt do
				local x = p[g]; g = g + 1
				for e = from_[x], from_[x + 1] - 1 do
					local y = adj[e]
					-- a held passive is never in the shared walk, so the same marks can be used for it
					if T[y] == 1 and keep[y] == ty and vis[y] ~= shared then vis[y] = shared; got = got + 1; pt = pt + 1; p[pt] = y end
				end
			end
		end
		if got ~= a + b then return 0, 0 end
		for k = 1, m do local i = L[k]; if keep[i] ~= 0 then left[i] = 0; typ[i] = keep[i] end end
		-- a shared passive that a held one hangs from can only follow it into the same set
		for k = 1, m do
			local i = L[k]; local ty = keep[i]
			if ty ~= 0 then for e = from_[i], from_[i + 1] - 1 do
				local y = adj[e]
				deg[y] = deg[y] - 1
				if left[y] == 1 and y ~= start then lock[y] = (lock[y] == 0 or lock[y] == ty) and ty or 3 end
			end end
		end
		return a, b
	end
	local holding, retype = r.hold, r.retype
	local function split(t)
		local L, m = t.list, t.size
		ffi.copy(left, t.has, n + 1); ffi.copy(deg, t.deg, n + 1)
		for k = 1, m do local i = L[k]; typ[i] = 0; lock[i] = 0 end
		left[start] = 1
		local ha, hb = 0, 0
		if holding then ha, hb = hold(t) end
		local ne = 0
		for k = 1, m do
			local i = L[k]
			if left[i] == 1 and deg[i] <= 1 and isAttr[i] == 0 and i ~= start then ne = ne + 1; ends[ne] = i end
		end
		local a, b = cap - ha, cap - hb
		while a + b > 0 do
			local bk, bt, bl, ke = 0, 0, 0, 0
			for k = 1, ne do
				local i = ends[k]
				if left[i] == 1 then
					ke = ke + 1; ends[ke] = i
					local l = lock[i]
					if a > 0 and l < 2 then local c = v2[i] - (was[i] == 1 and retype or 0); if bk == 0 or c < bl then bk, bt, bl = i, 1, c end end
					if b > 0 and l ~= 1 and l ~= 3 then local c = v1[i] - (was[i] == 2 and retype or 0); if bk == 0 or c < bl then bk, bt, bl = i, 2, c end end
				end
			end
			ne = ke
			if bk == 0 then return false end
			left[bk] = 0; typ[bk] = bt
			if bt == 1 then a = a - 1 else b = b - 1 end
			for e = from_[bk], from_[bk + 1] - 1 do
				local y = adj[e]
				if left[y] == 1 and y ~= start then
					deg[y] = deg[y] - 1
					lock[y] = (lock[y] == 0 or lock[y] == bt) and bt or 3
					if deg[y] <= 1 and isAttr[y] == 0 then ne = ne + 1; ends[ne] = y end
				end
			end
		end
		return true
	end
	local ehpNow1, ehpNow2, moveCost, maxMoves, step = r.ehp_now[1], r.ehp_now[2], r.move_cost, r.max_moves, r.step
	local function score(t)
		local T, L = t.has, t.list
		local v, e1, e2, a, b, c, na, moved, far = 0, 0, 0, base[1], base[2], base[3], 0, wasN, 0
		for k = 1, t.size do
			local i = L[k]
			local ty = typ[i]
			if isAttr[i] == 1 then na = na + 1 else
				if ty ~= 2 then v = v + v1[i]; e1 = e1 + ehp[i] end
				if ty ~= 1 then v = v + v2[i]; e2 = e2 + ehp[i] end
				if ty == 0 then a = a + str[i]; b = b + dex[i]; c = c + int[i] end
			end
			if was[i] == ty then moved = moved - 1 end
			if init[i] == 0 then far = far + 1 end
		end
		local e = math.min(e1 - ehpNow1, e2 - ehpNow2) -- health is that of the weaker weapon set
		for k = 1, #groups do
			local g, has = groups[k], false
			for j = 1, #g do if T[g[j]] == 1 then has = true; break end end
			if not has then v = v - g.loss end
		end
		local short = ceil(max(0, need1 - a) / 5) + ceil(max(0, need2 - b) / 5) + ceil(max(0, need3 - c) / 5)
		return v + attrVal * max(0, na - short) - 15 * max(0, short - na) + (e >= floor and up * e or up * floor - 4 * (floor - e))
			- moveCost * moved - 50 * max(0, moved - maxMoves) - 5 * max(0, far - step)
	end
	local good = {}
	for i = 1, n do if can[i] == 1 and init[i] == 0 and (max(v1[i], v2[i]) > 0.7 or ehp[i] > 2) then good[#good + 1] = i end end
	local S, T, bestS = tree(), tree(), tree()
	for e = from_[start], from_[start + 1] - 1 do local y = adj[e]; S.deg[y] = S.deg[y] + 1 end
	for i = 1, n do if init[i] == 1 then take(S, i) end end
	local fits = split(S)
	if #good == 0 or not fits then return { trees = {}, none = not fits } end
	local s = score(S)
	local from, best = s, s
	copy(bestS, S)
	local seen, pool = {}, {}
	local par, prot, reached = ints(), ints(), ints() -- reached[i] and prot[i] == it: true in this step
	local iters = r.iters
	-- The way from tg back to the tree, looking at links in a random order. Returns false if it is too long or there is none.
	local function join(tg, it)
		local has, h, tail, hit = T.has, 1, 1, 0
		q[1] = tg; par[tg] = 0; reached[tg] = it
		while h <= tail do
			local x = q[h]; h = h + 1
			if has[x] == 1 or x == start then hit = x; break end
			local f = from_[x]; local d = from_[x + 1] - f
			local o = rnd(d)
			for k = 1, d do
				local y = adj[f + (k + o) % d]
				if reached[y] ~= it and (has[y] == 1 or can[y] == 1 or y == start) then reached[y] = it; par[y] = x; tail = tail + 1; q[tail] = y end
			end
		end
		if hit == 0 then return false end
		local x, len = par[hit], 0
		while x ~= 0 do take(T, x); prot[x] = it; len = len + 1; x = par[x] end
		return len <= 9
	end
	local function joined() -- loops can leave an island behind, so check that the whole tree joins up
		local has, h, tail = T.has, 1, 1
		mark = mark + 1
		vis[start] = mark; q[1] = start
		while h <= tail do
			local x = q[h]; h = h + 1
			for e = from_[x], from_[x + 1] - 1 do local y = adj[e]; if has[y] == 1 and vis[y] ~= mark then vis[y] = mark; tail = tail + 1; q[tail] = y end end
		end
		return tail - 1 == T.size
	end
	local function trim(it) -- drops one cheap end passive, or now and then one from a loop, which has no ends
		local L, d, loops = T.list, T.deg, rnd() < 0.3
		for _ = 1, 4 do
			local bi, bv = 0, 0
			for k = 1, T.size do
				local i = L[k]
				if (d[i] <= 1 or loops and d[i] == 2) and forced[i] == 0 and prot[i] ~= it then
					local w = worth[i] + rnd() * 3
					if bi == 0 or w < bv then bi, bv = i, w end
				end
			end
			if bi == 0 then return false end
			local inside = d[bi] == 2
			drop(T, bi)
			if not inside or joined() then return true end
			take(T, bi); prot[bi] = it -- it held the tree together
		end
		return false
	end
	local function grow() -- takes one good neighbour
		local L, has, bi, bv = T.list, T.has, 0, 0
		for k = 1, T.size do
			local i = L[k]
			for e = from_[i], from_[i + 1] - 1 do
				local y = adj[e]
				if has[y] == 0 and can[y] == 1 and y ~= start then
					local w = worth[y] + rnd() * 2
					if bi == 0 or w > bv then bi, bv = y, w end
				end
			end
		end
		if bi == 0 then return false end
		take(T, bi)
		return true
	end
	for it = 1, iters do
		local temp = 5 * (1 - it / iters) ^ 2 + 0.05
		if rnd() < 0.002 then copy(S, bestS); s = best end
		local add, tg = rnd() < 0.75, 0
		if add then tg = good[rnd(#good)] end
		if not add or S.has[tg] == 0 then
			copy(T, S)
			if not add or join(tg, it) then
				local k = T.size - budget
				if not add then k = k + rnd(1, 4) end
				while k > 0 and trim(it) do k = k - 1 end
				while T.size < budget and grow() do end
				if T.size == budget and joined() and split(T) then
					local z = score(T)
					if z > s or rnd() < exp((z - s) / temp) then
						S, T, s = T, S, z
						if z > best - 5 then
							local ids, a, b = {}, {}, {}
							for j = 1, S.size do local i = S.list[j]; local id = r.nodes[i].id; ids[#ids + 1] = id; if typ[i] == 1 then a[#a + 1] = id elseif typ[i] == 2 then b[#b + 1] = id end end
							table.sort(ids); table.sort(a); table.sort(b)
							local key = table.concat(ids, ",")
							if not seen[key] then seen[key] = true; pool[#pool + 1] = { s = z, nodes = ids, set1 = a, set2 = b, key = key } end
						end
						if z > best + 1e-9 then best = z; copy(bestS, S) end
					end
				end
			end
		end
	end
	table.sort(pool, function(a, b) if a.s ~= b.s then return a.s > b.s end return a.key < b.key end)
	local trees = {}
	for i = 1, math.min(#pool, r.keep) do trees[i] = pool[i]; trees[i].key = nil end
	return { trees = trees, best = best, from = from }
end
