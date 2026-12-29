"""Turns text you copied by hand (a results page, or single items) into items PoB can score. It never touches the trade site."""
import re

CUR = {"exalted": "exalted", "divine": "divine", "chaos": "chaos", "regal": "regal", "alch": "alchemy", "alchemy": "alchemy", "vaal": "vaal", "annul": "annulment",
       "annulment": "annulment", "aug": "augmentation", "augmentation": "augmentation", "transmutation": "transmutation", "transmute": "transmutation", "mirror": "mirror", "chance": "chance"}
PRICE = re.compile(r"(?:~(?:price|b/o)\s+)?(\d[\d,]*(?:\.\d+)?)\s*[x×]?\s*(" + "|".join(sorted(CUR, key=len, reverse=True)) + r")(?:\b|(?=[A-Z]))", re.I)  # the page copies as "1×exaltedExalted Orb"
SHOWN = re.compile(r"^(\d[\d,]*(?:\.\d+)?)\s*×\s*([a-z][a-z-]*?)-?(?=[A-Z]|$)", re.M)  # the asking price line, in any currency
NOTE = re.compile(r"^~(?:price|b/o)\s+(\d[\d,]*(?:\.\d+)?)\s+([a-z][a-z-]*)", re.M | re.I)   # the seller's own note


# lines with a colon that are no stats
HEAD = re.compile(r"\s*(Item Class|Rarity|Requires|Requirements?|Level|Str(ength)?|Dex(terity)?|Int(elligence)?|Item Level|Sockets|Rune|Quality\b.*|Armour|Evasion( Rating)?|Energy Shield|Ward|Runic Ward|Block( chance)?|Spirit|(\w+ )?Damage|Critical Hit Chance|Attacks per Second|Reload Time|Weapon Range|Limited to|Radius|Charm Slots|Note|Fee|Stack Size|Unique ID|LevelReq|Crafted|Prefix|Suffix|Implicits|Unidentified|Corrupted)\s*:", re.I)


def clean(line):
    l = line.replace("\u00a0", " ").replace("−", "-").replace("–", "-").replace("—", "-").strip()
    l = re.sub(r"^(?:[PSRC]\d*(?:\s*\+\s*[PSRC]\d*)*\s+)(?=[+\-\dA-Z])", "", l)   # affix tier label in front of the mod
    l = re.sub(r"\s*\[[^\]]*\]", "", l)                                             # tier ranges in brackets
    l = re.sub(r"(?<=\d)\(\d[\d.]*-\d[\d.]*\)", "", l)                              # rolls such as 45(40-49)%
    return re.sub(r"\s*\((?:implicit|rune|enchant|crafted|fractured|desecrated|augmented)\)$", "", l, flags=re.I).strip()


def price_of(lines):
    """(amount, currency) or None. The asking price wins over the seller's note. A mod such as "Adds 5 to 9 Chaos Damage" is never a price."""
    text = "\n".join(lines)
    m = SHOWN.search(text) or NOTE.search(text) or next((x for x in map(PRICE.fullmatch, lines) if x), None)
    return (float(m[1].replace(",", "")), CUR.get(m[2].lower(), m[2].lower())) if m else None


def parse(text, ask):
    """ask(lines) says which lines are bases or mods. Returns one dict per item, in page order."""
    L = [x for x in (clean(l) for l in text.splitlines()) if x and not re.fullmatch(r"-{3,}", x)]
    kind = ask(L) if L else []
    starts = [i for i, k in enumerate(kind) if k.get("base")]
    # "Voltfang Talisman" can be repeated right after itself as the name of an unidentified or normal item
    starts = [i for j, i in enumerate(starts) if not (j and i - starts[j - 1] == 1)]
    items = []
    for j, i in enumerate(starts):
        end = starts[j + 1] - 1 if j + 1 < len(starts) else len(L)
        body, kinds = L[i + 1:end], kind[i + 1:end]
        it = dict(base=kind[i]["base"], type=kind[i]["type"], name=L[i - 1] if i and L[i] == kind[i]["base"] and ":" not in L[i - 1] else L[i], mods=[], unknown=[], shown={}, corrupted=False)
        it["price"] = price_of(L[i:end + (j + 1 == len(starts))])
        it["instant"] = any(re.match(r"Fee:\s*\d", l) for l in L[i:end + (j + 1 == len(starts))])  # only instant buyout listings show a gold fee
        joined = " ".join(body)
        for key, rx in dict(quality=r"Quality(?: \([^)]*\))?:\s*\+?(\d+)", phys=r"Physical Damage:\s*(\d+)\s*-\s*(\d+)", aps=r"Attacks per Second:\s*([\d.]+)", level=r"(?:Requires:?|Requirements:?)\s*Level:?\s*(\d+)",
                            armour=r"\bArmour:\s*([\d,]+)", es=r"Energy Shield:\s*([\d,]+)", evasion=r"Evasion(?: Rating)?:\s*([\d,]+)").items():
            m = re.search(rx, joined)
            if m: it["shown"][key] = [float(x.replace(",", "")) for x in m.groups()]
        if holes := next((l for l in body if l.startswith("Sockets:")), None): it["shown"]["sockets"] = [len(re.findall(r"\bS\b", holes))]
        for l, k in zip(body, kinds):
            if l.lower() == "corrupted": it["corrupted"] = True
            elif l.startswith("Grants Skill:") and not k.get("mod"): it["unknown"].append(l)
            elif ":" in l and not l.startswith("Bonded") and not (l.startswith("Grants Skill:") and k.get("mod")): continue
            elif PRICE.search(l) and not k.get("mod"): continue
            elif k.get("mod"): it["mods"].append(l)
            elif re.search(r"\d", l) and re.search(r"%|\bto\b|increased|reduced|Gain|Adds|\+\d", l) and not re.search(r"\bago\b", l): it["unknown"].append(l)
        q = it["shown"].get("quality", [0])[0]
        it["text"] = "\n".join(["Rarity: RARE", re.sub(r"[^\w' -]", "", it["name"])[:40] or "Item", it["base"], f"Quality: {q:.0f}", "Implicits: 0"] + it["mods"])
        if it["mods"] or it["price"]: items.append(it)  # the search box at the top of the page can hold a base name too
    return items
