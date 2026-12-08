"""Checks a scene before it is rendered or cached (Hassan Scene Check,
Hassan Render's "Check Scene First").

check() returns Issues: what is wrong, where, and — for some — a fix:

  * the scene is unsaved, or outside a Moseng's Backpack project
  * FPS / frame range differ from the project settings (cache/pipeline.json)
  * $JOB / $CACHE / $RENDER are not set to the scene's project and shot
  * a file parameter reads a file that does not exist
  * a file parameter has an absolute path inside the project or the
    library: fixed to $JOB/… or $BACKPACK/… so the scene moves with them
  * a file parameter points outside the project and the library
  * a File Cache writes without a version
  * a Hassan Render's output version already exists (would be overwritten)
  * a Hassan Cache (TOPs) writes Frames in Parallel below a simulation
    (each work item would start it over), or wedges with nothing changing
    per wedge; a Hassan Wedge Linker follows no Hassan Cache (TOPs)
"""

import os

import hou

from hassan_hou import cache_tops, project

ERROR, WARNING, INFO = "error", "warning", "info"
_MARK = {ERROR: "✖", WARNING: "⚠", INFO: "ℹ"}

# References that are not files on disk.
_SKIP_PREFIXES = ("opdef:", "oplib:", "op:", "temp:", "http:", "https:", "pdg:", "/obj/", "/stage/", "/out/")
# Parameters that name files a node writes.
_OUTPUT_PARMS = {"sopoutput", "picture", "vm_picture", "outputimage", "lopoutput", "copoutput", "file_out",
                 "filename_out", "dopoutput", "basedir", "savetodirectory_directory", "savepath",
                 "rendergallerysource"}
_WRITERS = ("filecache", "rop_", "hassan::cache", "hassan::render", "hassan::publish", "hassan::flipbook")


class Issue:
    def __init__(self, severity, message, node=None, fix=None):
        self.severity, self.message, self.node, self.fix = severity, message, node, fix

    def line(self) -> str:
        where = " (%s)" % self.node.path() if self.node is not None else ""
        return "%s %s%s%s" % (_MARK[self.severity], self.message, where, "  [fixable]" if self.fix else "")


def _norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(path)).replace("\\", "/")


def _under(path: str, root: str) -> bool:
    if not root:
        return False
    p, r = _norm(path), _norm(root)
    return p == r or p.startswith(r.rstrip("/") + "/")


def _is_output(parm) -> bool:
    if parm.name() in _OUTPUT_PARMS:
        return True
    if parm.parmTemplate().tags().get("filechooser_mode") == "write":
        return True
    node = parm.node()
    if node.type().category() == hou.ropNodeTypeCategory():
        return True
    return node.type().name().startswith(_WRITERS)


def _relink(parm, root: str, var: str):
    raw = parm.unexpandedString()
    rest = _slash(raw)[len(_slash(root)):].lstrip("/")
    value = "$%s/%s" % (var, rest) if rest else "$" + var

    def fix():
        parm.set(value)
    return fix


def _slash(path: str) -> str:
    return path.replace("\\", "/").rstrip("/")


def _file_issues(issues: list, job: str, library: str) -> None:
    seen = set()
    for parm, _ in hou.fileReferences(include_all_refs=False):
        if parm is None or parm in seen:
            continue
        seen.add(parm)
        node = parm.node()
        if node.isInsideLockedHDA() or parm.isHidden() or parm.isDisabled():
            continue
        if node.type().name().startswith("hassan::"):
            continue    # they keep their own folders ($CACHE, $RENDER, the project root)
        raw = parm.unexpandedString().strip()
        if not raw or raw.lower().startswith(_SKIP_PREFIXES) or raw.startswith("$HFS") or raw.startswith("$HH"):
            continue
        if parm.parmTemplate().type() != hou.parmTemplateType.String:
            continue
        output = _is_output(parm)
        # Absolute paths (no variable, no expression).
        if "$" not in raw and "`" not in raw and not parm.keyframes() and os.path.isabs(raw):
            if _under(raw, job):
                issues.append(Issue(WARNING, "%s: absolute path inside the project; use $JOB" % parm.name(),
                                    node, _relink(parm, job, "JOB")))
            elif _under(raw, library):
                issues.append(Issue(WARNING, "%s: absolute path inside the library; use $BACKPACK" % parm.name(),
                                    node, _relink(parm, library, "BACKPACK")))
            elif job and not output:
                issues.append(Issue(INFO, "%s reads from outside the project: %s" % (parm.name(), raw), node))
        if output or parm.parmTemplate().fileType() == hou.fileType.Directory:
            continue
        try:
            path = parm.evalAsString()
        except hou.OperationFailed:
            continue
        if path and not path.lower().startswith(_SKIP_PREFIXES) and not os.path.exists(path):
            udim = "<UDIM>" in path or "%(UDIM)" in path or "<udim>" in path
            if not udim:
                issues.append(Issue(ERROR, "%s: file not found: %s" % (parm.name(), path), node))


# SOPs that simulate (besides every "*solver*" type).
_SIM_TYPES = ("dopnet", "dopimport", "dopimportfield", "dopimportrecords", "dopio", "popnet")


def _is_sim(node) -> bool:
    base = node.type().nameComponents()[2].lower()
    return "solver" in base or base in _SIM_TYPES


def _upstream_sim(node):
    """The first simulation above `node` that is not read back from disk:
    through inputs and Object Merges; a cache with Load from Disk stops
    the search there."""
    seen, todo = set(), list(node.inputs())
    while todo:
        n = todo.pop(0)
        if n is None or n.sessionId() in seen:
            continue
        seen.add(n.sessionId())
        if n.parm("loadfromdisk") is not None and n.evalParm("loadfromdisk"):
            continue
        if _is_sim(n) or (n.children() and any(_is_sim(c) for c in n.allSubChildren())):
            return n
        if n.type().name() == "object_merge":
            for i in range(1, n.evalParm("numobj") + 1):
                path = n.evalParm("objpath%d" % i)
                target = n.node(path) if path else None
                if target is not None and target.type().category() == hou.objNodeTypeCategory():
                    target = target.displayNode()
                todo.append(target)
        todo.extend(n.inputs())
    return None


def _wedge_varies(node) -> bool:
    """Something changes per wedge of a Hassan Cache (TOPs): a Wedge
    Parameter, a Hassan Wedge Linker, or an expression on its wedge_index."""
    if any(node.evalParm("wedgeparm%d" % i).strip() for i in range(1, node.evalParm("wedgeparms") + 1)):
        return True
    if cache_tops.linkers(node):
        return True
    inside = node.path() + "/"
    return any(p.node() != node and not p.node().path().startswith(inside)
               for p in node.parm("wedge_index").parmsReferencingThis())


def _tops_issues(issues: list, node) -> None:
    name = node.type().name()
    if name.startswith("hassan::cache_tops"):
        if node.parm("mode").evalAsString() == "frames":
            sim = _upstream_sim(node)
            if sim is not None:
                issues.append(Issue(WARNING, "Frames in Parallel below a simulation (%s): each work item would start "
                                             "it over; use Simulation" % sim.path(), node,
                                    lambda n=node: n.parm("mode").set("sim")))
        if node.evalParm("wedge") and not _wedge_varies(node):
            issues.append(Issue(WARNING, "Wedge is on but nothing changes per wedge (no Wedge Parameter, Hassan "
                                         "Wedge Linker or wedge_index expression)", node))
    elif name.startswith("hassan::wedge_linker"):
        path = node.evalParm("cache")
        target = node.node(path) if path else None
        if target is None or not target.type().name().startswith("hassan::cache_tops"):
            issues.append(Issue(WARNING, "Hassan Wedge Linker follows no Hassan Cache (TOPs)", node,
                                lambda n=node: n.hdaModule().find_cache(n)))


def check() -> list:
    """Every issue of the open scene, errors first."""
    issues = []
    hip = hou.hipFile.path()
    if hou.hipFile.isNewFile():
        issues.append(Issue(WARNING, "The scene has never been saved"))
    elif hou.hipFile.hasUnsavedChanges():
        issues.append(Issue(INFO, "The scene has unsaved changes"))
    ctx = project.context()
    job = ctx["root"]
    if not job:
        issues.append(Issue(INFO, "No Moseng's Backpack project above %s" % os.path.dirname(hip)))
    else:
        want = project.settings()   # the Hassan Project node's, else the project's
        start, end = (int(f) for f in hou.playbar.frameRange())
        if (start, end) != tuple(want["range"]):
            def fix_range(r=want["range"], fps=want["fps"]):
                project.apply_timeline(fps, r[0], r[1])
            issues.append(Issue(WARNING, "Frame range %d-%d, the project says %d-%d"
                                % (start, end, want["range"][0], want["range"][1]), fix=fix_range))
        if abs(hou.fps() - want["fps"]) > 1e-3:
            issues.append(Issue(WARNING, "FPS %g, the project says %g" % (hou.fps(), want["fps"]),
                                fix=lambda fps=want["fps"]: hou.setFps(fps)))
        wrong = [v for v, want in (("JOB", job), ("CACHE", ctx["cache"]), ("RENDER", ctx["render"]))
                 if _norm(project.variable(v) or "") != _norm(want)]
        if wrong:
            issues.append(Issue(WARNING, "%s not set to this shot (Hassan Project: Apply to Scene)"
                                % ", ".join("$" + v for v in wrong),
                                fix=lambda c=ctx: project.set_variables(c)))
    _file_issues(issues, job, project.variable("BACKPACK") or "")
    for node in hou.node("/").allSubChildren(recurse_in_locked_nodes=False):
        name = node.type().name()
        if name.startswith("filecache") and node.parm("enableversion") is not None \
                and not node.evalParm("enableversion"):
            issues.append(Issue(WARNING, "File Cache writes without a version", node,
                                lambda n=node: n.parm("enableversion").set(1)))
        elif name.startswith("hassan::render") and node.parm("output") is not None:
            folder = os.path.dirname(os.path.dirname(node.evalParm("output")))
            if os.path.isdir(folder) and os.listdir(folder):
                issues.append(Issue(WARNING, "%s exists and would be overwritten (Version Up)"
                                    % os.path.basename(folder), node,
                                    lambda n=node: n.hdaModule().version_up(n)))
        else:
            _tops_issues(issues, node)
    order = {ERROR: 0, WARNING: 1, INFO: 2}
    issues.sort(key=lambda i: order[i.severity])
    return issues


def fix(issues: list) -> int:
    """Apply every fix; returns how many were applied."""
    done = 0
    for issue in issues:
        if issue.fix is not None:
            issue.fix()
            done += 1
    return done


def report(issues: list) -> str:
    if not issues:
        return "✔ No issues"
    counts = {s: sum(1 for i in issues if i.severity == s) for s in (ERROR, WARNING, INFO)}
    head = "%d errors, %d warnings, %d notes" % (counts[ERROR], counts[WARNING], counts[INFO])
    return "\n".join([head] + [i.line() for i in issues])


def confirm_render(what: str) -> bool:
    """Before rendering / caching: True to go on. With a UI, asks when there
    are errors or warnings; without one, prints them and goes on."""
    issues = [i for i in check() if i.severity != INFO]
    if not issues:
        return True
    text = report(issues)
    if not hou.isUIAvailable():
        print(text)
        return True
    choice = hou.ui.displayMessage(
        "Scene check before %s:" % what, buttons=("Fix and Continue", "Continue", "Cancel"),
        severity=hou.severityType.Warning, default_choice=0, close_choice=2, details=text,
        details_expanded=True)
    if choice == 0:
        fix(issues)
    return choice != 2
