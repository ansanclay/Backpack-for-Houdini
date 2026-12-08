"""Builds the TOP (PDG) HDAs:

    otls/hassan_shots.hda               TOP "Hassan Shots"               (hassan::shots)
    otls/hassan_shot_task.hda           TOP "Hassan Shot Task"           (hassan::shot_task)
    otls/hassan_library_thumbnails.hda  TOP "Hassan Library Thumbnails"  (hassan::library_thumbnails)

    hython tools/build_hassan_tops.py

Run it with Houdini 20.5.

Hassan Shots makes a work item per shot (or asset) scene of a Moseng's
Backpack project — the latest version of each Houdini scene — with its
@hip, @entity, @range, @cache, @render. Hassan Shot Task opens each @hip in
its own hython and saves its Hassan Caches / renders its Hassan Renders /
Hassan Flipbooks (hassan_hou/batch.py). Hassan Library Thumbnails renders
a Karma thumbnail for every 3D asset folder of the Backpack library that
has none (hassan_hou/thumbnail.py).
"""

import os
import shutil

import hou

from build_hassan_pipeline import OTLS, _asset, _p

SCRIPT_PATH = ('__import__("hassan_hou.%s", fromlist=["x"]).__file__.replace(chr(92), "/")')


def _topnet(name):
    return hou.node("/obj").createNode("topnet", name)


def _script_parm(name, module):
    """Hidden: the path of a hassan_hou script, for the work items' hython."""
    return _p(hou.StringParmTemplate, name, name, 1, default_expression=(SCRIPT_PATH % module,),
              default_expression_language=(hou.scriptLanguage.Python,), hide_when="{ 1 == 1 }")


HYTHON = '"$HFS/bin/hython"'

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


if __name__ == "__main__":
    for f in (build_shots, build_shot_task, build_library_thumbnails):
        print("wrote", f())
    shutil.rmtree(os.path.join(OTLS, "backup"), ignore_errors=True)
