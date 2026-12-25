-- Stand-in for the luautf8 C module. Headless PoB only uses it to put thousands
-- separators into numbers and in the text box widget, so plain byte strings are enough.
local M = setmetatable({}, { __index = string })
function M.next(s, i, step) i = (i or 0) + (step or 1); if i >= 1 and i <= #s + 1 then return i end end
return M
