"""Builds the TOP (PDG) HDAs:

    otls/hassan_shots.hda               TOP "Hassan Shots"               (hassan::shots)
    otls/hassan_shot_task.hda           TOP "Hassan Shot Task"           (hassan::shot_task)
    otls/hassan_library_thumbnails.hda  TOP "Hassan Library Thumbnails"  (hassan::library_thumbnails)
    otls/hassan_cache_tops.hda          SOP "Hassan Cache (TOPs)"        (hassan::cache_tops)
    otls/hassan_wedge_linker.hda        SOP "Hassan Wedge Linker"        (hassan::wedge_linker)

    hython tools/build_hassan_tops.py [name ...]

Run it with Houdini 20.5.

Hassan Shots makes a work item per shot (or asset) scene of a Moseng's
Backpack project — the latest version of each Houdini scene — with its
@hip, @entity, @range, @cache, @render. Hassan Shot Task opens each @hip in
its own hython and saves its Hassan Caches / renders its Hassan Renders /
Hassan Flipbooks (hassan_hou/batch.py). Hassan Library Thumbnails renders
a Karma thumbnail for every 3D asset folder of the Backpack library that
has none (hassan_hou/thumbnail.py). Hassan Cache (TOPs) is a Hassan Cache
that cooks through its own TOP network: frames in parallel, or a
simulation per wedge (hassan_hou/cache_tops.py). Hassan Wedge Linker
gives a value per wedge of a Hassan Cache (TOPs) and links parameters to it.
"""

import os
import shutil
import sys

import hou

from build_hassan_pipeline import (DEADLINE_FUNC, DEADLINE_HELP, ON_CREATED_DETECT, OTLS, READ_ONLY, _asset, _button,
                                   _folder_parm, _link, _p, _version_parms)

SCRIPT_PATH = ('__import__("hassan_hou.%s", fromlist=["x"]).__file__.replace(chr(92), "/")')


def _topnet(name):
    return hou.node("/obj").createNode("topnet", name)


def _script_parm(name, module):
    """Hidden: the path of a hassan_hou script, for the work items' hython."""
    return _p(hou.StringParmTemplate, name, name, 1, default_expression=(SCRIPT_PATH % module,),
              default_expression_language=(hou.scriptLanguage.Python,), hide_when="{ 1 == 1 }")


# hython.exe on Windows: the TOP Deadline Scheduler's Workers look for the file itself.
HYTHON = '"$HFS/bin/hython`ifs(strcmp($HOUDINI_OS, "Windows") == 0, ".exe", "")`"'

# ── Hassan Shots ──────────────────────────────────────────────────────────────

SHOTS_GENERATE = '''from hassan_hou import batch

hda = self.topNode().parent()
found = batch.shots(hda.evalParm("root"), hda.parm("kind").evalAsString(),
                    hda.evalParm("entities") or "*", hda.evalParm("scenes") or "*")
for index, shot in enumerate(found):
    item = item_holder.addWorkItem(index=index)
    for key in ("entity", "kind", "task", "hip", "label", "cache", "render"):
        item.setStringAttrib(key, shot[key])
    item.setIntAttrib("range", list(shot["range"]))
'''

SHOTS_HELP = """= Hassan Shots =

#type: node
#context: top
#internal: hassan::shots

\"\"\"A work item per shot (or asset) scene of a Moseng's Backpack project.\"\"\"

For every shot folder (in the project's scenes folder, `work/<shot>/…`)
matching __Shots__, the latest version of each Houdini scene matching
__Scenes__. Attributes:

`@entity`, `@kind`: the shot / asset and which it is.
`@task`: the folders between the shot and the scene (`0001/hip`).
`@hip`, `@label`: the scene file and its version (`v003`).
`@range`: the shot's frame range from the project settings.
`@cache`, `@render`: the shot's cache and render folders.

Feed it to __Hassan Shot Task__, or to any TOP that takes `@hip`.
"""


def _shots_parms():
    g = hou.ParmTemplateGroup()
    g.append(hou.StringParmTemplate("root", "Project", 1, default_value=("$JOB",),
                                    string_type=hou.stringParmType.FileReference, file_type=hou.fileType.Directory,
                                    help="The project folder (with cache/pipeline.json)."))
    g.append(hou.MenuParmTemplate("kind", "Type", ("shot", "asset"), ("Shots", "Assets")))
    g.append(hou.StringParmTemplate("entities", "Shots", 1, default_value=("*",),
                                    help="Shot / asset names to include (pattern: SH0*)."))
    g.append(hou.StringParmTemplate("scenes", "Scenes", 1, default_value=("*",),
                                    help="Scene file names to include (pattern: *_FX_*)."))
    return g


def build_shots() -> str:
    net = _topnet("build_hassan_shots")
    sub = net.createNode("subnet", "hassan_shots")
    gen = sub.createNode("pythonprocessor", "shots")
    gen.parm("generate").set(SHOTS_GENERATE)
    gen.parm("pdg_workitemlabel").set(2)          # expression
    gen.parm("pdg_workitemlabelexpr").set("`@entity` `@label`")
    sub.node("output0").setInput(0, gen)
    sub.layoutChildren()
    path = _asset(sub, "hassan::shots", "hassan_shots.hda", "Hassan Shots", "TOP_wedge", _shots_parms(), "",
                  SHOTS_HELP, inputs=(0, 0))
    net.destroy()
    return path


# ── Hassan Shot Task ──────────────────────────────────────────────────────────

SHOT_TASK_COMMAND = (HYTHON + ' "`chs("../batch_script")`" --hip "`@hip`" --task `chs("../task")` '
                     '--nodes "`chs("../nodes")`" `ifs(ch("../version_up"), "--version-up", "")` '
                     '`ifs(ch("../save"), "--save", "")`')

SHOT_TASK_HELP = """= Hassan Shot Task =

#type: node
#context: top
#internal: hassan::shot_task

\"\"\"Opens each upstream @hip in its own hython and saves its caches, renders, or flipbooks.\"\"\"

For each upstream work item with `@hip` (Hassan Shots), runs

`hython hassan_hou/batch.py --hip @hip --task <Task> --nodes <Nodes>`

which opens the scene and, for every node of the task's type whose name
matches __Nodes__:

Save Caches: Hassan Cache saves to disk.
Render: Hassan Render renders (no Scene Check questions in batch).
Flipbook: Hassan Flipbook draws its frames and movie.

A work item fails when a node does not write every file it should (a
File Cache that fails to cook does not raise in hython); Moseng's
Backpack is told which node failed, and the nodes after it are not run.

__Version Up__ first picks the next free version of each output (and,
with __Save Scene__, saves the scene so it remembers it).
"""


def _shot_task_parms():
    g = hou.ParmTemplateGroup()
    g.append(hou.MenuParmTemplate("task", "Task", ("caches", "renders", "flipbooks"),
                                  ("Save Caches (Hassan Cache)", "Render (Hassan Render)",
                                   "Flipbook (Hassan Flipbook)")))
    g.append(hou.StringParmTemplate("nodes", "Nodes", 1, default_value=("*",),
                                    help="Node names to run (pattern)."))
    g.append(hou.ToggleParmTemplate("version_up", "Version Up", default_value=True,
                                    help="Write a new version instead of overwriting."))
    g.append(_p(hou.ToggleParmTemplate, "save", "Save Scene", default_value=False,
                disable_when="{ version_up == 0 }", help="Save the scene after Version Up."))
    g.append(_script_parm("batch_script", "batch"))
    return g


def build_shot_task() -> str:
    net = _topnet("build_hassan_shot_task")
    sub = net.createNode("subnet", "hassan_shot_task")
    run = sub.createNode("genericgenerator", "run")
    run.setInput(0, sub.indirectInputs()[0])
    run.parm("pdg_command").set(SHOT_TASK_COMMAND)
    sub.node("output0").setInput(0, run)
    sub.layoutChildren()
    path = _asset(sub, "hassan::shot_task", "hassan_shot_task.hda", "Hassan Shot Task", "TOP_ropfetch",
                  _shot_task_parms(), "", SHOT_TASK_HELP, inputs=(1, 1))
    net.destroy()
    return path


# ── Hassan Library Thumbnails ─────────────────────────────────────────────────

THUMBS_GENERATE = '''from hassan_hou import batch, thumbnail

hda = self.topNode().parent()
for index, (folder, mesh) in enumerate(batch.library_models(hda.evalParm("folder"), hda.evalParm("missing_only"))):
    item = item_holder.addWorkItem(index=index)
    item.setStringAttrib("name", folder.rstrip("/").rsplit("/", 1)[-1])
    item.setStringAttrib("folder", folder)
    item.setStringAttrib("mesh", mesh)
    item.setStringAttrib("thumbnail", thumbnail.library_preview_path(folder))
'''

THUMBS_COMMAND = (HYTHON + ' "`chs("../thumbnail_script")`" "`@mesh`" "`@thumbnail`" `ch("../size")`')

THUMBS_HELP = """= Hassan Library Thumbnails =

#type: node
#context: top
#internal: hassan::library_thumbnails

\"\"\"Renders a thumbnail for every 3D asset of the Backpack library that has none.\"\"\"

Finds the 3D asset folders under __Folder__ (a folder with a mesh file —
.usd, .fbx, .obj, .abc, .bgeo — directly in it) and, with __Only Missing__,
keeps those without a preview image. Each work item renders the asset with
Karma (framed from a 3/4 view, grey dome and key light) to
`<asset folder>/<folder name>_preview.jpg`, which Moseng's Backpack shows as
the asset's thumbnail (Refresh in the app to see it).

USD assets render with their materials; other meshes render as clay.
"""


def _thumbs_parms():
    g = hou.ParmTemplateGroup()
    g.append(hou.StringParmTemplate("folder", "Folder", 1, default_value=("$BACKPACK/ASSETS/Models",),
                                    string_type=hou.stringParmType.FileReference,
                                    file_type=hou.fileType.Directory))
    g.append(hou.ToggleParmTemplate("missing_only", "Only Missing", default_value=True,
                                    help="Skip assets that already have a preview image."))
    g.append(hou.IntParmTemplate("size", "Size", 1, default_value=(512,), min=64, max=2048))
    g.append(_script_parm("thumbnail_script", "thumbnail"))
    return g


def build_library_thumbnails() -> str:
    net = _topnet("build_hassan_library_thumbnails")
    sub = net.createNode("subnet", "hassan_library_thumbnails")
    gen = sub.createNode("pythonprocessor", "assets")
    gen.parm("generate").set(THUMBS_GENERATE)
    gen.parm("pdg_workitemlabel").set(2)
    gen.parm("pdg_workitemlabelexpr").set("`@name`")
    render = sub.createNode("genericgenerator", "render")
    render.setInput(0, gen)
    render.parm("pdg_command").set(THUMBS_COMMAND)
    sub.node("output0").setInput(0, render)
    sub.layoutChildren()
    path = _asset(sub, "hassan::library_thumbnails", "hassan_library_thumbnails.hda", "Hassan Library Thumbnails",
                  "TOP_imagemagick", _thumbs_parms(), "", THUMBS_HELP, inputs=(0, 0))
    net.destroy()
    return path


# ── Hassan Cache (TOPs) ───────────────────────────────────────────────────────

CACHE_TOPS_GENERATE = '''from hassan_hou import cache_tops

hda = self.topNode().parent().parent()
for index, it in enumerate(cache_tops.items(hda)):
    item = item_holder.addWorkItem(index=index)
    for key in ("hip", "node", "label"):
        item.setStringAttrib(key, it[key])
    item.setIntAttrib("wedge", it["wedge"])
    for key in ("start", "end", "inc"):
        item.setFloatAttrib(key, it[key])
'''

CACHE_TOPS_COMMAND = (HYTHON + ' "`chs("../../job_script")`" --hip "`@hip`" --node "`@node`" --wedge `@wedge` '
                      '--start `@start` --end `@end` --inc `@inc`')

CACHE_TOPS_MODULE = '''import os

from hassan_hou import backpack, cache_tops, project


def detect(node):
    """Cache Folder: $CACHE when the scene has it (Hassan Project), else
    the shot's cache folder in the project."""
    node.parm("cache_dir").set("$CACHE" if project.variable("CACHE") else project.context()["cache"])


def version_up(node):
    cache_tops.version_up(node)


def latest(node):
    cache_tops.latest(node)


def versions_label(node):
    return cache_tops.status(node)


def open_folder(node):
    project.open_folder(os.path.dirname(node.evalParm("output")))


def cook(node):
    """Every work item through the TOP network, in the background."""
    cache_tops.cook(node)


def cancel(node):
    cache_tops.cancel(node)


def save_here(node):
    """Every work item in this Houdini, one after another."""
    cache_tops.run_local(node)
    backpack.notify("Hassan Cache (TOPs): %s v%d: saved" % (node.evalParm("name"), node.evalParm("version")))


def run(node):
    """Batch (Hassan Shot Task): every work item in this process."""
    cache_tops.run_local(node)


def show_tops(node):
    if hou.isUIAvailable():
        pane = hou.ui.paneTabOfType(hou.paneTabType.NetworkEditor)
        if pane is not None:
            pane.setPwd(node.node("topnet"))
''' + DEADLINE_FUNC

CACHE_TOPS_HELP = """= Hassan Cache (TOPs) =

#type: node
#context: sop
#internal: hassan::cache_tops

\"\"\"A Hassan Cache that cooks through its own TOP network: frames in parallel, or one simulation per wedge.\"\"\"

Writes the same products as Hassan Cache, which Moseng's Backpack lists
with their versions:

`<Cache Folder>/<Name>/v<N>/<Name>_v<N>.$F4.bgeo.sc`

__Save to Disk with TOPs__ saves the scene (the work items load it from
disk) and cooks the TOP network inside the node in the background. Each
work item is its own hython:

Simulation:
    One work item per wedge, every frame in order.
Frames in Parallel:
    A work item per __Frames per Task__ frames (for geometry that does not
    depend on the previous frame).
Single Frame:
    One file per wedge, at the current frame.

__Scheduler__ is where they cook: __This Computer__ (the TOP Local
Scheduler; __Processes__ is how many work items run at once) or
__Deadline__ (the TOP Deadline Scheduler, with the __Pool__, __Group__ and
__Priority__ of its job: Houdini stays open while the farm cooks, the
dialog and Moseng's Backpack's notice come as with This Computer).
__Skip Existing__ leaves out frames already on disk (Simulation:
wedges with every frame on disk), to finish a cache that stopped. __Show TOP Network__ opens the network with the work items and
their logs; __Cancel__ stops the cook. __Save to Disk Here__ writes the same
files in this Houdini, one after another, without TOPs. __Submit to
Deadline__ submits a Deadline job with a task per work item that needs
nothing of this Houdini afterwards (Moseng's Hassan's own submission, with
this Houdini's hython on each Worker).

== Wedges ==

With __Wedge__ on, each of the __Wedges__ is its own product,
`<Name>_w00`, `<Name>_w01`, …: each __Wedge Parameter__ (a parameter path,
absolute or relative to this node: `../popforce1/amplitude`) goes from its
__Start__ in the first wedge to its __End__ in the last. In expressions,
`ch("<this node>/wedge_index")` is the wedge being written (-1 otherwise).
__Load from Disk__ reads __Load Wedge__.

For values that are not a straight line (a list: seeds `5 7 11`), or to
link many parameters at once, put a __Hassan Wedge Linker__ above the cache.

__Version Up__ picks a version free in every wedge. Hassan Shot Task
(Save Caches) saves these nodes too, one work item after another.
"""


def _cache_tops_parms():
    g = hou.ParmTemplateGroup()
    g.append(_button("cook", "Save to Disk with TOPs", "cook",
                     "Save the scene, then cook every work item in the background.", join=True))
    g.append(_button("cancel", "Cancel", "cancel", join=True))
    g.append(_button("show_tops", "Show TOP Network", "show_tops"))
    g.append(_button("save_here", "Save to Disk Here", "save_here",
                     "Every work item in this Houdini, one after another (no TOPs).", join=True))
    g.append(_button("submit_deadline", "Submit to Deadline", "submit_deadline",
                     DEADLINE_HELP + " A task per work item."))
    g.append(hou.ToggleParmTemplate("loadfromdisk", "Load from Disk", default_value=False,
                                    help="Read the cache instead of cooking the input."))
    g.append(_p(hou.IntParmTemplate, "load_wedge", "Load Wedge", 1, default_value=(0,), min=0, max=10,
                hide_when="{ wedge == 0 }", disable_when="{ loadfromdisk == 0 }"))
    g.append(hou.SeparatorParmTemplate("sep1"))
    g.append(_folder_parm("cache_dir", "Cache Folder",
                          "Where the products of this shot go ($CACHE, or the shot's cache folder)."))
    g.append(_button("detect", "Detect from Scene", "detect"))
    g.append(hou.StringParmTemplate("name", "Name", 1, default_value=("$OS",),
                                    help="The product name in Moseng's Backpack (_w00, _w01, ... per wedge)."))
    _version_parms(g)
    g.append(hou.MenuParmTemplate("filetype", "File Type", (".bgeo.sc", ".vdb"), ("bgeo.sc", "VDB")))
    g.append(_p(hou.StringParmTemplate, "output", "Output File", 1, default_value=(
        '`chs("cache_dir")`/`chs("name")``chs("wedge_suffix")`/v`ch("version")`/'
        '`chs("name")``chs("wedge_suffix")`_v`ch("version")``ifs(ch("mode") == 2, "", "." + padzero(4, $F))`'
        '`chs("filetype")`',), disable_when=READ_ONLY))
    g.append(_button("open_folder", "Open Folder", "open_folder"))
    g.append(hou.SeparatorParmTemplate("sep2"))
    g.append(hou.MenuParmTemplate("mode", "Mode", ("sim", "frames", "single"),
                                  ("Simulation", "Frames in Parallel", "Single Frame"),
                                  help="Simulation: a work item per wedge, every frame in order. Frames in "
                                       "Parallel: a work item per Frames per Task frames."))
    g.append(_p(hou.IntParmTemplate, "batch", "Frames per Task", 1, default_value=(10,), min=1, max=100,
                min_is_strict=True, hide_when="{ mode != frames }"))
    g.append(_p(hou.FloatParmTemplate, "f", "Start/End/Inc", 3, default_value=(1001, 1100, 1),
                naming_scheme=hou.parmNamingScheme.Base1, default_expression=("$FSTART", "$FEND", ""),
                default_expression_language=(hou.scriptLanguage.Hscript,) * 3, disable_when="{ mode == single }"))
    g.append(hou.MenuParmTemplate("scheduler", "Scheduler", ("local", "deadline"), ("This Computer", "Deadline"),
                                  help="Where Save to Disk with TOPs cooks the work items: this computer's "
                                       "processes, or Deadline (Houdini stays open while it cooks)."))
    g.append(_p(hou.MenuParmTemplate, "maxprocsmenu", "Processes", ("0", "-1", "1"),
                ("1/4 of the CPUs", "CPUs Less One", "Custom"), help="How many work items run at once.",
                hide_when="{ scheduler != local }"))
    g.append(_p(hou.IntParmTemplate, "maxprocs", "Slots", 1, default_value=(2,), min=1, max=32, min_is_strict=True,
                hide_when="{ maxprocsmenu != 1 } { scheduler != local }"))
    g.append(_p(hou.StringParmTemplate, "dl_pool", "Pool", 1, help="The Deadline pool (empty: none).",
                hide_when="{ scheduler != deadline }"))
    g.append(_p(hou.StringParmTemplate, "dl_group", "Group", 1, help="The Deadline group (empty: none).",
                hide_when="{ scheduler != deadline }"))
    g.append(_p(hou.IntParmTemplate, "dl_priority", "Priority", 1, default_value=(50,), min=0, max=100,
                min_is_strict=True, max_is_strict=True, hide_when="{ scheduler != deadline }"))
    g.append(hou.ToggleParmTemplate("skipexisting", "Skip Existing", default_value=False,
                                    help="Leave out frames already on disk (Simulation: wedges with every frame "
                                         "on disk), e.g. to finish a cache that stopped."))
    g.append(hou.SeparatorParmTemplate("sep3"))
    g.append(hou.ToggleParmTemplate("wedge", "Wedge", default_value=False,
                                    help="Write a product per wedge (<Name>_w00, <Name>_w01, ...)."))
    g.append(_p(hou.IntParmTemplate, "wedgecount", "Wedges", 1, default_value=(3,), min=1, max=20,
                min_is_strict=True, disable_when="{ wedge == 0 }"))
    parms = hou.FolderParmTemplate("wedgeparms", "Wedge Parameters", folder_type=hou.folderType.MultiparmBlock,
                                   default_value=1)
    parms.setConditional(hou.parmCondType.DisableWhen, "{ wedge == 0 }")
    parms.addParmTemplate(hou.StringParmTemplate("wedgeparm#", "Parameter", 1,
                                                 help="A parameter path: /obj/sim/popforce1/amplitude, or "
                                                      "relative to this node: ../popforce1/amplitude."))
    parms.addParmTemplate(hou.FloatParmTemplate("wedgestart#", "Start", 1, default_value=(0,)))
    parms.addParmTemplate(hou.FloatParmTemplate("wedgeend#", "End", 1, default_value=(1,)))
    g.append(parms)
    g.append(_p(hou.IntParmTemplate, "wedge_index", "Wedge Index", 1, default_value=(-1,), hide_when=READ_ONLY,
                help="The wedge being written (-1 when not wedging)."))
    g.append(_p(hou.StringParmTemplate, "wedge_suffix", "Wedge Suffix", 1, default_expression=(
        'ifs(ch("wedge") && ch("wedgecount") > 0, "_w" + padzero(2, if(ch("wedge_index") >= 0, '
        'ch("wedge_index"), ch("load_wedge"))), "")',), default_expression_language=(hou.scriptLanguage.Hscript,),
        hide_when=READ_ONLY))
    g.append(_script_parm("job_script", "cache_tops"))
    return g


def build_cache_tops() -> str:
    geo = hou.node("/obj").createNode("geo", "build_hassan_cache_tops")
    sub = geo.createNode("subnet", "hassan_cache_tops")
    source = sub.indirectInputs()[0]
    write = sub.createNode("rop_geometry", "write")
    write.setInput(0, source)
    load = sub.createNode("file", "load")
    switch = sub.createNode("switch", "switch")
    switch.setInput(0, source)
    switch.setInput(1, load)
    sub.createNode("output", "output0").setInput(0, switch)
    tops = sub.createNode("topnet", "topnet")
    tops.node("geometryimport").destroy()
    tops.createNode("deadlinescheduler", "deadlinescheduler")
    items = tops.createNode("pythonprocessor", "items")
    items.parm("generate").set(CACHE_TOPS_GENERATE)
    cook = tops.createNode("genericgenerator", "cook")
    cook.setInput(0, items)
    cook.parm("pdg_command").set(CACHE_TOPS_COMMAND)
    for n in (items, cook):
        n.parm("pdg_workitemlabel").set(2)      # expression
        n.parm("pdg_workitemlabelexpr").set("`@label`")
    tops.layoutChildren()
    sub.layoutChildren()

    def link(node):
        w = node.node("write")
        w.parm("sopoutput").set('`chs("../output")`')
        w.parm("trange").setExpression('if(ch("../mode") == 2, 0, 1)')
        w.parm("initsim").setExpression('ch("../mode") == 0')
        _link(w, node, ("f1", "f2", "f3"))
        node.node("load").parm("file").set('`chs("../output")`')
        node.node("switch").parm("input").setExpression('ch("../loadfromdisk")')
        _link(node.node("topnet/localscheduler"), node, ("maxprocsmenu", "maxprocs"))
        node.node("topnet").parm("topscheduler").set(
            '`ifs(ch("../scheduler") == 1, "deadlinescheduler", "localscheduler")`')
        dl = node.node("topnet/deadlinescheduler")
        for name in ("pool", "group"):
            dl.parm("deadline_job" + name).set('`ifs(strlen(chs("../../dl_%s")), chs("../../dl_%s"), "none")`'
                                               % (name, name))
        dl.parm("deadline_jobpriority").setExpression('ch("../../dl_priority")')
        dl.parm("deadline_jobbatchname").set('Hassan $HIPNAME `chs("../../name")` v`ch("../../version")`')
        # deadlinecommand with this Houdini's environment: with an empty one it cannot read the user's
        # Deadline settings (the client certificate of a secured database).
        dl.parm("deadline_cmdinheritlocalenv").set(1)
    path = _asset(sub, "hassan::cache_tops", "hassan_cache_tops.hda", "Hassan Cache (TOPs)", "SOP_filecache",
                  _cache_tops_parms(), CACHE_TOPS_MODULE, CACHE_TOPS_HELP, ON_CREATED_DETECT, (1, 1), link)
    geo.destroy()
    return path


# ── Hassan Wedge Linker ───────────────────────────────────────────────────────

# The wedge of the linked Hassan Cache (TOPs): the one being written, else
# its Load Wedge; 0 with no cache or Wedge off.
LINKER_INDEX = ('if(strlen(chs("cache")) == 0, 0, if(ch(chs("cache") + "/wedge") == 0, 0, '
                'if(ch(chs("cache") + "/wedge_index") >= 0, ch(chs("cache") + "/wedge_index"), '
                'ch(chs("cache") + "/load_wedge"))))')
LINKER_COUNT = 'if(strlen(chs("cache")) == 0, 1, max(ch(chs("cache") + "/wedgecount"), 1))'
LINKER_T = 'if(ch("count") > 1, clamp(ch("index"), 0, ch("count") - 1) / (ch("count") - 1), 0)'
# A channel's value (mode: 0 Start to End, 1 List, 2 Random); hassan_hou
# cache_tops.linker_values() computes the same in Python.
LINKER_VALUE = ('if(ch("mode#") == 1, atof(arg(chs("values#"), ch("index") % max(argc(chs("values#")), 1))), '
                'ch("start#") + (ch("end#") - ch("start#")) * '
                'if(ch("mode#") == 2, rand(ch("index") * 7.31 + ch("seed#") * 101.3 + 0.17), ch("t")))')


def _linker_vector(c):
    """Component `c` of a vector channel's value (a List holds 3 numbers per wedge)."""
    axis = "xyz"[c]
    return ('if(ch("mode#") == 1, atof(arg(chs("values#"), (ch("index") %% max(floor(argc(chs("values#")) / 3), 1)) '
            '* 3 + %d)), ch("vstart#%s") + (ch("vend#%s") - ch("vstart#%s")) * if(ch("mode#") == 2, '
            'rand(ch("index") * 7.31 + ch("seed#") * 101.3 + 0.17 + %d * 13.7), ch("t")))' % (c, axis, axis, axis, c))


LINKER_VEX = r"""
// Hassan Wedge Linker: the wedge's values as detail attributes.
int count = chi("../channels");
for (int i = 1; i <= count; i++) {
    string s = itoa(i);
    string name = chs("../name" + s);
    if (name == "") continue;
    if (chs("../type" + s) == "vector") {
        vector v = chv("../vvalue" + s);
        setdetailattrib(0, name, v, "set");
    } else {
        float value = ch("../value" + s);
        setdetailattrib(0, name, value, "set");
    }
}
setdetailattrib(0, "wedgeindex", chi("../index"), "set");
"""

LINKER_MODULE = """def _status(message, warning=False):
    # Warnings open a dialog, the rest goes to the status bar.
    from hassan_hou import messages
    (messages.warning if warning else messages.status)(message, "Hassan Wedge Linker")


def _is_cache(n):
    return n.type().name().startswith("hassan::cache_tops")


def cache(node):
    path = node.evalParm("cache")
    return node.node(path) if path else None


def find_cache(node):
    \"\"\"The Hassan Cache (TOPs) below this node, else the only one beside it.\"\"\"
    seen, todo = set(), list(node.outputs())
    while todo:
        n = todo.pop(0)
        if n.sessionId() in seen:
            continue
        seen.add(n.sessionId())
        if _is_cache(n):
            node.parm("cache").set(node.relativePathTo(n))
            return n
        todo.extend(n.outputs())
    found = [n for n in node.parent().children() if _is_cache(n)]
    if len(found) == 1:
        node.parm("cache").set(node.relativePathTo(found[0]))
        return found[0]
    return None


def _targets(node, path):
    \"\"\"The parameters a path names: one parameter, or every component of
    a parameter tuple (`../xf/s`).\"\"\"
    parm = node.parm(path) or hou.parm(path)
    if parm is not None:
        return [parm]
    tup = node.parmTuple(path) or hou.parmTuple(path)
    return list(tup) if tup is not None else []


def link(node):
    \"\"\"Each channel's Parameters read its value (channel references). A
    Float channel drives a parameter or every component of a tuple; a
    Vector channel drives a tuple's first three components.\"\"\"
    done, missing = [], []
    for i in range(1, node.evalParm("channels") + 1):
        vector = node.parm("type%d" % i).evalAsString() == "vector"
        for path in node.evalParm("parms%d" % i).split():
            parms = _targets(node, path)
            if not parms or (vector and len(parms) < 3):
                missing.append(path)
                continue
            for c, parm in enumerate(parms[:3] if vector else parms):
                source = ("vvalue%d%s" % (i, "xyz"[c])) if vector else ("value%d" % i)
                parm.setExpression('ch("%s/%s")' % (parm.node().relativePathTo(node), source),
                                   hou.exprLanguage.Hscript)
                done.append(parm.path())
    message = "linked %d parameters" % len(done)
    if missing:
        message += "; not found: " + ", ".join(missing)
    _status(message, bool(missing))
    return done


def info(node):
    c = cache(node)
    if c is None:
        return "No Hassan Cache (TOPs): pick one or Find Cache"
    if not _is_cache(c):
        return "%s is not a Hassan Cache (TOPs)" % c.name()
    if not c.evalParm("wedge"):
        return "Wedge is off on %s: every value is the first wedge's" % c.name()
    writing = c.evalParm("wedge_index") >= 0
    return "w%02d of %d wedges (%s)" % (node.evalParm("index"), c.evalParm("wedgecount"),
                                         "being written" if writing else "%s's Load Wedge" % c.name())
"""

LINKER_ON_CREATED = """node = kwargs["node"]
node.hdaModule().find_cache(node)
"""

LINKER_HELP = """= Hassan Wedge Linker =

#type: node
#context: sop
#internal: hassan::wedge_linker

\"\"\"A value per wedge of a Hassan Cache (TOPs), linked to any parameters.\"\"\"

Reads the wedge of a __Hassan Cache (TOPs)__ (found below this node when
it is created, or __Find Cache__): the one being written, otherwise the
cache's __Load Wedge__, so changing Load Wedge previews a wedge here too.

Each __Channel__ gives a value for that wedge:

Start to End:
    Goes from __Start__ (first wedge) to __End__ (last wedge).
List:
    One of the __Values__ per wedge, in order (`5 7 11`; repeats when there
    are more wedges). A Vector channel takes three numbers per wedge
    (`1 0 0  0 1 0`).
Random:
    A random value between __Start__ and __End__ per wedge (the same every
    time for a __Seed__).

A channel is a __Float__ or a __Vector__ (a color, a direction).

__Link Parameters__ makes every parameter in a channel's __Parameters__
(paths relative to this node or absolute, separated by spaces:
`../popforce1/amplitude ../sim/seed`) read the channel's value with a
channel reference. A Float channel given a parameter tuple (`../xf/s`)
drives each component; a Vector channel drives a tuple (`../color1/color`).
Or reference it yourself: `ch("../wedge_linker1/value1")`,
`ch("../wedge_linker1/vvalue1x")`.

The geometry passes through with the values as detail attributes
(`f@<name>`, `v@<name>`) and `i@wedgeindex`.

Turn __Wedge__ on and set __Wedges__ on the cache; the cache writes each
wedge as its own product.
"""


def _linker_parms():
    g = hou.ParmTemplateGroup()
    g.append(hou.StringParmTemplate("cache", "Hassan Cache (TOPs)", 1, string_type=hou.stringParmType.NodeReference,
                                    tags={"opfilter": "!!SOP!!", "oprelative": "."},
                                    help="Whose wedge to follow."))
    g.append(_button("find_cache", "Find Cache", "find_cache",
                     "The Hassan Cache (TOPs) below this node, else the only one beside it.", join=True))
    g.append(_button("link", "Link Parameters", "link",
                     "Make every channel's Parameters read its value."))
    g.append(_p(hou.StringParmTemplate, "info", "Wedge", 1, default_expression=("hou.phm().info(hou.pwd())",),
                default_expression_language=(hou.scriptLanguage.Python,), disable_when=READ_ONLY))
    channels = hou.FolderParmTemplate("channels", "Channels", folder_type=hou.folderType.MultiparmBlock,
                                      default_value=1)
    channels.addParmTemplate(hou.StringParmTemplate("name#", "Name", 1, default_value=("value#",),
                                                    help="The detail attribute with this channel's value."))
    channels.addParmTemplate(hou.MenuParmTemplate("type#", "Type", ("float", "vector"), ("Float", "Vector")))
    channels.addParmTemplate(hou.MenuParmTemplate("mode#", "Values", ("range", "list", "random"),
                                                  ("Start to End", "List", "Random")))
    channels.addParmTemplate(_p(hou.FloatParmTemplate, "start#", "Start", 1, default_value=(0,),
                                hide_when="{ mode# == list } { type# == vector }",
                                help="The first wedge's value (Random: the lowest)."))
    channels.addParmTemplate(_p(hou.FloatParmTemplate, "end#", "End", 1, default_value=(1,),
                                hide_when="{ mode# == list } { type# == vector }",
                                help="The last wedge's value (Random: the highest)."))
    channels.addParmTemplate(_p(hou.FloatParmTemplate, "vstart#", "Start", 3, default_value=(0, 0, 0),
                                hide_when="{ mode# == list } { type# == float }",
                                help="The first wedge's value (Random: the lowest)."))
    channels.addParmTemplate(_p(hou.FloatParmTemplate, "vend#", "End", 3, default_value=(1, 1, 1),
                                hide_when="{ mode# == list } { type# == float }",
                                help="The last wedge's value (Random: the highest)."))
    channels.addParmTemplate(_p(hou.StringParmTemplate, "values#", "Values", 1, default_value=("0 1 2",),
                                hide_when="{ mode# != list }",
                                help="A value per wedge, separated by spaces (Vector: three numbers per wedge); "
                                     "repeats when there are more wedges."))
    channels.addParmTemplate(_p(hou.IntParmTemplate, "seed#", "Seed", 1, default_value=(0,),
                                hide_when="{ mode# != random }"))
    channels.addParmTemplate(_p(hou.FloatParmTemplate, "value#", "Value", 1, default_expression=(LINKER_VALUE,),
                                default_expression_language=(hou.scriptLanguage.Hscript,), disable_when=READ_ONLY,
                                hide_when="{ type# == vector }",
                                help="This wedge's value: ch(\"<this node>/value#\")."))
    channels.addParmTemplate(_p(hou.FloatParmTemplate, "vvalue#", "Value", 3,
                                default_expression=tuple(_linker_vector(c) for c in range(3)),
                                default_expression_language=(hou.scriptLanguage.Hscript,) * 3, disable_when=READ_ONLY,
                                hide_when="{ type# == float }",
                                help="This wedge's value: ch(\"<this node>/vvalue#x\") (y, z)."))
    channels.addParmTemplate(hou.StringParmTemplate("parms#", "Parameters", 1,
                                                    help="Parameter paths that Link Parameters links to the value "
                                                         "(relative to this node or absolute, separated by spaces)."))
    g.append(channels)
    for name, label, expr, cls in (("index", "Wedge Index", LINKER_INDEX, hou.IntParmTemplate),
                                   ("count", "Wedge Count", LINKER_COUNT, hou.IntParmTemplate),
                                   ("t", "Wedge Position", LINKER_T, hou.FloatParmTemplate)):
        g.append(_p(cls, name, label, 1, default_expression=(expr,),
                    default_expression_language=(hou.scriptLanguage.Hscript,), hide_when=READ_ONLY))
    return g


def build_wedge_linker() -> str:
    geo = hou.node("/obj").createNode("geo", "build_hassan_wedge_linker")
    sub = geo.createNode("subnet", "hassan_wedge_linker")
    attribs = sub.createNode("attribwrangle", "attributes")
    attribs.parm("class").set("detail")
    attribs.parm("snippet").set(LINKER_VEX.strip() + "\n")
    attribs.setInput(0, sub.indirectInputs()[0])
    sub.createNode("output", "output0").setInput(0, attribs)
    sub.layoutChildren()
    path = _asset(sub, "hassan::wedge_linker", "hassan_wedge_linker.hda", "Hassan Wedge Linker", "TOP_wedge",
                  _linker_parms(), LINKER_MODULE, LINKER_HELP, LINKER_ON_CREATED, (0, 1))
    geo.destroy()
    return path


# ── Hassan Wedge Compare ──────────────────────────────────────────────────────

COMPARE_CODE = '''from hassan_hou import wedge_compare

wedge_compare.cook(hou.pwd())
'''

COMPARE_MODULE = '''import os

from hassan_hou import project, wedge_compare


def _status(message, warning=False):
    """Warnings open a dialog, the rest goes to the status bar."""
    from hassan_hou import messages
    (messages.warning if warning else messages.status)(message, "Hassan Wedge Compare")


def find_cache(node):
    if wedge_compare.find_cache(node) is None:
        _status("no Hassan Cache (TOPs) beside this node", True)


def contact_sheet(node):
    """Draw the wedges into the shot's render folder (versioned, with an MP4)."""
    folder = wedge_compare.contact_sheet(node)
    _status("wrote " + folder)
    return folder


def open_folder(node):
    project.open_folder(wedge_compare.sheet_folder(node))


def status(node):
    return wedge_compare.status(node)
'''

COMPARE_ON_CREATED = """node = kwargs["node"]
node.hdaModule().wedge_compare.find_cache(node)
"""

COMPARE_HELP = """= Hassan Wedge Compare =

#type: node
#context: sop
#internal: hassan::wedge_compare

\"\"\"The wedges of a Hassan Cache (TOPs) side by side, labelled, and a contact sheet of them.\"\"\"

Loads each wedge's file of a __Hassan Cache (TOPs)__ at the current frame
(as a Packed Disk Primitive, so heavy caches stay light) and lays them out
on a grid — on the ground (labels lying in front of each wedge), or
facing the front (labels below) — labelled `w02` and, with __Show Values__,
what changes in that wedge (its Wedge Parameters and Hassan Wedge Linker
channels). `i@wedge` holds each wedge's number; the labels are in the
`labels` group. __Status__ tells which wedges are not on disk at this frame.

__Wedges__ picks which: `*` for all, or numbers and ranges (`0-3 5`).

__Make Contact Sheet__ draws the grid with an OpenGL ROP (framed
automatically) into `<Render Folder>/<cache name>_wedges/v###/` — the
current frame, or the cache's frame range with an MP4 — which Moseng's
Backpack lists as media with its versions.
"""


def _compare_parms():
    g = hou.ParmTemplateGroup()
    g.append(hou.StringParmTemplate("cache", "Hassan Cache (TOPs)", 1, string_type=hou.stringParmType.NodeReference,
                                    tags={"opfilter": "!!SOP!!", "oprelative": "."}))
    g.append(_button("find_cache", "Find Cache", "find_cache", "The first Hassan Cache (TOPs) beside this node."))
    g.append(hou.StringParmTemplate("wedges", "Wedges", 1, default_value=("*",),
                                    help="* for all, or numbers and ranges: 0-3 5."))
    g.append(_p(hou.StringParmTemplate, "status", "Status", 1, default_expression=("hou.phm().status(hou.pwd())",),
                default_expression_language=(hou.scriptLanguage.Python,), disable_when=READ_ONLY))
    g.append(hou.MenuParmTemplate("layout", "Layout", ("xz", "xy"), ("Grid on the Ground", "Grid Facing the Front")))
    g.append(hou.IntParmTemplate("columns", "Columns", 1, default_value=(0,), min=0, max=10,
                                 help="0: as square as it gets."))
    g.append(hou.FloatParmTemplate("spacing", "Spacing", 1, default_value=(1.25,), min=1, max=3,
                                   help="Cell size, times the largest wedge."))
    g.append(hou.ToggleParmTemplate("labels", "Labels", default_value=True))
    g.append(_p(hou.ToggleParmTemplate, "label_values", "Show Values", default_value=True,
                disable_when="{ labels == 0 }", help="What changes in each wedge, under its number."))
    g.append(_p(hou.FloatParmTemplate, "labelsize", "Label Size", 1, default_value=(0.08,), min=0.01, max=0.5,
                disable_when="{ labels == 0 }", help="Text height, times the largest wedge."))
    g.append(hou.SeparatorParmTemplate("sep1"))
    g.append(_button("contact_sheet", "Make Contact Sheet", "contact_sheet",
                     "Draw the grid into <Render Folder>/<cache name>_wedges/v###/.", join=True))
    g.append(_button("open_folder", "Open Folder", "open_folder"))
    g.append(hou.MenuParmTemplate("sheet_range", "Frames", ("current", "range"),
                                  ("Current Frame", "The Cache's Frame Range")))
    g.append(hou.IntParmTemplate("res", "Resolution", 2, default_value=(1920, 1080),
                                 naming_scheme=hou.parmNamingScheme.Base1))
    g.append(_p(hou.ToggleParmTemplate, "movie", "Make Movie (MP4)", default_value=True,
                disable_when="{ sheet_range == current }"))
    g.append(_p(hou.FloatParmTemplate, "frame", "Frame", 1, default_expression=("$F",),
                default_expression_language=(hou.scriptLanguage.Hscript,), hide_when=READ_ONLY))
    return g


def build_wedge_compare() -> str:
    geo = hou.node("/obj").createNode("geo", "build_hassan_wedge_compare")
    sub = geo.createNode("subnet", "hassan_wedge_compare")
    py = sub.createNode("python", "compare")
    py.parm("python").set(COMPARE_CODE)
    sub.createNode("output", "output0").setInput(0, py)
    sub.layoutChildren()
    path = _asset(sub, "hassan::wedge_compare", "hassan_wedge_compare.hda", "Hassan Wedge Compare", "SOP_merge",
                  _compare_parms(), COMPARE_MODULE, COMPARE_HELP, COMPARE_ON_CREATED, (0, 0))
    geo.destroy()
    return path


BUILDERS = {
    "shots": build_shots,
    "shot_task": build_shot_task,
    "library_thumbnails": build_library_thumbnails,
    "cache_tops": build_cache_tops,
    "wedge_linker": build_wedge_linker,
    "wedge_compare": build_wedge_compare,
}

if __name__ == "__main__":
    for name in sys.argv[1:] or list(BUILDERS):
        print("wrote", BUILDERS[name]())
    shutil.rmtree(os.path.join(OTLS, "backup"), ignore_errors=True)
