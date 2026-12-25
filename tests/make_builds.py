"""Makes the small test builds in tests/builds: one made-up level 40 character per class, with plain gear and about 25 passives. They are nobody's character.
Run it again after a Path of Building update: python3 tests/make_builds.py"""
import os, sys, tempfile
from pathlib import Path
from xml.sax.saxutils import escape
HERE = Path(__file__).resolve().parent; os.environ["MINMAX_MY"] = tempfile.mkdtemp()
sys.path.insert(0, str(HERE.parent / "tool"))
import argparse, minmax as M, character as C

ATTACK = ["Adds 10 to 20 Physical Damage", "10% increased Attack Speed", "+15 to Strength", "+15 to Dexterity", "+15 to Intelligence"]
SPELL = ["60% increased Spell Damage", "10% increased Cast Speed", "+15 to Intelligence", "+15 to Strength"]
# class: (id in Path of Building, gear by slot, skills as (name, level, supports, weapon set or 0))
BUILDS = {
    "witch": (1, {"Weapon 1": ("Clasped Sceptre", ["+20 to Spirit", "+15 to Intelligence"])}, [("Skeletal Arsonist", 5, [], 0), ("Contagion", 9, [], 0), ("Detonate Dead", 9, [], 0)]),
    "ranger": (2, {"Weapon 1": ("Cultist Bow", ATTACK), "Weapon 2": ("Blunt Quiver", ["10% increased Attack Speed"])}, [("Lightning Arrow", 9, ["Scattershot"], 0), ("Lightning Rod", 9, [], 0), ("Snipe", 9, [], 0)]),
    "duelist": (3, {"Weapon 1": ("Flourished Longsword", ATTACK)}, [("Perforate", 9, [], 0), ("Cyclone", 9, [], 0)]),
    "shadow": (4, {"Weapon 1": ("Obsidian Dagger", ATTACK), "Weapon 2": ("Ringed Buckler", ["+30 to maximum Life"])}, [("Viper Strike", 9, [], 0), ("Ethereal Knives", 9, [], 0)]),
    "warrior": (6, {"Weapon 1": ("Leaden Greathammer", ATTACK)}, [("Boneshatter", 9, [], 0), ("Rolling Slam", 9, [], 0), ("Shockwave Totem", 9, [], 0)]),
    "sorceress": (7, {"Weapon 1": ("Acrid Wand", SPELL), "Weapon 2": ("Plumed Focus", ["+30 to maximum Mana"])}, [("Spark", 9, ["Controlled Destruction"], 0), ("Arc", 9, [], 0), ("Orb of Storms", 9, [], 0)]),
    "huntress": (8, {"Weapon 1": ("Barbed Spear", ATTACK), "Weapon 2": ("Ringed Buckler", ["+30 to maximum Life"]), "Weapon 1 Swap": ("Cultist Bow", ATTACK)}, [("Lightning Spear", 9, [], 1), ("Whirling Slash", 9, [], 0), ("Lightning Arrow", 9, [], 0)]),
    "mercenary": (9, {"Weapon 1": ("Bombard Crossbow", ATTACK)}, [("Explosive Grenade", 9, [], 0), ("Fragmentation Rounds", 9, [], 0)]),
    "monk": (10, {"Weapon 1": ("Slicing Quarterstaff", ATTACK)}, [("Tempest Flurry", 9, [], 0), ("Falling Thunder", 9, [], 0), ("Ice Strike", 9, [], 0)]),
    "druid": (11, {"Weapon 1": ("Rabid Talisman", ATTACK), "Weapon 1 Swap": ("Rabid Talisman", SPELL + ["Adds 5 to 9 Fire Damage"])}, [("Lunar Assault", 9, [], 1), ("Rolling Magma", 9, [], 2), ("Pounce", 9, [], 1)]),
}
REST = {"Helmet": ("Warrior Greathelm", ["+40 to maximum Life", "+20% to Fire Resistance", "+20 to Strength"]), "Body Armour": ("Sacrificial Mantle", ["+60 to maximum Life", "+20% to Cold Resistance"]), "Gloves": ("Doubled Gauntlets", ["+20 to Dexterity", "+30 to maximum Life"]),
        "Boots": ("Feathered Sandals", ["15% increased Movement Speed", "+20% to Lightning Resistance"]), "Amulet": ("Gold Amulet", ["+25 to Intelligence", "+20 to Strength"]), "Belt": ("Forking Belt", ["+40 to maximum Life"]),
        "Ring 1": ("Prismatic Ring", ["+25 to Dexterity"]), "Ring 2": ("Prismatic Ring", ["+20 to Intelligence"])}


def xml(cid, name, gear, gems, skills):
    items = {**gear, **REST}; I, S = [], []
    for n, (slot, (base, mods)) in enumerate(items.items(), 1):
        I.append(f'<Item id="{n}">\n' + escape("\n".join(["Rarity: RARE", f"Test {slot}", base, "Implicits: 0", *mods])) + "\n</Item>"); S.append(f'<Slot itemId="{n}" name="{slot}"/>')
    gem = lambda g, lv: f'<Gem count="1" enabled="true" enableGlobal1="true" enableGlobal2="true" level="{lv}" nameSpec="{escape(g)}" quality="0"/>'
    K = "".join(f'<Skill enabled="true" mainActiveSkill="1" set1="{str(ws != 2).lower()}" set2="{str(ws != 1).lower()}" set3="true">' + gem(g, lv) + "".join(gem(x, 1) for x in sup) + "</Skill>" for g, lv, sup, ws in skills)
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<PathOfBuilding2><Build ascendClassName="None" characterLevelAutoMode="false" className="{name.title()}" level="40" mainSocketGroup="1" targetVersion="0_1" viewMode="IMPORT"></Build>'
            f'<Skills activeSkillSet="1"><SkillSet id="1">{K}</SkillSet></Skills><Tree activeSpec="1"><Spec ascendClassId="0" classId="{cid}" classInternalId="{cid}" nodes="" treeVersion="{TREE}"></Spec></Tree>'
            f'<Items activeItemSet="1">{"".join(I)}<ItemSet id="1">{"".join(S)}</ItemSet></Items></PathOfBuilding2>')


TREE = max((p.name for p in (M.POB / "src/TreeData").iterdir() if p.name[0].isdigit()), key=lambda v: [int(x) for x in v.split("_")])


def main():
    a = argparse.Namespace(workers=4, no_cache=True); t = M.Tool(a); (HERE / "builds").mkdir(exist_ok=True)
    for name, (cid, gear, skills) in BUILDS.items():
        x = xml(cid, name, gear, None, skills); c = M.Context(x, {}, {}, {}); G = {n["id"]: n for n in t.ask(c, "graph", reach=9)["nodes"]}
        near = sorted((n for n in G.values() if not n["alloc"] and n["type"] == "Notable"), key=lambda n: n["id"]); have = {i for i, n in G.items() if n["alloc"]}; took = []
        for goal in near:   # the first notables that fit in 25 points
            prev = {i: None for i in sorted(have)}; q = list(prev)
            for i in q:
                for j in G[i]["links"]:
                    if j in G and j not in prev and not G[j]["fixed"]: prev[j] = i; q.append(j)
            L, i = [], goal["id"]
            while i is not None and i not in have and i in prev: L.append(i); i = prev[i]
            if goal["id"] in prev and len(took) + len(L) <= 25: took += L; have |= set(L)
        k = dict(str=1, dex=2, int=3); at = {str(i): 1 + n % 3 for n, i in enumerate(i for i in took if G[i]["attr"])}
        out = t.ask(c, "export", tree=dict(nodes=took, set1=[], set2=[], attrs=at), clear={})["xml"]
        (HERE / "builds" / f"{name}.xml").write_text(out, "utf-8"); info = t.ask(M.Context(out, {}, {}, {}), "info"); print(f"{name}: {len(took)} passives, {', '.join(g['gem'] for g in info['groups'])}")
    t.footer()


if __name__ == "__main__": main()
