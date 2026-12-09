"""New releases of Moseng's Hassan on GitHub.

A Houdini with a UI asks once a session (GitHub at most every six hours; the
answer is kept in ~/.moseng_hassan/update.json) for the latest release of
ansanclay/Backpack-for-Houdini. When it is newer than this Hassan (the
"version" in package.json), a dialog says so, with the release notes under
Details. Moseng's Backpack installs releases into the folder set in its
Settings > Updates: "Update with Moseng's Backpack" opens its Updates dialog.
A git checkout is only told (pull it).

When Moseng's Backpack has updated Hassan it tells Houdini (`hassan_updated`
from Backpack, `on_updated`): a dialog asks to restart Houdini, since the
running session still has the old Hassan loaded.

Batch hythons (no UI: TOP work items, Deadline tasks) never check.
HASSAN_NO_UPDATE_CHECK=1 turns the check off; HASSAN_UPDATE_API points it at
another server with GitHub's routes (tests).
"""

import json
import os
import re
import threading
import time
import urllib.error
import urllib.request

REPO = "ansanclay/Backpack-for-Houdini"
API = "https://api.github.com"
EVERY = 6 * 3600
STATE = os.path.join(os.path.expanduser("~"), ".moseng_hassan", "update.json")

_VERSION = re.compile(r"^[vV]?(\d+)\.(\d+)(?:\.(\d+))?(?:-([0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*))?(?:\+.*)?$")
_started = False


def package_root() -> str:
    """The folder Houdini's package file points to (above python3.11libs)."""
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.dirname(os.path.dirname(here))


def installed_version(root: str = "") -> str:
    """The "version" in package.json ("" when there is none)."""
    try:
        with open(os.path.join(root or package_root(), "package.json"), encoding="utf-8") as f:
            return str(json.load(f).get("version") or "")
    except (OSError, ValueError):
        return ""


def parse_version(text: str):
    """A sort key for `vMAJOR.MINOR.PATCH[-pre]`, None for anything else.
    A release sorts after its pre-releases (as Moseng's Backpack compares)."""
    m = _VERSION.match((text or "").strip())
    if not m:
        return None
    core = (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))
    if not m.group(4):
        return core + ((1,),)
    pre = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in m.group(4).split("."))
    return core + ((0,) + pre,)


def newer(a: str, b: str) -> bool:
    """True when version `a` is newer than `b` (an unknown `b` is older)."""
    ka, kb = parse_version(a), parse_version(b)
    return ka is not None and (kb is None or ka > kb)


def _clean(text: str) -> str:
    return re.sub(r"^[vV]", "", (text or "").strip()).split("+")[0]


def latest_release(repo: str = "", api: str = "", timeout: float = 5.0):
    """The latest stable release as {"tag", "version", "notes", "page"}, or
    None (no release, a pre-release, a tag that isn't a version). Raises
    OSError when GitHub can't be reached."""
    repo = repo or REPO
    api = (api or os.environ.get("HASSAN_UPDATE_API") or API).rstrip("/")
    request = urllib.request.Request(
        "%s/repos/%s/releases/latest" % (api, repo),
        headers={"Accept": "application/vnd.github+json", "User-Agent": "MosengsHassan-update-check"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read(1 << 20).decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    tag = str(data.get("tag_name") or "")
    if data.get("draft") or data.get("prerelease") or parse_version(tag) is None:
        return None
    return {"tag": tag, "version": _clean(tag), "notes": str(data.get("body") or ""),
            "page": str(data.get("html_url") or "")}


def _load_state() -> dict:
    try:
        with open(STATE, encoding="utf-8") as f:
            state = json.load(f)
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(state: dict) -> None:
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
    except OSError:
        pass


def check(force: bool = False, now: float = 0.0):
    """The latest release when it is newer than this Hassan and not skipped,
    else None. GitHub is asked at most every six hours unless `force`."""
    now = now or time.time()
    state = _load_state()
    if force or now - float(state.get("checked") or 0) >= EVERY:
        state["latest"] = latest_release()
        state["checked"] = now
        _save_state(state)
    latest = state.get("latest")
    if not latest or not newer(latest.get("version", ""), installed_version()):
        return None
    if latest.get("version") == state.get("skip"):
        return None
    return latest


def skip(version: str) -> None:
    """Don't offer `version` again."""
    state = _load_state()
    state["skip"] = version
    _save_state(state)


def check_in_background() -> None:
    """Check once a Houdini session (with a UI), off the main thread; offline
    or failing, nothing is said."""
    global _started
    from hassan_hou import messages
    if _started or os.environ.get("HASSAN_NO_UPDATE_CHECK") or not messages.has_ui():
        return
    _started = True

    def run():
        try:
            found = check()
        except Exception:
            return
        if found:
            messages.on_main(offer, found)

    threading.Thread(target=run, name="hassan-update-check", daemon=True).start()


UPDATE = "Update with Moseng's Backpack"
LATER = "Later"
SKIP = "Skip This Version"


def offer(release: dict) -> str:
    """Tell the artist about `release` (main thread); returns the button
    pressed."""
    from hassan_hou import backpack, messages
    root = package_root().replace("\\", "/")
    have = installed_version() or "?"
    text = "Moseng's Hassan %s is out (this Houdini has %s).\n\n" % (release["version"], have)
    if os.path.exists(os.path.join(root, ".git")):
        text += "Hassan is loaded from a git checkout (%s): pull it to update." % root
        buttons = (LATER, SKIP)
    else:
        text += ("Moseng's Backpack installs it into the Hassan folder set in its Settings > Updates "
                 "(this Houdini loads Hassan from %s)." % root)
        buttons = (UPDATE, LATER, SKIP)
    notes = release.get("notes", "")
    if release.get("page"):
        notes = (notes + "\n\n" if notes else "") + release["page"]
    choice = buttons[messages.choose(text, buttons, details=notes, close=buttons.index(LATER))]
    if choice == SKIP:
        skip(release["version"])
    elif choice == UPDATE and not backpack.show_updates():
        messages.warning("Moseng's Backpack isn't running. Start it: its title bar shows the update "
                         "(or Settings > Updates).")
    return choice


def on_updated(msg: dict) -> dict:
    """Moseng's Backpack updated Hassan (`hassan_updated`): ask for a restart.
    Returns the reply for Backpack."""
    from hassan_hou import messages
    version = str(msg.get("hassan_version") or "?")
    path = str(msg.get("path") or "")
    root = package_root()
    ours = bool(path) and os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(root))
    if ours:
        text = ("Moseng's Backpack updated Moseng's Hassan to %s.\n\n"
                "Restart Houdini to use it: this session still runs the version it started with." % version)
    else:
        text = ("Moseng's Backpack installed Moseng's Hassan %s in %s,\n"
                "but this Houdini loads Hassan from %s." % (version, path, root.replace("\\", "/")))
    messages.info(text)
    return {"status": "ok", "message": "restart Houdini" if ours else "another folder", "ours": ours}
