"""Which gear the market, the trade searches and the full set work on, taken from what the character wears."""
import character as C

NAMES = {"Weapon 1": "weapon", "Weapon 2": "off-hand", "Weapon 1 Swap": "weapon-2", "Weapon 2 Swap": "off-hand-2", "Helmet": "helmet", "Body Armour": "body-armour", "Gloves": "gloves", "Boots": "boots", "Amulet": "amulet", "Ring 1": "ring-1", "Ring 2": "ring-2", "Belt": "belt", "Jewel": "jewels"}
# item type: (name in Path of Building's list of trade stats, category on the trade site)
TRADE = {"Quiver": ("Quiver", "armour.quiver"), "Shield": ("Shield", "armour.shield"), "Targe": ("Targe", "armour.focus"), "Tower Shield": ("TowerShield", "armour.towershield"), "Crest Shield": ("CrestShield", "armour.crestshield"), "Buckler": ("Buckler", "armour.buckler"), "Focus": ("Focus", "armour.focus"),
         "Bow": ("Bow", "weapon.bow"), "Crossbow": ("Crossbow", "weapon.crossbow"), "Trap": ("Trap", "weapon.trap"), "Talisman": ("Talisman", "weapon.talisman"), "Quarterstaff": ("Quarterstaff", "weapon.warstaff"), "Staff": ("Staff", "weapon.staff"), "Two Hand Sword": ("2HSword", "weapon.twosword"), "Two Hand Axe": ("2HAxe", "weapon.twoaxe"), "Two Hand Mace": ("2HMace", "weapon.twomace"),
         "One Hand Sword": ("1HSword", "weapon.onesword"), "Spear": ("Spear", "weapon.spear"), "Flail": ("Flail", "weapon.flail"), "One Hand Axe": ("1HAxe", "weapon.oneaxe"), "One Hand Mace": ("1HMace", "weapon.onemace"), "Sceptre": ("Sceptre", "weapon.sceptre"), "Wand": ("Wand", "weapon.wand"), "Dagger": ("Dagger", "weapon.dagger"), "Claw": ("Claw", "weapon.claw"),
         "Body Armour": ("Chest", "armour.chest"), "Helmet": ("Helmet", "armour.helmet"), "Gloves": ("Gloves", "armour.gloves"), "Boots": ("Boots", "armour.boots"), "Amulet": ("Amulet", "accessory.amulet"), "Ring": ("Ring", "accessory.ring"), "Belt": ("Belt", "accessory.belt"), "Jewel": ("BaseJewel", "jewel")}


class Place:
    """One market file: the slot, the item type that belongs there, and what to call it."""
    def __init__(self, slot, kind, title): self.slot, self.kind, self.title = slot, kind, title


def places(state, gear):
    """{file name: Place}. Weapons and off-hands count when something is worn there. Another type can be set under gear.types."""
    types, out = gear.get("types", {}), {}
    for slot, f in NAMES.items():
        if slot in C.LABEL:
            kind = types.get(f) or state.kind(slot)
            if not kind: continue
            if kind not in TRADE: raise SystemExit(f"error: gear.types has an unknown item type '{kind}'. There are: " + ", ".join(TRADE))
            out[f] = Place(slot, kind, kind + (", weapon set 2" if slot.endswith("Swap") else ""))
        else: kind = "Ring" if slot.startswith("Ring") else slot; out[f] = Place(slot, kind, slot)
    return out


def limit(gear, f):
    """Most to pay in Exalted, or None."""
    return gear.get("limits", {}).get(f) or gear.get("limit") or None


def charms(state): return sum(s.startswith("Charm") for s in state.worn)


def weapon(state, gear):
    """What fullset.Search has to know about the weapons: "two", "shared" or "one". A build that wears one weapon in both sets may keep doing that, unless share_weapon = false."""
    a, b = state.worn.get("Weapon 1"), state.worn.get("Weapon 1 Swap"); return "two" if not a or a != b else "shared" if gear.get("share_weapon", True) else "one"
