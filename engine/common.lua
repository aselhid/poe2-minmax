-- Loads a decoded PoB build into the headless engine. Run with cwd = PathOfBuilding-PoE2/src.
dofile("HeadlessWrapper.lua")
json = require("dkjson")
function readFile(p) local f = assert(io.open(p, "rb")); local s = f:read("*a"); f:close(); return s end
function writeFile(p, s) local f = assert(io.open(p, "wb")); f:write(s); f:close() end
CFG = json.decode(readFile(os.getenv("GEAR_CONFIG")))
-- Config paths may be relative to the config file. Without "build", the gear-scoring build next to this script is used.
local function abs(p) return (p:match("^/") or p:match("^%a:")) and p or (os.getenv("GEAR_CONFIG_DIR") or ".") .. "/" .. p end
CFG.build = CFG.build and abs(CFG.build) or os.getenv("GEAR_DIR") .. "/loop-gear-build.xml"
for _, k in ipairs{ "candidates", "out" } do if CFG[k] then CFG[k] = abs(CFG[k]) end end
loadBuildFromXML(readFile(CFG.build), "build")
function rebuild() build.buildFlag = true; runCallback("OnFrame") end
if CFG.mainSocketGroup then build.mainSocketGroup = CFG.mainSocketGroup end
rebuild(); rebuild()
itemsTab = build.itemsTab
SLOTS = CFG.slots or { "Weapon 1", "Helmet", "Body Armour", "Gloves", "Boots", "Amulet", "Ring 1", "Ring 2", "Belt" }
