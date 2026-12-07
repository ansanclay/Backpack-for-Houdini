"""Builds the pipeline HDAs:

    otls/hassan_project.hda   OBJ "Hassan Project"  (hassan::project)
    otls/hassan_cache.hda     SOP "Hassan Cache"    (hassan::cache)

    hython tools/build_hassan_pipeline.py

Run it with Houdini 20.5 (the oldest supported) so every newer version
loads the assets. Both read the scene's place in a Moseng's Backpack
project through hassan_hou.project.

Hassan Cache wraps SideFX's File Cache (filecache::2.0): it writes
<project>/<cache folder>/<shot>/<name>/v<N>/<name>_v<N>.$F4.bgeo.sc, which
Moseng's Backpack's Project Browser lists as the versioned product <name>.
"""

import os
import shutil

import hou

OTLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "otls")


def _p(cls, *args, hide_when=None, disable_when=None, **kwargs):
    t = cls(*args, **kwargs)
    if hide_when:
        t.setConditional(hou.parmCondType.HideWhen, hide_when)
    if disable_when:
        t.setConditional(hou.parmCondType.DisableWhen, disable_when)
    return t


def _button(name, label, call, help_text=""):
    return hou.ButtonParmTemplate(name, label, script_callback="hou.phm().%s(kwargs['node'])" % call,
                                  script_callback_language=hou.scriptLanguage.Python, help=help_text)


def _finish(node, path, label, icon, parms, module, help_text, on_created=None, submenu="Moseng's Hassan"):
    d = node.type().definition()
    d.setParmTemplateGroup(parms)
    d.addSection("PythonModule", module)
    d.setExtraFileOption("PythonModule/IsPython", True)
    if on_created:
        d.addSection("OnCreated", on_created)
        d.setExtraFileOption("OnCreated/IsPython", True)
    d.addSection("Help", help_text)
    tools = d.sections().get("Tools.shelf")
    if tools is not None:
        tools.setContents(tools.contents().replace("Digital Assets", submenu))
    d.setIcon(icon)
    d.save(path, node)


def _fresh(name):
    path = os.path.normpath(os.path.join(OTLS, name))
    if os.path.exists(path):
        hou.hda.uninstallFile(path)
        os.remove(path)
    return path


# ── Hassan Project ────────────────────────────────────────────────────────────

PROJECT_MODULE = '''from hassan_hou import project


def _status(message, warning=False):
    if hou.isUIAvailable():
        hou.ui.setStatusMessage("Hassan Project: " + message,
                                hou.severityType.Warning if warning else hou.severityType.Message)


def detect(node):
    """Fill the parameters from the scene's project (cache/pipeline.json)."""
    ctx = project.context()
    node.parm("root").set(ctx["root"])
    node.parm("kind").set(ctx["kind"] or "none")
    node.parm("entity").set(ctx["entity"])
    node.parm("cache").set(ctx["cache"])
    node.parm("render").set(ctx["render"])
    node.parm("fps").set(ctx["fps"])
    node.parmTuple("frange").set(ctx["range"])
    node.parmTuple("res").set(ctx["resolution"])
    if not ctx["root"]:
        _status("no cache/pipeline.json above this scene; using folders next to the hip file.", True)


def _ctx(node):
    kind = node.parm("kind").evalAsString()
    return {
        "root": node.evalParm("root"),
        "kind": "" if kind == "none" else kind,
        "entity": node.evalParm("entity"),
        "cache": node.evalParm("cache"),
        "render": node.evalParm("render"),
    }


def apply(node):
    """Scene variables, FPS and frame range."""
    values = project.set_variables(_ctx(node))
    start, end = node.evalParmTuple("frange")
    if node.evalParm("apply_timeline"):
        project.apply_timeline(node.evalParm("fps"), start, end)
    _status(", ".join("$%s" % k for k, v in values.items() if v) + " set")


def open_root(node):
    project.open_folder(node.evalParm("root") or hou.expandString("$HIP"))


def open_cache(node):
    project.open_folder(node.evalParm("cache"))


def open_render(node):
    project.open_folder(node.evalParm("render"))
'''

PROJECT_ON_CREATED = '''node = kwargs["node"]
node.hdaModule().detect(node)
'''

PROJECT_HELP = """= Hassan Project =

#type: node
#context: obj
#internal: hassan::project

\"\"\"The scene's shot or asset in a Moseng's Backpack project: scene variables, FPS and frame range.\"\"\"

On creation it reads the project: the nearest folder above the hip file
with `cache/pipeline.json` (Moseng's Backpack's Project Browser writes it).
The shot or asset is the folder inside a scenes / assets folder
(`work/<shot>/0001/hip/<project>_<shot>_v001.hip`); its frame range comes
from the project settings.

__Apply to Scene__ sets scene variables (saved with the hip file):

`$JOB`, `$PROJECT`:
    The project folder.
`$ENTITY`, `$SHOT` or `$ASSET`:
    The shot or asset name.
`$CACHE`:
    The shot's cache folder (`<project>/bake/<shot>`); Hassan Cache writes there.
`$RENDER`:
    The shot's render folder: render to `$RENDER/v001/beauty/beauty.$F4.exr` and
    Moseng's Backpack lists it as media with its version and layers.

and, with __Set FPS and Frame Range__, the scene FPS and frame range.
"""


def _project_parms():
    g = hou.ParmTemplateGroup()
    g.append(_button("detect", "Detect from Scene", "detect",
                     "Read the project, shot and settings again from the hip file's location."))
    g.append(hou.StringParmTemplate("root", "Project", 1, string_type=hou.stringParmType.FileReference,
                                    file_type=hou.fileType.Directory))
    g.append(hou.MenuParmTemplate("kind", "Type", ("shot", "asset", "none"), ("Shot", "Asset", "None")))
    g.append(_p(hou.StringParmTemplate, "entity", "Name", 1, disable_when="{ kind == none }"))
    g.append(hou.StringParmTemplate("cache", "Cache Folder", 1, string_type=hou.stringParmType.FileReference,
                                    file_type=hou.fileType.Directory, help="Becomes $CACHE."))
    g.append(hou.StringParmTemplate("render", "Render Folder", 1, string_type=hou.stringParmType.FileReference,
                                    file_type=hou.fileType.Directory, help="Becomes $RENDER."))
    g.append(hou.SeparatorParmTemplate("sep1"))
    g.append(hou.FloatParmTemplate("fps", "FPS", 1, default_value=(24,), min=1, max=120))
    g.append(hou.IntParmTemplate("frange", "Frame Range", 2, default_value=(1001, 1100)))
    g.append(hou.IntParmTemplate("res", "Resolution", 2, default_value=(1920, 1080),
                                 help="From the project settings; reference it in cameras: "
                                      'ch("/obj/<this>/resx").'))
    g.append(hou.ToggleParmTemplate("apply_timeline", "Set FPS and Frame Range", default_value=True))
    g.append(_button("apply", "Apply to Scene", "apply",
                     "Set $JOB, $PROJECT, $ENTITY, $SHOT / $ASSET, $CACHE, $RENDER (and the timeline)."))
    g.append(hou.SeparatorParmTemplate("sep2"))
    g.append(_button("open_root", "Open Project Folder", "open_root"))
    g.append(_button("open_cache", "Open Cache Folder", "open_cache"))
    g.append(_button("open_render", "Open Render Folder", "open_render"))
    return g


def build_project() -> str:
    path = _fresh("hassan_project.hda")
    sub = hou.node("/obj").createNode("subnet", "hassan_project")
    node = sub.createDigitalAsset(name="hassan::project", hda_file_name=path, description="Hassan Project",
                                  min_num_inputs=0, max_num_inputs=0)
    _finish(node, path, "Hassan Project", "MISC_folder", _project_parms(), PROJECT_MODULE, PROJECT_HELP,
            PROJECT_ON_CREATED)
    node.destroy()
    return path


# ── Hassan Cache ──────────────────────────────────────────────────────────────

CACHE_MODULE = '''import os

from hassan_hou import project


def detect(node):
    """Cache Folder: $CACHE when the scene has it (Hassan Project), else
    the shot's cache folder in the project."""
    node.parm("cache_dir").set("$CACHE" if project.variable("CACHE") else project.context()["cache"])


def _product(node):
    return node.evalParm("cache_dir") + "/" + node.evalParm("name")


def version_up(node):
    """The next version after every one on disk."""
    found = project.versions(_product(node))
    node.parm("version").set(max(found + [node.evalParm("version") - 1]) + 1)


def latest(node):
    found = project.versions(_product(node))
    if found:
        node.parm("version").set(found[-1])


def versions_label(node):
    found = project.versions(_product(node))
    return ", ".join("v%d" % v for v in found) if found else "none yet"


def save(node):
    node.node("filecache").parm("execute").pressButton()


def save_background(node):
    node.node("filecache").parm("cookoutputnode").pressButton()


def open_folder(node):
    project.open_folder(os.path.dirname(node.evalParm("output")))
'''

CACHE_ON_CREATED = '''node = kwargs["node"]
node.hdaModule().detect(node)
'''

CACHE_HELP = """= Hassan Cache =

#type: node
#context: sop
#internal: hassan::cache

\"\"\"Caches geometry into the project, where Moseng's Backpack lists it as a versioned product.\"\"\"

A File Cache (filecache::2.0) that writes

`<Cache Folder>/<Name>/v<N>/<Name>_v<N>.$F4.bgeo.sc`

The Cache Folder is `$CACHE` when the scene has it (set by Hassan Project),
otherwise the shot's cache folder found from the hip file's location
(`<project>/bake/<shot>`). Moseng's Backpack's Project Browser shows each
Name as a product with its versions; its "Import to Houdini" brings one back.

__Version Up__ picks the next free version, __Latest__ the newest on disk.
Save in Background uses the File Cache's TOP network.
"""


def _cache_parms():
    g = hou.ParmTemplateGroup()
    g.append(_button("save", "Save to Disk", "save"))
    g.append(_button("save_background", "Save to Disk in Background", "save_background"))
    g.append(hou.ToggleParmTemplate("loadfromdisk", "Load from Disk", default_value=False,
                                    help="Read the cache instead of cooking the input."))
    g.append(hou.SeparatorParmTemplate("sep1"))
    g.append(hou.StringParmTemplate("cache_dir", "Cache Folder", 1, string_type=hou.stringParmType.FileReference,
                                    file_type=hou.fileType.Directory,
                                    help="Where the products of this shot go ($CACHE, or the shot's cache folder)."))
    g.append(_button("detect", "Detect from Scene", "detect"))
    g.append(hou.StringParmTemplate("name", "Name", 1, default_value=("$OS",),
                                    help="The product name in Moseng's Backpack."))
    g.append(hou.IntParmTemplate("version", "Version", 1, default_value=(1,), min=1, max=50, min_is_strict=True))
    g.append(_button("version_up", "Version Up", "version_up", "The next version after every one on disk."))
    g.append(_button("latest", "Latest", "latest", "The newest version on disk."))
    g.append(_p(hou.StringParmTemplate, "versions", "On Disk", 1,
                default_expression=("hou.phm().versions_label(hou.pwd())",),
                default_expression_language=(hou.scriptLanguage.Python,), disable_when="{ 1 == 1 }"))
    g.append(hou.MenuParmTemplate("filetype", "File Type", (".bgeo.sc", ".vdb"), ("bgeo.sc", "VDB")))
    g.append(_p(hou.StringParmTemplate, "output", "Output File", 1,
                default_expression=('chs("filecache/sopoutput")',), disable_when="{ 1 == 1 }"))
    g.append(_button("open_folder", "Open Folder", "open_folder"))
    g.append(hou.SeparatorParmTemplate("sep2"))
    g.append(hou.ToggleParmTemplate("timedependent", "Time Dependent Cache", default_value=True))
    g.append(_p(hou.MenuParmTemplate, "trange", "Evaluate As", ("off", "normal"),
                ("Single Frame", "Frame Range"), default_value=1, disable_when="{ timedependent == 0 }"))
    g.append(_p(hou.FloatParmTemplate, "f", "Start/End/Inc", 3, default_value=(1001, 1100, 1),
                naming_scheme=hou.parmNamingScheme.Base1,
                default_expression=("$FSTART", "$FEND", ""),
                default_expression_language=(hou.scriptLanguage.Hscript,) * 3,
                disable_when="{ timedependent == 0 } { trange == off }"))
    g.append(hou.ToggleParmTemplate("cachesim", "Simulation", default_value=True,
                                    help="Cook every frame in order (for simulations)."))
    return g


def build_cache() -> str:
    path = _fresh("hassan_cache.hda")
    geo = hou.node("/obj").createNode("geo", "build_hassan_cache")
    sub = geo.createNode("subnet", "hassan_cache")
    fc = sub.createNode("filecache", "filecache")
    fc.setInput(0, sub.indirectInputs()[0])
    out = sub.createNode("output", "output0")
    out.setInput(0, fc)
    sub.layoutChildren()
    node = sub.createDigitalAsset(name="hassan::cache", hda_file_name=path, description="Hassan Cache",
                                  min_num_inputs=0, max_num_inputs=1)
    _finish(node, path, "Hassan Cache", "SOP_filecache", _cache_parms(), CACHE_MODULE, CACHE_HELP,
            CACHE_ON_CREATED)
    # The File Cache follows this node's parameters.
    fc = node.node("filecache")
    node.allowEditingOfContents()
    fc.parm("filemethod").set("constructed")
    fc.parm("enableversion").set(1)
    fc.parm("hardenbasename").set(0)       # keep the reference to Name
    fc.parm("basedir").set('`chs("../cache_dir")`')
    fc.parm("basename").set('`chs("../name")`')
    for parm in ("loadfromdisk", "version", "filetype", "timedependent", "trange", "f1", "f2", "f3", "cachesim"):
        fc.parm(parm).set(node.parm(parm))
    node.type().definition().updateFromNode(node)
    node.matchCurrentDefinition()
    geo.destroy()
    return path


if __name__ == "__main__":
    for f in (build_project, build_cache):
        print("wrote", f())
    shutil.rmtree(os.path.join(OTLS, "backup"), ignore_errors=True)
