"""Puts Path of Building and LuaJIT into vendor/, at the versions in engine/versions.json. Every command calls `ensure`, so nobody has to run setup by hand."""
import hashlib, json, os, platform, shutil, subprocess, sys, time, urllib.request
from pathlib import Path
import paths

PINS = json.loads((paths.ENGINE / "versions.json").read_text("utf-8"))
POB_URL, LUAJIT_URL = "https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2.git", "https://github.com/LuaJIT/LuaJIT.git"
RELEASE = f"https://github.com/aselhid/poe2-minmax/releases/download/luajit-{PINS['luajit'][:12]}/"
# Old passive trees, pictures and the app's own program files are 9/10 of the download, and no calculation reads them
SPARSE = ["/*", "!/src/TreeData/0_*/", "!/src/Export/", "!/src/Assets/", "!/spec/", "!/docs/", "!*.png", "!*.jpg", "!*.webp", "!*.zst", "!*.dds", "!*.dll", "!*.exe", "!*.ttf", "!*.tgf"]
STAMP = paths.LUAJIT.parent / "version.txt"


def system():
    """Which prebuilt LuaJIT this computer needs, such as macos-arm64."""
    m = "x86_64" if os.name == "nt" else platform.machine().lower(); return f"{dict(Darwin='macos', Windows='windows').get(platform.system(), platform.system().lower())}-{'arm64' if m in ('arm64', 'aarch64') else 'x86_64' if m in ('x86_64', 'amd64') else m}"


def run(*cmd, cwd=None, env=None):
    r = subprocess.run([str(c) for c in cmd], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode: raise RuntimeError(f"{' '.join(map(str, cmd[:3]))} failed: " + (r.stderr.strip() or r.stdout.strip() or "no message")[-600:])
    return r.stdout


def need(tool, why):
    if not shutil.which(tool): raise SystemExit(f"error: {why} needs {tool}. Install it from " + dict(git="https://git-scm.com/downloads").get(tool, "your package manager") + " and run this again")


def pob_ready():
    h = paths.POB / ".git/HEAD"; return h.exists() and h.read_text("utf-8").strip() == PINS["pob"] and (paths.POB / "src/HeadlessWrapper.lua").exists()


def luajit_ready(): return paths.LUAJIT.exists() and STAMP.exists() and STAMP.read_text("utf-8").strip() == PINS["luajit"]


def get_pob(say):
    need("git", "downloading Path of Building"); d = paths.POB; g = lambda *a: run("git", "-C", d, *a); say("Downloading Path of Building (about 25 MB)")
    if not (d / ".git").exists(): d.mkdir(parents=True, exist_ok=True); run("git", "init", "-q", d)
    g("config", "core.autocrlf", "false"); g("config", "core.longpaths", "true"); g("config", "advice.detachedHead", "false")
    if "origin" not in g("remote").split(): g("remote", "add", "origin", POB_URL)
    g("remote", "set-url", "origin", POB_URL)
    g("config", "remote.origin.promisor", "true"); g("config", "remote.origin.partialclonefilter", "blob:none"); g("config", "core.sparseCheckout", "true"); g("config", "core.sparseCheckoutCone", "false")
    (d / ".git/info").mkdir(exist_ok=True); (d / ".git/info/sparse-checkout").write_text("\n".join(SPARSE) + "\n", "utf-8", newline="\n")
    g("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", PINS["pob"]); g("checkout", "-q", "--force", "--detach", PINS["pob"])


def download(url, to):
    if shutil.which("curl"): run("curl", "-fsSL", "--retry", "3", "-o", to, url)   # Python on a Mac often has no certificates of its own
    else:
        with urllib.request.urlopen(url, timeout=60) as r: to.write_bytes(r.read())


def get_luajit(say):
    d = paths.LUAJIT.parent; d.mkdir(parents=True, exist_ok=True); name = system(); want = PINS["luajit_builds"].get(name); why = f"there is no ready-made LuaJIT for {name}"
    if want:
        say("Downloading LuaJIT (1 MB)"); tmp = d / "download.tmp"; local = os.environ.get("MINMAX_LUAJIT_DIR")
        try:
            if local: shutil.copy(Path(local) / want["file"], tmp)
            else: download(RELEASE + want["file"], tmp)
            if hashlib.sha256(tmp.read_bytes()).hexdigest() != want["sha256"]: raise RuntimeError("the file is not the one this repo expects")
            tmp.chmod(0o755); os.replace(tmp, paths.LUAJIT); works(); STAMP.write_text(PINS["luajit"] + "\n", "utf-8"); return
        except (OSError, RuntimeError) as e: why = f"the ready-made LuaJIT did not work ({e})"
        finally: tmp.unlink(missing_ok=True)
    if os.name == "nt": raise SystemExit(f"error: {why}. Check the connection and run ./minmax setup again")
    if not shutil.which("make") or not (shutil.which("cc") or shutil.which("gcc")): raise SystemExit(f"error: {why}, and building it needs a C compiler and make. " + ("Run: xcode-select --install" if sys.platform == "darwin" else "On Debian or Ubuntu: sudo apt install build-essential"))
    say(f"Building LuaJIT here, because {why}"); src = d.parent / "luajit-source"; build(src); shutil.copy(src / "src/luajit", paths.LUAJIT); works(); STAMP.write_text(PINS["luajit"] + "\n", "utf-8"); shutil.rmtree(src, ignore_errors=True)


def build(src):
    need("git", "downloading LuaJIT"); src.mkdir(parents=True, exist_ok=True)
    if not (src / ".git").exists(): run("git", "init", "-q", src)
    run("git", "-C", src, "fetch", "-q", "--depth", "1", LUAJIT_URL, PINS["luajit"]); run("git", "-C", src, "checkout", "-q", "--force", PINS["luajit"])
    env = dict(os.environ, **({"MACOSX_DEPLOYMENT_TARGET": "12.0"} if sys.platform == "darwin" else {})); run("make", f"-j{os.cpu_count() or 2}", cwd=src, env=env)


def works():
    if "ok" not in run(paths.LUAJIT, "-e", "assert(jit.status()) print('ok')"): raise RuntimeError("it does not run")


def ensure(say=lambda x: print(x + " ...", file=sys.stderr, flush=True)):
    if pob_ready() and luajit_ready(): return False
    lock = paths.ROOT / "vendor/setup.lock"; lock.parent.mkdir(exist_ok=True); t = time.time()
    while True:   # one download at a time, also when several commands start together
        try: lock.mkdir(); break
        except FileExistsError:
            if pob_ready() and luajit_ready(): return True
            if time.time() - t > 600: raise SystemExit("error: another setup seems to be stuck. If none is running, delete vendor/setup.lock and try again")
            time.sleep(.5)
    try:
        if not pob_ready(): get_pob(say)
        if not luajit_ready(): get_luajit(say)
    except RuntimeError as e: raise SystemExit(f"error: setup stopped. {e}")
    finally: lock.rmdir()
    return True


def cmd_setup():
    t = time.time(); new = ensure(); print(f"Path of Building {PINS['pob'][:10]} and LuaJIT are ready" + (f" ({time.time() - t:.0f} s)" if new else ", nothing to do"))
    print("Next: ./minmax start CODE, with a Path of Building code" if not paths.names() else f"Working on {paths.active() or 'no character yet, pick one with ./minmax use NAME'}")


def cmd_update():
    need("git", "updating"); old = run("git", "-C", paths.ROOT, "rev-parse", "HEAD").strip()
    try: run("git", "-C", paths.ROOT, "pull", "-q", "--ff-only")
    except RuntimeError as e: raise SystemExit(f"error: {e}")
    new = run("git", "-C", paths.ROOT, "rev-parse", "HEAD").strip(); print("This repo is up to date" if old == new else "Updated:\n" + run("git", "-C", paths.ROOT, "log", "--format=  %s", f"{old}..{new}").rstrip(), flush=True)
    sys.exit(subprocess.call([sys.executable, "-X", "utf8", str(paths.ROOT / "tool/minmax.py"), "setup"]))   # the new code reads the new versions
