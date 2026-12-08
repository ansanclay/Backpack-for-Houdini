"""Moseng's Hassan on Thinkbox Deadline: Hassan Cache, Hassan Cache (TOPs) and
Hassan Render as Deadline jobs. Deadline's CommandLine plugin runs this
Houdini's hython on this file, so any Houdini version works, whether or not
Deadline's Houdini plugin knows it.

    submit(nodes)       a job per node. A cache waits for the caches above it
                        (inputs, Object Merges, Hassan Cache Loads), a render
                        for every cache submitted with it
    submit_scene()      every Hassan Cache / Cache (TOPs) / Render in the scene

While Houdini is open the jobs are watched: a failed one opens an error
dialog, a finished one tells Moseng's Backpack (which reads the project
again).

A task runs

    hython deadline.py --hip <scene> --node <path> --start <f> --end <f>
                       [--inc <f>] [--after <path> ...] [--plan <json> --item <i>]

: it opens the scene, makes the caches its job waited for (--after) read
from disk, and writes frames start..end (Hassan Cache (TOPs): work item <i>
of the plan its job was submitted with).
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

if __name__ == "__main__":
    # A task's hython must not start the Moseng's Hassan server.
    os.environ.setdefault("HASSAN_NO_AUTOSTART", "1")
    os.environ.setdefault("BACKPACK_NO_AUTOSTART", "1")
    # hassan_hou without Houdini's packages too (a farm machine's environment).
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import hou  # noqa: E402

from hassan_hou import backpack, batch, cache_tops, messages, project  # noqa: E402

TITLE = "Hassan Deadline"
CACHE, CACHE_TOPS, RENDER = "hassan::cache", "hassan::cache_tops", "hassan::render"
_VERSION = {CACHE: "v%d", CACHE_TOPS: "v%d", RENDER: "v%03d"}
_SETTINGS = "hassan_deadline"           # userData of "/": the scene's last submission
DEFAULTS = {"pool": "", "group": "", "priority": 50, "chunk": 10}
POLL = 30.0                             # seconds between asking Deadline about the jobs


def kind(node):
    """CACHE, CACHE_TOPS, RENDER, or None."""
    name = node.type().name()
    for k in (CACHE, CACHE_TOPS, RENDER):
        if name == k or name.startswith(k + "::"):
            return k
    return None


# ── deadlinecommand ───────────────────────────────────────────────────────────

def command() -> str:
    exe = "deadlinecommand.exe" if os.name == "nt" else "deadlinecommand"
    folder = os.environ.get("DEADLINE_PATH", "")
    if folder and os.path.isfile(os.path.join(folder, exe)):
        return os.path.join(folder, exe)
    found = shutil.which(exe)
    if found:
        return found
    raise hou.OperationFailed("Deadline's deadlinecommand was not found. Is the Deadline Client installed "
                              "(DEADLINE_PATH)?")


def call(*args: str, timeout: float = 120) -> str:
    """What deadlinecommand prints (no console window on Windows)."""
    done = subprocess.run([command()] + list(args), capture_output=True, text=True, errors="replace",
                          timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return done.stdout + done.stderr


def submit_job(job: dict, plugin: dict, aux: dict = None) -> str:
    """Submit a job (job info, plugin info, {file name: JSON} auxiliary
    files); returns its ID."""
    folder = tempfile.mkdtemp(prefix="hassan_deadline_")
    try:
        files = []
        for name, info in (("job_info.job", job), ("plugin_info.job", plugin)):
            files.append(os.path.join(folder, name))
            with open(files[-1], "w", encoding="utf-8") as f:
                f.write("".join("%s=%s\n" % kv for kv in info.items()))
        for name, data in (aux or {}).items():
            files.append(os.path.join(folder, name))
            with open(files[-1], "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        out = call("-SubmitJob", *files)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    found = re.search(r"^JobID=(\S+)", out, re.M)
    if found is None:
        raise hou.OperationFailed("Deadline did not take the job %s:\n%s" % (job.get("Name", ""), out.strip()))
    return found.group(1)


def statuses(ids: list) -> dict:
    """{job ID: Status} of the jobs Deadline still has; None when it could
    not be asked."""
    try:
        out = call("-GetJob", ",".join(ids), "false", timeout=60)
    except (OSError, subprocess.SubprocessError, hou.Error):
        return None
    found, job = {}, None
    for line in out.splitlines():
        if line.startswith("ID="):
            job = line[3:].strip()
        elif line.startswith("Status=") and job:
            found[job] = line[7:].strip()
    if not found and out.strip():
        return None             # an error message, not "no such jobs"
    return found


# ── Submitting ────────────────────────────────────────────────────────────────

def settings() -> dict:
    try:
        saved = json.loads(hou.node("/").userData(_SETTINGS) or "{}")
    except ValueError:
        saved = {}
    return dict(DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS})


def _ask(nodes: list) -> dict:
    """Pool, group, priority and frames per task (the scene's last ones);
    None when cancelled. Without a UI: the scene's last ones."""
    s = settings()
    if not hou.isUIAvailable():
        return s
    listed = "\n".join("    %s   %s" % (n.path(), describe(n)) for n in nodes)
    button, values = hou.ui.readMultiInput(
        "Submit to Deadline, a job each:\n\n%s\n\nFrames per Task: Hassan Cache (not Simulation) and Hassan Render; "
        "Hassan Cache (TOPs) has its own." % listed, ("Pool", "Group", "Priority", "Frames per Task"),
        buttons=("Submit", "Cancel"), default_choice=0, close_choice=1, title=TITLE,
        initial_contents=(s["pool"], s["group"], str(s["priority"]), str(s["chunk"])))
    if button != 0:
        return None
    try:
        priority, chunk = int(values[2]), int(values[3])
    except ValueError:
        raise hou.OperationFailed("Priority and Frames per Task are whole numbers.")
    s = {"pool": values[0].strip(), "group": values[1].strip(), "priority": max(0, min(100, priority)),
         "chunk": max(1, chunk)}
    hou.node("/").setUserData(_SETTINGS, json.dumps(s))
    return s


def _single(node) -> bool:
    """A Hassan Cache / Render writing the current frame only."""
    return node.evalParm("trange") == 0 or (kind(node) == CACHE and not node.evalParm("timedependent"))


def _sim(node) -> bool:
    return kind(node) == CACHE and not _single(node) and bool(node.evalParm("cachesim"))


def _range(node) -> tuple:
    """(start, end, inc) a Hassan Cache / Render writes."""
    if _single(node):
        f = int(round(hou.frame()))
        return f, f, 1
    start, end, inc = node.evalParmTuple("f")
    return int(round(start)), int(round(end)), max(1, int(round(inc)))


def describe(node) -> str:
    k = kind(node)
    what = node.type().description() + " " + _VERSION[k] % node.evalParm("version")
    if k == CACHE_TOPS:
        n = len(cache_tops.items(node))
        return "%s, %d work item%s" % (what, n, "" if n == 1 else "s")
    start, end, inc = _range(node)
    if start == end:
        return "%s, %d" % (what, start)
    return "%s, %d-%d%s%s" % (what, start, end, "x%d" % inc if inc > 1 else "", ", simulation" if _sim(node) else "")


def _hython() -> str:
    exe = "hython.exe" if os.name == "nt" else "hython"
    return os.path.join(hou.getenv("HFS") or os.environ["HFS"], "bin", exe).replace("\\", "/")


def _jobs(node, s: dict, hip: str, after: list) -> tuple:
    """(job info, plugin info, auxiliary files) for `node`; None when it has
    nothing to write (Skip Existing, every frame on disk)."""
    k = kind(node)
    args = '"%s" --hip "%s" --node "%s"' % (os.path.abspath(__file__).replace("\\", "/"), hip, node.path())
    args += "".join(' --after "%s"' % n.path() for n in after)
    aux = None
    if k == CACHE_TOPS:
        items = cache_tops.items(node)
        if not items:
            return None
        frames, chunk = "0-%d" % (len(items) - 1), 1
        args += ' --plan "<AUXFILE0>" --item <STARTFRAME> --start 0 --end 0'
        aux = {"hassan_plan.json": {"node": node.path(), "items": items}}
        folders = sorted({os.path.dirname(cache_tops.output_path(node, i["wedge"], i["start"])) for i in items})
    else:
        start, end, inc = _range(node)
        frames = "%d-%d" % (start, end) + ("x%d" % inc if inc > 1 else "")
        chunk = len(range(start, end + 1, inc)) if _sim(node) else s["chunk"]
        args += " --start <STARTFRAME> --end <ENDFRAME> --inc %d" % inc
        folders = [os.path.dirname(node.evalParm("output"))]
    job = {"Plugin": "CommandLine",
           "Name": "%s %s" % (node.name(), _VERSION[k] % node.evalParm("version")),
           "BatchName": "Hassan %s" % os.path.basename(hip),
           "Comment": "Moseng's Hassan: %s" % node.path(),
           "Frames": frames, "ChunkSize": chunk, "Priority": s["priority"]}
    if s["pool"]:
        job["Pool"] = s["pool"]
    if s["group"]:
        job["Group"] = s["group"]
    for i, folder in enumerate(folders):
        job["OutputDirectory%d" % i] = folder
    plugin = {"Executable": _hython(), "Arguments": args, "StartupDirectory": os.path.dirname(hip),
              "ShellExecute": False}
    return job, plugin, aux


def submit(nodes: list) -> list:
    """A job per node; [(node, job ID)]. Caches go in dependency order and
    each waits for the caches above it, renders wait for every cache."""
    caches = batch.cache_order([n for n in nodes if kind(n) in (CACHE, CACHE_TOPS)])
    renders = [n for n in nodes if kind(n) == RENDER]
    if not caches and not renders:
        raise hou.OperationFailed("Nothing to submit: no Hassan Cache, Hassan Cache (TOPs) or Hassan Render.")
    if hou.hipFile.isNewFile():
        raise hou.OperationFailed("Save the scene first: Deadline's tasks load it from disk.")
    if hou.hipFile.hasUnsavedChanges():
        if hou.isUIAvailable() and hou.ui.displayMessage(
                "Deadline's tasks load the saved scene. Save it now?", buttons=("Save and Submit", "Cancel"),
                close_choice=1, title=TITLE) != 0:
            return []
        hou.hipFile.save()
    s = _ask(caches + renders)
    if s is None:
        return []
    hip = hou.hipFile.path()
    ids, done, skipped = {}, [], []
    try:
        for node in caches + renders:
            after = [n for n in caches if n.sessionId() in ids] if kind(node) == RENDER else \
                [n for n in batch.caches_above(node, caches) if n.sessionId() in ids]
            parts = _jobs(node, s, hip, after)
            if parts is None:
                skipped.append(node.path())
                continue
            job, plugin, aux = parts
            if after:
                job["JobDependencies"] = ",".join(ids[n.sessionId()] for n in after)
            ids[node.sessionId()] = submit_job(job, plugin, aux)
            done.append((node, ids[node.sessionId()]))
    finally:        # what was submitted before an error is watched too
        text = "%d job%s submitted" % (len(done), "" if len(done) == 1 else "s")
        if skipped:
            text += "; nothing to write (Skip Existing) for " + ", ".join(skipped)
        messages.status(text, TITLE)
        watch([(job_id, "%s (%s)" % (node.name(), os.path.basename(hip))) for node, job_id in done])
    return done


def submit_scene() -> list:
    """Every Hassan Cache / Cache (TOPs) / Render in the scene (not bypassed)."""
    return submit([n for n in hou.node("/").allSubChildren(recurse_in_locked_nodes=False)
                   if kind(n) and not getattr(n, "isBypassed", lambda: False)()])


def watch(jobs: list) -> None:
    """[(job ID, label)]: in Houdini, a thread asks Deadline every POLL
    seconds until each has finished, then shows how it went and tells
    Moseng's Backpack."""
    if not jobs or not hou.isUIAvailable():
        return
    import hdefereval
    defer = hdefereval.executeDeferred      # no hou in the thread: the dialogs wait for the main thread

    def run():
        left = dict(jobs)
        while left:
            time.sleep(POLL)
            found = statuses(list(left))
            if found is None:
                continue
            for job_id in list(left):
                status = found.get(job_id)
                if status not in ("Completed", "Failed", None):     # None: deleted
                    continue
                label = left.pop(job_id)
                if status == "Completed":
                    backpack.notify("Deadline: %s: completed" % label)
                    defer(messages.status, "%s: completed" % label, TITLE)
                elif status == "Failed":
                    backpack.notify("Deadline: %s: failed" % label)
                    defer(messages.error, "The Deadline job %s failed. Its error reports are in the Deadline "
                                          "Monitor." % label, TITLE, "Job ID: %s" % job_id)

    threading.Thread(target=run, name="Hassan Deadline", daemon=True).start()


# ── A task ────────────────────────────────────────────────────────────────────

def _set(parm, value) -> None:
    parm.deleteAllKeyframes()
    parm.set(value)


def _frames(start: float, end: float, inc: float) -> list:
    out, f = [], start
    while f <= end + 1e-6:
        out.append(f)
        f += inc
    return out


def _check(paths: list) -> None:
    """A File Cache that fails to cook does not raise in hython: the task
    fails when a file it should have written is not there."""
    missing = [p for p in paths if not os.path.exists(p)]
    if missing:
        raise RuntimeError("%d of %d files were not written (the node's errors are above):\n  %s"
                           % (len(missing), len(paths), "\n  ".join(missing[:10])))


def task(hip: str, path: str, start: float, end: float, inc: float = 1.0, after: tuple = (),
         plan: str = "", item: int = -1) -> str:
    """Open `hip`, read the caches `after` from disk, write `path`'s frames
    start..end (Hassan Cache (TOPs): work item `item` of `plan`); fails
    when a file is missing afterwards."""
    hou.hipFile.load(hip, suppress_save_prompt=True, ignore_load_warnings=True)
    project.ensure_variables()
    node = hou.node(path)
    if node is None:
        raise RuntimeError("no node %s in %s" % (path, hip))
    for above in after:
        cache = hou.node(above)
        if cache is not None:
            cache.parm("loadfromdisk").set(1)
            batch.reload_loaders(cache)
    if kind(node) == CACHE_TOPS:
        with open(plan, encoding="utf-8") as f:
            it = json.load(f)["items"][item]
        if it["wedge"] >= 0:
            cache_tops.apply_wedge(node, it["wedge"])
            cache_tops.write_wedge_file(node, it["wedge"])
        cache_tops.write(node, it["start"], it["end"], it["inc"])
        written = [cache_tops.output_path(node, it["wedge"], f) for f in _frames(it["start"], it["end"], it["inc"])]
    else:
        hou.setFrame(start)
        if not _single(node):
            for name, value in (("f1", start), ("f2", end), ("f3", inc)):
                _set(node.parm(name), value)
        node.hdaModule().run(node)
        written = [node.parm("output").evalAtFrame(f) for f in _frames(start, end, inc)]
    _check(sorted(set(written)))
    return written[0] if len(written) == 1 else "%s to %s" % (written[0], written[-1])


def main(argv) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--hip", required=True)
    parser.add_argument("--node", required=True)
    parser.add_argument("--start", type=float, required=True)
    parser.add_argument("--end", type=float, required=True)
    parser.add_argument("--inc", type=float, default=1.0)
    parser.add_argument("--after", action="append", default=[])
    parser.add_argument("--plan", default="")
    parser.add_argument("--item", type=int, default=-1)
    args = parser.parse_args(argv)
    print("wrote", task(args.hip, args.node, args.start, args.end, args.inc, args.after, args.plan, args.item))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
