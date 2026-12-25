"""The tree search must be able to give back passives that form a loop: they have no loose end to start from."""
import subprocess, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tool"))
import minmax as M

# 1 is the start. 2-3-4 is a loop of worthless passives with both ends on the start, 5-6-7 a branch of good ones
LUA = """
local OPS = {}; loadfile("%s/search.lua")(OPS)
local function n(id, v, was, links) return { id = id, links = links, v1 = v, v2 = v, ehp = 0, attr = false, str = 0, dex = 0, int = 0, was = was, can = id ~= 1 } end
local r = OPS.search({ seed = 1, nodes = { n(1, 0, -1, { 2, 4, 5 }), n(2, 0, 0, { 1, 3 }), n(3, 0, 0, { 2, 4 }), n(4, 0, 0, { 1, 3 }), n(5, 5, -1, { 1, 6 }), n(6, 5, -1, { 5, 7 }), n(7, 5, -1, { 6 }) },
  groups = {}, start = 1, forced = {}, init = { 2, 3, 4 }, budget = 3, per_set = 0, ehp_up = .25, ehp_floor = -1000, ehp_now = { 0, 0 }, max_moves = 9, move_cost = .3, step = 9,
  need = { 0, 0, 0 }, base_attrs = { 0, 0, 0 }, attr_value = 0, iters = 2000, keep = 5, hold = true, retype = 3 })
print(table.concat(r.trees[1].nodes, ","))
"""


class Loop(unittest.TestCase):
    def test_gives_back_a_loop(self):
        r = subprocess.run([str(M.LUAJIT), "-e", LUA % M.ENGINE.as_posix()], capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "5,6,7", r.stderr)


if __name__ == "__main__": unittest.main()
