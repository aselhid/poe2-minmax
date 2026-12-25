-- Prints the trade stats that can roll on each kind of item as JSON lines. usage: luajit trade-mods.lua QueryMods.lua
local q = function(s) return '"' .. tostring(s):gsub('[\\"]', '\\%0'):gsub("\n", "\\n") .. '"' end
for _, group in pairs(dofile(arg[1])) do for _, m in pairs(group) do
	local on = {}
	for k, v in pairs(m) do if type(v) == "table" and v.min then on[#on + 1] = q(k) .. ":[" .. m[k].min .. "," .. m[k].max .. "]" end end
	if #on > 0 then
		local s = m.specialCaseData or {}
		print("{" .. '"id":' .. q(m.tradeMod.id) .. ',"text":' .. q(s.overrideModLine or m.tradeMod.text) .. ',"plus":' .. tostring(m.usePositiveSign == true) .. ',"on":{' .. table.concat(on, ",") .. "}}")
	end
end end
