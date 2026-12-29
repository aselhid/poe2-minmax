"""Where everything lives. The player's own files are all under my/, one folder per character."""
import os, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE, POB, RULES, TEMPLATES = ROOT / "engine", ROOT / "vendor/pob", ROOT / "rules", ROOT / "templates"
LUAJIT = ROOT / "vendor/luajit" / ("luajit.exe" if os.name == "nt" else "luajit")
MY = Path(os.environ.get("MINMAX_MY") or ROOT / "my").resolve()
PICK = None   # for a command that looks at several characters
CACHE, LOOKUPS, ACTIVE = MY / "cache", MY / "lookups.json", MY / "active.txt"


def names(): return sorted(p.parent.name for p in MY.glob("*/character.toml"))


def active():
    """The character every command works on, or None."""
    if PICK: return PICK
    n = ACTIVE.read_text("utf-8").strip() if ACTIVE.exists() else ""
    return n if n in names() else (names() or [None])[0] if len(names()) == 1 else None


def tidy(name):
    n = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return n if n and n != "cache" else "character"


def use(name): MY.mkdir(parents=True, exist_ok=True); ACTIVE.write_text(name + "\n", "utf-8")


def home(name=None):
    n = name or active()
    if not n: raise SystemExit("error: " + ("several characters, pick one: ./minmax use NAME. There are: " + ", ".join(names()) if names() else "no character yet. Start with: ./minmax start CODE (a Path of Building code, or a file with one)"))
    return MY / n


def shown(p):
    """A path as the player sees it."""
    try: return Path(p).relative_to(ROOT).as_posix()
    except ValueError: return str(p)
