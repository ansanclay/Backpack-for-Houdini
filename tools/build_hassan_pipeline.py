"""Builds the pipeline HDAs:

    otls/hassan_project.hda      OBJ "Hassan Project"      (hassan::project)
    otls/hassan_cache.hda        SOP "Hassan Cache"        (hassan::cache)
    otls/hassan_cache_load.hda   SOP "Hassan Cache Load"   (hassan::cache_load)
    otls/hassan_render.hda       LOP "Hassan Render"       (hassan::render)
    otls/hassan_publish.hda      LOP "Hassan Publish"      (hassan::publish)
    otls/hassan_flipbook.hda     OBJ "Hassan Flipbook"     (hassan::flipbook)
    otls/hassan_scene_check.hda  OBJ "Hassan Scene Check"  (hassan::scene_check)
    otls/hassan_camera.hda       OBJ "Hassan Camera"       (hassan::camera)

    hython tools/build_hassan_pipeline.py [name ...]

Run it with Houdini 20.5 (the oldest supported) so every newer version
loads the assets. They read the scene's place in a Moseng's Backpack
project through hassan_hou.project and write where the Project Browser
looks:

    caches   <cache folder>/<name>/v<N>/<name>_v<N>.$F4.bgeo.sc   (products)
    publish  <cache folder>/<name>/v###/<name>_v###.usd           (products)
    renders  <render folder>/v###/<name>/<name>.$F4.exr           (media, layers)
    flipbook <render folder>/<name>/v###/<name>.$F4.jpg (+ .mp4)  (media)
"""

import os
import shutil
import sys

import hou

OTLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "otls")
READ_ONLY = "{ 1 == 1 }"


def _p(cls, *args, hide_when=None, disable_when=None, **kwargs):
    t = cls(*args, **kwargs)
    if hide_when:
        t.setConditional(hou.parmCondType.HideWhen, hide_when)
    if disable_when:
        t.setConditional(hou.parmCondType.DisableWhen, disable_when)
    return t


# A button runs its module's function through hassan_hou.messages.press, so
# what goes wrong shows in a dialog instead of a traceback in the console.
PRESS = "from hassan_hou import messages; messages.press(kwargs, '%s')"


def _button(name, label, call, help_text="", join=False):
    t = hou.ButtonParmTemplate(name, label, script_callback=PRESS % call,
                               script_callback_language=hou.scriptLanguage.Python, help=help_text)
    if join:
        t.setJoinWithNext(True)
    return t


def _callback(t, call):
    t.setScriptCallback(PRESS % call)
    t.setScriptCallbackLanguage(hou.scriptLanguage.Python)
    return t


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


def _asset(sub, type_name, file_name, label, icon, parms, module, help_text, on_created=None,
           inputs=(0, 0), link=None, extra_info=None, ignore_external=False):
    """`sub` (a subnet with the asset's contents) as the asset `type_name`;
    `link(node)` then wires the contents to the asset's parameters."""
    path = _fresh(file_name)
    node = sub.createDigitalAsset(name=type_name, hda_file_name=path, description=label,
                                  min_num_inputs=inputs[0], max_num_inputs=inputs[1],
                                  ignore_external_references=ignore_external)
    _finish(node, path, label, icon, parms, module, help_text, on_created)
    d = node.type().definition()
    if link is not None:
        node.allowEditingOfContents()
        link(node)
        d.updateFromNode(node)
    if extra_info:
        d.setExtraInfo(extra_info)
        d.save(path, node)
    node.matchCurrentDefinition()
    return path


# Warnings while a node is being placed go to the status bar, not a dialog.
ON_CREATED_DETECT = '''from hassan_hou import messages
node = kwargs["node"]
with messages.quiet():
    node.hdaModule().detect(node)
'''

# The Submit to Deadline button of a cache (hassan_hou/deadline.py).
DEADLINE_FUNC = '''

def submit_deadline(node):
    from hassan_hou import deadline
    deadline.submit([node])
'''
DEADLINE_HELP = "A Deadline job that writes the same files (this Houdini's hython on each Deadline Worker)."

# Shared by the HDAs with versions; each module defines _versions_folder(node)
# (where the v<N> folders are) and _VFMT (how a version folder is written).
VERSION_FUNCS = '''

def version_up(node):
    """The next version after every one on disk."""
    found = project.versions(_versions_folder(node))
    node.parm("version").set(max(found + [node.evalParm("version") - 1]) + 1)


def latest(node):
    """The newest version on disk."""
    found = project.versions(_versions_folder(node))
    if found:
        node.parm("version").set(found[-1])


def versions_label(node):
    found = project.versions(_versions_folder(node))
    return ", ".join(_VFMT % v for v in found) if found else "none yet"


def open_folder(node):
    project.open_folder(os.path.dirname(node.evalParm("output")))


def _status(message, warning=False):
    """Warnings open a dialog, the rest goes to the status bar."""
    from hassan_hou import messages
    (messages.warning if warning else messages.status)(message, node_label)
'''


def _version_parms(g, max_version=50):
    g.append(hou.IntParmTemplate("version", "Version", 1, default_value=(1,), min=1, max=max_version,
                                 min_is_strict=True))
    g.append(_button("version_up", "Version Up", "version_up", "The next version after every one on disk.",
                     join=True))
    g.append(_button("latest", "Latest", "latest", "The newest version on disk."))
    g.append(_p(hou.StringParmTemplate, "versions", "On Disk", 1,
                default_expression=("hou.phm().versions_label(hou.pwd())",),
                default_expression_language=(hou.scriptLanguage.Python,), disable_when=READ_ONLY))


def _folder_parm(name, label, help_text):
    return hou.StringParmTemplate(name, label, 1, string_type=hou.stringParmType.FileReference,
                                  file_type=hou.fileType.Directory, help=help_text)


def _range_parms(g, trange_items=("off", "normal"), condition=""):
    g.append(_p(hou.MenuParmTemplate, "trange", "Evaluate As", trange_items,
                ("Single Frame", "Frame Range")[:len(trange_items)], default_value=1,
                disable_when=condition or None))
    g.append(_p(hou.FloatParmTemplate, "f", "Start/End/Inc", 3, default_value=(1001, 1100, 1),
                naming_scheme=hou.parmNamingScheme.Base1,
                default_expression=("$FSTART", "$FEND", ""),
                default_expression_language=(hou.scriptLanguage.Hscript,) * 3,
                disable_when=(condition + " " if condition else "") + "{ trange == off }"))


def _res_parm(help_text="From the project settings (cache/pipeline.json)."):
    return hou.IntParmTemplate("res", "Resolution", 2, default_value=(1920, 1080),
                               naming_scheme=hou.parmNamingScheme.Base1, help=help_text)


def _link(inner, node, names):
    """Channel-reference `names` on `inner` to the same parms on `node`."""
    for name in names:
        inner.parm(name).set(node.parm(name))


# ── Hassan Project ────────────────────────────────────────────────────────────
#
# TD Globals (Pype's td::Globals) for a Moseng's Backpack project: Project
# (pick a project / shot / versions, Save File, Load File), Scene (frame
# range, resolution, renderer, shutter) and Storage (folders → variables).

PROJECT_MODULE = '''import os

from hassan_hou import messages, project, versions


def _status(message, warning=False):
    """Warnings open a dialog, the rest goes to the status bar."""
    (messages.warning if warning else messages.status)(message, "Hassan Project")


def _ask(text, yes):
    """A yes / Cancel question; without a UI the answer is no."""
    if not hou.isUIAvailable():
        _status(text + " (no UI to ask: not done)", True)
        return False
    return hou.ui.displayMessage(text, buttons=(yes, "Cancel"), severity=hou.severityType.Warning,
                                 default_choice=1, close_choice=1, title="Hassan Project") == 0


def _folders(folder):
    try:
        return sorted(n for n in os.listdir(folder) if n[:1] != "." and os.path.isdir(os.path.join(folder, n)))
    except OSError:
        return []


def _root(node):
    """The project folder: Projects Folder / Project."""
    parent, name = node.evalParm("projects_dir").strip(), node.evalParm("project").strip()
    return project._slash(os.path.join(parent, name)) if parent and name else ""


def _kind(node):
    kind = node.parm("kind").evalAsString()
    return "" if kind == "none" else kind


def _entity_folder(node):
    root, kind, entity = _root(node), _kind(node), node.evalParm("entity").strip()
    return project.entity_folder(root, kind, entity) if root and kind and entity else ""


def scene_file(node, version=0):
    """The scene file the Project tab points at (Scene Version, or `version`)."""
    root, kind, entity = _root(node), _kind(node), node.evalParm("entity").strip()
    if not (root and kind and entity):
        return ""
    return project.scene_file(root, kind, entity, node.evalParm("work").strip(),
                              version or node.evalParm("scene_version"))


def projects_dir_menu(node):
    """The folder and the folders in it."""
    folder = project._slash(node.evalParm("projects_dir"))
    if not os.path.isdir(folder):
        return []
    items = [folder, folder]
    for name in _folders(folder):
        items += [folder + "/" + name] * 2
    return items


def project_menu(node):
    folder = node.evalParm("projects_dir")
    items = []
    for name in _folders(folder):
        known = os.path.isfile(os.path.join(folder, name, "cache", "pipeline.json"))
        items += [name, name if known else name + "   (not a project yet)"]
    return items


def entity_menu(node):
    root, kind = _root(node), _kind(node)
    items = []
    for name in project.entities(root, kind) if root and kind else []:
        items += [name, name]
    return items


def work_menu(node):
    items = []
    for name in _folders(_entity_folder(node)):
        if name.isdigit():
            items += [name, name]
    return items


def scene_version_menu(node):
    items = []
    for number, path in versions.siblings(scene_file(node)).items():
        items += [str(number), os.path.basename(path)]
    return items


def _fill(node, ctx):
    """Type, name and storage folders of the scene at `ctx`."""
    node.parm("kind").set(ctx["kind"] or "none")
    node.parm("entity").set(ctx["entity"])
    node.parm("assets").set(ctx["assets"])
    node.parm("cache").set(ctx["cache"])
    node.parm("render").set(ctx["render"])


def _settings(node, ctx):
    node.parm("fps").set(ctx["fps"])
    node.parmTuple("frange").set(ctx["range"])
    node.parmTuple("res").set(ctx["resolution"])


def detect(node):
    """Everything from the open scene's place in its project."""
    hip = hou.hipFile.path()
    ctx = project.context(hip)
    _settings(node, ctx)
    if not ctx["root"]:
        for name in ("assets", "cache", "render"):   # Type and Name stay for picking a shot
            node.parm(name).set(ctx[name])
        _status("no cache/pipeline.json above this scene; using folders next to the hip file.", True)
        return
    _fill(node, ctx)
    node.parm("projects_dir").set(os.path.dirname(ctx["root"]))
    node.parm("project").set(ctx["project"])
    if ctx["entity"]:
        rel = os.path.relpath(os.path.dirname(hip), project.entity_folder(ctx["root"], ctx["kind"], ctx["entity"]))
        work = os.path.normpath(rel).split(os.sep)[0]
        if work.isdigit():
            node.parm("work").set(work)
    if versions.number_of(hip):
        node.parm("scene_version").set(versions.number_of(hip))


def target_changed(node):
    """Another project, type or shot / asset: its folders and settings."""
    path = scene_file(node)
    ctx = project.context(path) if path else None
    if ctx and ctx["root"]:
        _fill(node, ctx)
        _settings(node, ctx)


def work_up(node):
    """The work folder after every one on disk (0001 → 0002)."""
    current = node.evalParm("work").strip()
    found = [int(n) for n in _folders(_entity_folder(node)) if n.isdigit()]
    number = max(found + [int(current) - 1 if current.isdigit() else 0]) + 1
    node.parm("work").set(str(number).zfill(max(len(current), 4)))


def scene_version_up(node):
    """The scene version after every one on disk."""
    found = list(versions.siblings(scene_file(node)))
    node.parm("scene_version").set(max(found + [node.evalParm("scene_version") - 1]) + 1)


def save_file(node):
    """Save the scene as Scene File. The folders, the project settings and
    the shot / asset entry are made when missing; the variables and the
    timeline are set first, so the file has them."""
    root, kind, entity = _root(node), _kind(node), node.evalParm("entity").strip()
    if not root:
        _status("pick the Projects Folder and the Project first.", True)
        return
    if not kind or not entity:
        _status("pick a shot or an asset (Type and Name) first.", True)
        return
    path = scene_file(node)
    there = versions.siblings(path).get(node.evalParm("scene_version"))
    if there and not _ask("%s is already there. Overwrite it?" % os.path.basename(there), "Overwrite"):
        return
    start, end = node.evalParmTuple("frange")
    done = project.register(root, kind, entity, (start, end), node.evalParm("fps"), node.evalParmTuple("res"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    ctx = project.context(path)
    _fill(node, ctx)
    project.set_variables(ctx)
    project.apply_timeline(node.evalParm("fps"), start, end)
    note = node.evalParm("note")
    node.parm("note").set("")
    hou.hipFile.save(path)
    if note:
        versions.record(path, note)
    extra = {"project": "; %s is a Moseng's Backpack project now" % os.path.basename(root),
             "entity": "; %s added to the project" % entity}.get(done, "")
    _status("saved " + os.path.basename(path) + extra)


def load_file(node):
    """Open Scene File."""
    path = versions.siblings(scene_file(node)).get(node.evalParm("scene_version"))
    if not path:
        _status("%s is not there." % (scene_file(node) or "The scene file"), True)
        return
    if not hou.isUIAvailable():
        hou.hipFile.load(path, suppress_save_prompt=True)
        return
    import hdefereval
    hdefereval.executeDeferred(_load, path)   # after this callback: loading replaces this node


def _load(path):
    try:
        hou.hipFile.load(path)
    except hou.OperationInterrupted:
        pass
    except Exception as exc:
        messages.report(exc, "Hassan Project")


def save_version(node):
    """Save the scene as its next version with the note (Moseng's
    Backpack shows the note next to the version)."""
    if hou.hipFile.isNewFile():
        _status("save the scene once first (Save File, or File > Save As).", True)
        return
    note = node.evalParm("note")
    node.parm("note").set("")
    path = versions.save_next(note)
    _status("saved " + os.path.basename(path))


def last_note(node):
    infos = versions.notes(hou.hipFile.path())
    label = versions.label_of(hou.hipFile.path())
    info = infos.get(label)
    if not info:
        return "%s: no note" % (label or "this file")
    return "%s: %s (%s)" % (label, info.get("comment") or "-", info.get("user", ""))


def set_frame_range(node):
    """The scene's FPS and frame range."""
    start, end = node.evalParmTuple("frange")
    project.apply_timeline(node.evalParm("fps"), start, end)
    _status("%g fps, frames %d-%d" % (node.evalParm("fps"), start, end))


def set_resolution(node):
    width, height = node.evalParm("res_preset").split("x")
    node.parmTuple("res").set((int(width), int(height)))


def _ctx(node):
    return {"root": _root(node), "kind": _kind(node), "entity": node.evalParm("entity").strip(),
            "assets": node.evalParm("assets"), "cache": node.evalParm("cache"), "render": node.evalParm("render")}


def _set(node):
    values = project.set_variables(_ctx(node))
    return ", ".join("$%s" % k for k, v in values.items() if v) + " set"


def set_variables(node):
    _status(_set(node))


def apply(node):
    """Set Variables and Set Frame Range."""
    text = _set(node)
    start, end = node.evalParmTuple("frange")
    project.apply_timeline(node.evalParm("fps"), start, end)
    _status(text + "; %g fps, frames %d-%d" % (node.evalParm("fps"), start, end))


def open_root(node):
    project.open_folder(_root(node) or hou.text.expandString("$HIP"))


def open_cache(node):
    project.open_folder(node.evalParm("cache"))


def open_render(node):
    project.open_folder(node.evalParm("render"))
'''

PROJECT_HELP = """= Hassan Project =

#type: node
#context: obj
#internal: hassan::project

\"\"\"The scene's project, shot and settings: opens and saves shot scenes, sets scene variables, FPS, frame range and resolution.\"\"\"

On creation it reads the open scene's place in its project (__Detect from
Scene__ reads it again): the nearest folder above the hip file with
`cache/pipeline.json` (Moseng's Backpack's Project Browser writes it), the
shot or asset folder inside a scenes / assets folder, and the versions:

`<Projects Folder>/<Project>/work/<shot>/<Work Version>/hip/<project>_<shot>_v<Scene Version>.hip`

__Apply to Scene__ does __Set Variables__ and __Set Frame Range__.

== Project ==

Projects Folder, Project, Type, Name, Work Version, Scene Version:
    Pick from the folders and files on disk, or type a new one. Picking a
    project, type or shot reads its folders, FPS, frame range and
    resolution. __Version Up__ takes the next version after every one on disk.
Scene File:
    The file they point at (`.hiplc` with an Indie license).
__Save File__:
    Saves the scene as Scene File (asks before overwriting), after setting
    the variables and the timeline so the file has them. A new shot or
    asset goes into the project's settings with this frame range; a folder
    without `cache/pipeline.json` becomes a Moseng's Backpack project.
    __Note__ is recorded with the version.
__Load File__:
    Opens Scene File.
__Save Version__:
    Saves the open scene as its next version (`_v003` → `_v004`) and
    records __Note__ where the Project Browser shows it
    (`cache/versions/<scene folder>/<name>_#v#.json`).

== Scene ==

__Start/End__ sets the scene's frame range as soon as it changes; __Set
Frame Range__ sets FPS and frame range. Resolution (with presets), Renderer
and Shutter Angle are the scene's: Hassan Render takes the resolution
(and the renderer when placed), Hassan Flipbook the resolution, Hassan
Camera the resolution and shutter (__Resolution from Project__), and Hassan
Scene Check checks FPS and frame range against this node. Other nodes can
reference them: `ch("/obj/<this>/resx")`.

== Storage ==

__Set Variables__ sets scene variables (saved with the hip file):

`$JOB`, `$PROJECT`:
    The project folder.
`$ENTITY`, `$SHOT` or `$ASSET`:
    The shot or asset name.
`$ASSETS`:
    The project's asset folder.
`$CACHE`:
    The shot's cache folder (`<project>/bake/<shot>`); Hassan Cache writes there.
`$RENDER`:
    The shot's render folder: Hassan Render writes `$RENDER/v001/beauty/beauty.$F4.exr`
    and Moseng's Backpack lists it as media with its version and layers.
"""

# TD Globals' resolution presets, then more.
RESOLUTIONS = (
    ("2048x1556", "Film 2K - 2048x1556"), ("1024x778", "Film 1K - 1024x778"), ("512x389", "Film 512 - 512x389"),
    ("1920x1080", "HD 1080"), ("960x540", "HD 540"), ("2048x1240", "2K gnk - 2048x1240"),
    ("1024x620", "1K gnk - 1024x620"), ("1280x720", "HD 720"), ("3840x2160", "UHD 4K"), ("4096x2160", "DCI 4K"),
    ("2048x1080", "DCI 2K"),
)


def _menu(t, func):
    """A menu of the asset module's `func(node)` beside the field."""
    t.setItemGeneratorScript('kwargs["node"].hdaModule().%s(kwargs["node"])' % func)   # one line: an expression
    t.setItemGeneratorScriptLanguage(hou.scriptLanguage.Python)
    t.setMenuType(hou.menuType.StringReplace)
    return t


def _project_parms():
    g = hou.ParmTemplateGroup()
    g.append(_button("detect", "Detect from Scene", "detect",
                     "Read the project, shot, versions and settings again from the hip file's location.", join=True))
    g.append(_button("apply", "Apply to Scene", "apply", "Set Variables and Set Frame Range."))

    tab = hou.FolderParmTemplate("project_tab", "Project", folder_type=hou.folderType.Tabs)
    tab.addParmTemplate(_menu(hou.StringParmTemplate(
        "projects_dir", "Projects Folder", 1, string_type=hou.stringParmType.FileReference,
        file_type=hou.fileType.Directory, help="The folder with the projects."), "projects_dir_menu"))
    tab.addParmTemplate(_callback(_menu(hou.StringParmTemplate(
        "project", "Project", 1, help="A project folder (with cache/pipeline.json; Save File makes one)."),
        "project_menu"), "target_changed"))
    tab.addParmTemplate(_callback(hou.MenuParmTemplate("kind", "Type", ("shot", "asset", "none"),
                                                       ("Shot", "Asset", "None")), "target_changed"))
    tab.addParmTemplate(_callback(_menu(_p(hou.StringParmTemplate, "entity", "Name", 1,
                                           disable_when="{ kind == none }", help="The shot or asset."),
                                        "entity_menu"), "target_changed"))
    work = _menu(hou.StringParmTemplate("work", "Work Version", 1, default_value=("0001",),
                                        help="The numbered folder in the shot folder (0001)."), "work_menu")
    work.setJoinWithNext(True)
    tab.addParmTemplate(work)
    tab.addParmTemplate(_button("work_up", "Version Up", "work_up", "The work folder after every one on disk."))
    ver = _menu(hou.IntParmTemplate("scene_version", "Scene Version", 1, default_value=(1,), min=1, max=999,
                                    min_is_strict=True), "scene_version_menu")
    ver.setJoinWithNext(True)
    tab.addParmTemplate(ver)
    tab.addParmTemplate(_button("scene_version_up", "Version Up", "scene_version_up",
                                "The scene version after every one on disk."))
    tab.addParmTemplate(_p(hou.StringParmTemplate, "scene_file", "Scene File", 1,
                           default_expression=("hou.phm().scene_file(hou.pwd())",),
                           default_expression_language=(hou.scriptLanguage.Python,), disable_when=READ_ONLY))
    tab.addParmTemplate(_button("save_file", "Save File", "save_file", "Save the scene as Scene File.", join=True))
    tab.addParmTemplate(_button("load_file", "Load File", "load_file", "Open Scene File."))
    tab.addParmTemplate(hou.SeparatorParmTemplate("sep1"))
    tab.addParmTemplate(hou.StringParmTemplate("note", "Note", 1, tags={"editor": "1", "editorlines": "2-6"},
                                               help="What the next version is for."))
    tab.addParmTemplate(_button("save_version", "Save Version", "save_version",
                                "Save the scene as its next version and record the note."))
    tab.addParmTemplate(_p(hou.StringParmTemplate, "last_note", "This Version", 1,
                           default_expression=("hou.phm().last_note(hou.pwd())",),
                           default_expression_language=(hou.scriptLanguage.Python,), disable_when=READ_ONLY))
    tab.addParmTemplate(hou.SeparatorParmTemplate("sep2"))
    tab.addParmTemplate(_button("open_root", "Open Project Folder", "open_root"))
    g.append(tab)

    scene = hou.FolderParmTemplate("scene_tab", "Scene", folder_type=hou.folderType.Tabs)
    scene.addParmTemplate(hou.FloatParmTemplate("fps", "FPS", 1, default_value=(24,), min=1, max=120))
    scene.addParmTemplate(_callback(hou.IntParmTemplate(
        "frange", "Start/End", 2, default_value=(1001, 1100),
        help="Sets the scene's frame range as soon as it changes."), "set_frame_range"))
    scene.addParmTemplate(_button("set_frame_range", "Set Frame Range", "set_frame_range",
                                  "Set the scene's FPS and frame range."))
    scene.addParmTemplate(hou.SeparatorParmTemplate("sep3"))
    res = hou.IntParmTemplate("res", "Resolution", 2, default_value=(1920, 1080),
                              help="Hassan Render, Flipbook and Camera take it; reference it elsewhere: "
                                   'ch("/obj/<this>/resx").')
    res.setJoinWithNext(True)
    scene.addParmTemplate(res)
    preset = _callback(hou.StringParmTemplate("res_preset", "Preset", 1, default_value=("1920x1080",),
                                              menu_items=[r[0] for r in RESOLUTIONS],
                                              menu_labels=[r[1] for r in RESOLUTIONS],
                                              menu_type=hou.menuType.Mini), "set_resolution")
    preset.hideLabel(True)
    scene.addParmTemplate(preset)
    scene.addParmTemplate(hou.StringParmTemplate("renderer", "Renderer", 1, default_value=("BRAY_HdKarma",),
                                                 menu_type=hou.menuType.Normal, item_generator_script=RENDERER_MENU,
                                                 item_generator_script_language=hou.scriptLanguage.Python,
                                                 help="Hassan Render placed in this scene starts with it."))
    scene.addParmTemplate(hou.FloatParmTemplate("shutter_angle", "Shutter Angle", 1, default_value=(180,), min=0,
                                                max=360, help="Hassan Camera's shutter (180 = half a frame)."))
    g.append(scene)

    storage = hou.FolderParmTemplate("storage_tab", "Storage", folder_type=hou.folderType.Tabs)
    storage.addParmTemplate(_folder_parm("assets", "Asset Folder", "Becomes $ASSETS."))
    storage.addParmTemplate(_folder_parm("cache", "Cache Folder", "Becomes $CACHE."))
    storage.addParmTemplate(_folder_parm("render", "Render Folder", "Becomes $RENDER."))
    storage.addParmTemplate(hou.SeparatorParmTemplate("sep4"))
    storage.addParmTemplate(_button("set_variables", "Set Variables", "set_variables",
                                    "Set $JOB, $PROJECT, $ENTITY, $SHOT / $ASSET, $ASSETS, $CACHE, $RENDER."))
    storage.addParmTemplate(_button("open_cache", "Open Cache Folder", "open_cache", join=True))
    storage.addParmTemplate(_button("open_render", "Open Render Folder", "open_render"))
    g.append(storage)
    return g


def build_project() -> str:
    sub = hou.node("/obj").createNode("subnet", "hassan_project")
    group = sub.parmTemplateGroup()
    group.hideFolder("Transform", True)   # as in TD Globals: only its own tabs show
    group.hideFolder("Subnet", True)
    for t in _project_parms().entries():
        group.append(t)
    return _asset(sub, "hassan::project", "hassan_project.hda", "Hassan Project", "MISC_folder",
                  group, PROJECT_MODULE, PROJECT_HELP, ON_CREATED_DETECT)


# ── Hassan Cache ──────────────────────────────────────────────────────────────

CACHE_MODULE = '''import os

from hassan_hou import project

node_label = "Hassan Cache"
_VFMT = "v%d"


def detect(node):
    """Cache Folder: $CACHE when the scene has it (Hassan Project), else
    the shot's cache folder in the project."""
    node.parm("cache_dir").set("$CACHE" if project.variable("CACHE") else project.context()["cache"])


def _versions_folder(node):
    return node.evalParm("cache_dir") + "/" + node.evalParm("name")
''' + VERSION_FUNCS + '''

def save(node):
    node.node("filecache").parm("execute").pressButton()


def save_background(node):
    node.node("filecache").parm("cookoutputnode").pressButton()


def run(node):
    """Batch (Hassan Shot Task, Deadline): save, in this process."""
    save(node)
''' + DEADLINE_FUNC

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
Name as a product with its versions; its "Import to Houdini" brings one back
(or Hassan Cache Load).

__Version Up__ picks the next free version, __Latest__ the newest on disk.
Save in Background uses the File Cache's TOP network.

__Submit to Deadline__ saves the scene and submits a Deadline job that
writes the same files: each task runs this Houdini's hython (Deadline's
CommandLine plugin, so any Houdini version), one task for a Simulation,
else __Frames per Task__ frames each. Submit to Deadline on the Moseng's
Hassan shelf submits every cache and render of the scene, each cache
waiting for the caches above it.
"""


def _cache_parms():
    g = hou.ParmTemplateGroup()
    g.append(_button("save", "Save to Disk", "save", join=True))
    g.append(_button("save_background", "Save to Disk in Background", "save_background", join=True))
    g.append(_button("submit_deadline", "Submit to Deadline", "submit_deadline", DEADLINE_HELP))
    g.append(hou.ToggleParmTemplate("loadfromdisk", "Load from Disk", default_value=False,
                                    help="Read the cache instead of cooking the input."))
    g.append(hou.SeparatorParmTemplate("sep1"))
    g.append(_folder_parm("cache_dir", "Cache Folder",
                          "Where the products of this shot go ($CACHE, or the shot's cache folder)."))
    g.append(_button("detect", "Detect from Scene", "detect"))
    g.append(hou.StringParmTemplate("name", "Name", 1, default_value=("$OS",),
                                    help="The product name in Moseng's Backpack."))
    _version_parms(g)
    g.append(hou.MenuParmTemplate("filetype", "File Type", (".bgeo.sc", ".vdb"), ("bgeo.sc", "VDB")))
    g.append(_p(hou.StringParmTemplate, "output", "Output File", 1,
                default_expression=('chs("filecache/sopoutput")',), disable_when=READ_ONLY))
    g.append(_button("open_folder", "Open Folder", "open_folder"))
    g.append(hou.SeparatorParmTemplate("sep2"))
    g.append(hou.ToggleParmTemplate("timedependent", "Time Dependent Cache", default_value=True))
    _range_parms(g, condition="{ timedependent == 0 }")
    g.append(hou.ToggleParmTemplate("cachesim", "Simulation", default_value=True,
                                    help="Cook every frame in order (for simulations)."))
    return g


def build_cache() -> str:
    geo = hou.node("/obj").createNode("geo", "build_hassan_cache")
    sub = geo.createNode("subnet", "hassan_cache")
    fc = sub.createNode("filecache", "filecache")
    fc.setInput(0, sub.indirectInputs()[0])
    sub.createNode("output", "output0").setInput(0, fc)
    sub.layoutChildren()

    def link(node):
        fc = node.node("filecache")
        fc.parm("filemethod").set("constructed")
        fc.parm("enableversion").set(1)
        fc.parm("hardenbasename").set(0)       # keep the reference to Name
        fc.parm("basedir").set('`chs("../cache_dir")`')
        fc.parm("basename").set('`chs("../name")`')
        _link(fc, node, ("loadfromdisk", "version", "filetype", "timedependent", "trange", "f1", "f2", "f3",
                         "cachesim"))
    path = _asset(sub, "hassan::cache", "hassan_cache.hda", "Hassan Cache", "SOP_filecache", _cache_parms(),
                  CACHE_MODULE, CACHE_HELP, ON_CREATED_DETECT, (0, 1), link)
    geo.destroy()
    return path


# ── Hassan Cache Load ─────────────────────────────────────────────────────────

CACHE_LOAD_MODULE = '''import os

from hassan_hou import project

node_label = "Hassan Cache Load"


def detect(node):
    node.parm("cache_dir").set("$CACHE" if project.variable("CACHE") else project.context()["cache"])
    products = _products(node)
    if products and not node.evalParm("product"):
        node.parm("product").set(products[0])
    resolve(node)


def _products(node):
    """Folders of the cache folder with versions or cache files in them."""
    folder = node.evalParm("cache_dir")
    try:
        names = sorted(os.listdir(folder), key=str.lower)
    except OSError:
        return []
    out = []
    for n in names:
        path = os.path.join(folder, n)
        if os.path.isdir(path) and not n.startswith(".") and \\
                (project.versions(path) or project.sequence_pattern(path)):
            out.append(n)
    return out


def product_menu(node):
    items = []
    for n in _products(node):
        items += [n, n]
    return items


def version_menu(node):
    folder = node.evalParm("cache_dir") + "/" + node.evalParm("product")
    items = ["latest", "Latest"]
    for v in reversed(project.versions(folder)):
        items += ["v%d" % v, "v%d" % v]
    return items


def resolve(node):
    """Set File to the product version's cache (a $F sequence or a file)."""
    folder = node.evalParm("cache_dir") + "/" + node.evalParm("product")
    found = project.versions(folder)
    choice = node.evalParm("version")
    if found:
        number = found[-1] if choice in ("", "latest") else int(choice.lstrip("vV") or found[-1])
        names = [n for n in os.listdir(folder) if n[:1] in "vV" and n[1:].isdigit() and int(n[1:]) == number]
        folder = folder + "/" + (names[0] if names else "v%d" % number)
    pattern = project.sequence_pattern(folder, node.evalParm("product")) or ""
    node.parm("file").set(pattern)
    node.parm("loaded").set(os.path.basename(folder) if pattern else "nothing found")


def open_folder(node):
    project.open_folder(os.path.dirname(node.evalParm("file")))
'''

CACHE_LOAD_HELP = """= Hassan Cache Load =

#type: node
#context: sop
#internal: hassan::cache_load

\"\"\"Loads a product of the shot's cache folder: pick its name and a version (or Latest).\"\"\"

Lists the products in the Cache Folder (`$CACHE`, as Hassan Cache writes
them: `<Name>/v<N>/…`) and loads the chosen version's files with a File SOP
(frame sequences as `$F4`). __Latest__ follows the newest version: press
__Reload__ after a new one is written.
"""


def _cache_load_parms():
    g = hou.ParmTemplateGroup()
    g.append(_callback(_folder_parm("cache_dir", "Cache Folder", "$CACHE, or any shot's cache folder."),
                       "resolve"))
    g.append(_button("detect", "Detect from Scene", "detect"))
    product = hou.StringParmTemplate("product", "Product", 1, menu_type=hou.menuType.Normal,
                                     item_generator_script="kwargs['node'].hdaModule().product_menu(kwargs['node'])",
                                     item_generator_script_language=hou.scriptLanguage.Python)
    g.append(_callback(product, "resolve"))
    version = hou.StringParmTemplate("version", "Version", 1, default_value=("latest",),
                                     menu_type=hou.menuType.Normal,
                                     item_generator_script="kwargs['node'].hdaModule().version_menu(kwargs['node'])",
                                     item_generator_script_language=hou.scriptLanguage.Python)
    g.append(_callback(version, "resolve"))
    g.append(_p(hou.StringParmTemplate, "loaded", "Loaded", 1, disable_when=READ_ONLY))
    g.append(_button("reload", "Reload", "resolve", "Look for new versions and reload the files.", join=True))
    g.append(_button("open_folder", "Open Folder", "open_folder"))
    g.append(_p(hou.StringParmTemplate, "file", "File", 1, disable_when=READ_ONLY))
    g.append(hou.MenuParmTemplate("missingframe", "Missing Frames", ("error", "empty"),
                                  ("Report Error", "No Geometry"), default_value=1))
    return g


def build_cache_load() -> str:
    geo = hou.node("/obj").createNode("geo", "build_hassan_cache_load")
    sub = geo.createNode("subnet", "hassan_cache_load")
    file_sop = sub.createNode("file", "file")
    sub.createNode("output", "output0").setInput(0, file_sop)
    sub.layoutChildren()

    def link(node):
        _link(node.node("file"), node, ("file", "missingframe"))
    path = _asset(sub, "hassan::cache_load", "hassan_cache_load.hda", "Hassan Cache Load", "SOP_file",
                  _cache_load_parms(), CACHE_LOAD_MODULE, CACHE_LOAD_HELP, ON_CREATED_DETECT, (0, 0), link)
    geo.destroy()
    return path


# ── Hassan Render ─────────────────────────────────────────────────────────────

RENDERER_MENU = '''items = []
for name, label in zip(hou.lop.availableRendererNames(), hou.lop.availableRendererLabels()):
    items += [name, label]
return items'''

RENDER_MODULE = '''import os

from hassan_hou import project, scene_check

node_label = "Hassan Render"
_VFMT = "v%03d"


def detect(node):
    node.parm("render_dir").set("$RENDER" if project.variable("RENDER") else project.context()["render"])
    from_project(node)
    renderer = project.settings()["renderer"]   # the scene's Hassan Project
    if renderer:
        node.parm("renderer").set(renderer)


def from_project(node):
    node.parmTuple("res").set(project.settings()["resolution"])


def _versions_folder(node):
    return node.evalParm("render_dir")
''' + VERSION_FUNCS + '''

def _prepare(node):
    os.makedirs(os.path.dirname(node.evalParm("output")), exist_ok=True)


def run(node):
    """Render in this process (batch: no questions)."""
    _prepare(node)
    node.node("render").render()


def render(node):
    if node.evalParm("check") and not scene_check.confirm_render("rendering"):
        return
    _prepare(node)
    node.node("render").parm("execute").pressButton()


def render_background(node):
    if node.evalParm("check") and not scene_check.confirm_render("rendering"):
        return
    _prepare(node)
    node.node("render").parm("executebackground").pressButton()


def submit_deadline(node):
    if node.evalParm("check") and not scene_check.confirm_render("submitting to Deadline"):
        return
    from hassan_hou import deadline
    deadline.submit([node])
'''

RENDER_HELP = """= Hassan Render =

#type: node
#context: lop
#internal: hassan::render

\"\"\"Renders the stage into the shot's render folder, versioned, where Moseng's Backpack lists it as media.\"\"\"

A USD Render ROP (any Hydra renderer: Karma CPU / XPU, Arnold, …) that writes

`<Render Folder>/v<###>/<Name>/<Name>.$F4.exr`

The Render Folder is `$RENDER` when the scene has it (Hassan Project), else
the shot's render folder. Moseng's Backpack's Project Browser shows the
render with its versions; each Name in a version (beauty, fx, …) is a layer.

__Resolution__ (and, when placed, __Renderer__) comes from the scene's
Hassan Project, else the project settings. __Check Scene First__ runs
Hassan Scene Check before rendering (missing files, frame range, versions).

__Submit to Deadline__ saves the scene and submits a Deadline job that
renders the same frames, __Frames per Task__ frames a task, with this
Houdini's hython (Deadline's CommandLine plugin, so any Houdini version).
"""


def _render_parms():
    g = hou.ParmTemplateGroup()
    g.append(_button("render", "Render to Disk", "render", join=True))
    g.append(_button("render_background", "Render to Disk in Background", "render_background", join=True))
    g.append(_button("submit_deadline", "Submit to Deadline", "submit_deadline",
                     "A Deadline job that renders the same frames (this Houdini's hython on each Deadline Worker)."))
    g.append(hou.ToggleParmTemplate("check", "Check Scene First", default_value=True,
                                    help="Run Hassan Scene Check before rendering."))
    g.append(hou.SeparatorParmTemplate("sep1"))
    g.append(hou.StringParmTemplate("renderer", "Renderer", 1, default_value=("BRAY_HdKarma",),
                                    menu_type=hou.menuType.Normal, item_generator_script=RENDERER_MENU,
                                    item_generator_script_language=hou.scriptLanguage.Python))
    g.append(hou.StringParmTemplate("camera", "Camera", 1,
                                    help="Camera prim; empty: the render settings' camera."))
    g.append(hou.ToggleParmTemplate("use_res", "Override Resolution", default_value=True))
    g.append(_p(hou.IntParmTemplate, "res", "Resolution", 2, default_value=(1920, 1080),
                naming_scheme=hou.parmNamingScheme.Base1, disable_when="{ use_res == 0 }"))
    g.append(_button("from_project", "Resolution from Project", "from_project"))
    g.append(hou.SeparatorParmTemplate("sep2"))
    g.append(_folder_parm("render_dir", "Render Folder", "$RENDER, or the shot's render folder."))
    g.append(_button("detect", "Detect from Scene", "detect"))
    g.append(hou.StringParmTemplate("name", "Name", 1, default_value=("beauty",),
                                    help="The layer: a version can hold several (beauty, fx, …)."))
    _version_parms(g, 999)
    g.append(_p(hou.StringParmTemplate, "output", "Output Picture", 1, default_value=(
        '`chs("render_dir")`/v`padzero(3, ch("version"))`/`chs("name")`/`chs("name")`.$F4.exr',),
        disable_when=READ_ONLY))
    g.append(_button("open_folder", "Open Folder", "open_folder"))
    g.append(hou.SeparatorParmTemplate("sep3"))
    _range_parms(g)
    return g


def build_render() -> str:
    sub = hou.node("/stage").createNode("subnet", "hassan_render")
    # ROP LOPs end a branch: the stage passes through beside them.
    rop = sub.createNode("usdrender_rop", "render")
    rop.setInput(0, sub.indirectInputs()[0])
    out = sub.node("output0") or sub.createNode("output", "output0")
    out.setInput(0, sub.indirectInputs()[0])
    sub.layoutChildren()

    def link(node):
        rop = node.node("render")
        rop.parm("outputimage").set(
            '`chs("../render_dir")`/v`padzero(3, ch("../version"))`/`chs("../name")`/`chs("../name")`.$F4.exr')
        rop.parm("override_res").set('`ifs(ch("../use_res"), "specific", "")`')
        rop.parm("override_camera").set('`chs("../camera")`')
        rop.parm("renderer").set('`chs("../renderer")`')
        _link(rop, node, ("trange", "f1", "f2", "f3"))
        rop.parm("res_user1").set(node.parm("res1"))
        rop.parm("res_user2").set(node.parm("res2"))
    path = _asset(sub, "hassan::render", "hassan_render.hda", "Hassan Render", "ROP_karma", _render_parms(),
                  RENDER_MODULE, RENDER_HELP, ON_CREATED_DETECT, (1, 1), link)
    return path


# ── Hassan Publish ────────────────────────────────────────────────────────────

PUBLISH_MODULE = '''import os
import shutil

from hassan_hou import project, thumbnail

node_label = "Hassan Publish"
_VFMT = "v%03d"


def detect(node):
    node.parm("cache_dir").set("$CACHE" if project.variable("CACHE") else project.context()["cache"])


def _versions_folder(node):
    return node.evalParm("cache_dir") + "/" + node.evalParm("name")
''' + VERSION_FUNCS + '''

def run(node):
    """Write the USD (+ thumbnail, + library copy). Returns the USD path."""
    out = node.evalParm("output")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    node.node("publish").render()
    thumb = os.path.join(os.path.dirname(out), "thumbnail.jpg")
    if node.evalParm("thumbnail"):
        thumbnail.render(out, thumb, 512, node.evalParm("thumb_renderer"))
    if node.evalParm("library"):
        if "$BACKPACK" in node.parm("library_dir").unexpandedString() and not project.variable("BACKPACK"):
            _status("$BACKPACK is not set (send something from Moseng's Backpack once); "
                    "not copied to the library.", True)
        else:
            name = node.evalParm("name")
            folder = os.path.join(node.evalParm("library_dir"), name)
            os.makedirs(folder, exist_ok=True)
            shutil.copy2(out, os.path.join(folder, name + os.path.splitext(out)[1]))
            if os.path.isfile(thumb):
                shutil.copy2(thumb, thumbnail.library_preview_path(folder))
    return out


def publish(node):
    if os.path.exists(node.evalParm("output")) and hou.isUIAvailable():
        if hou.ui.displayMessage("%s exists. Overwrite it?" % os.path.basename(node.evalParm("output")),
                                 buttons=("Version Up", "Overwrite", "Cancel"), close_choice=2) == 0:
            version_up(node)
    out = run(node)
    _status("published " + out)
'''

PUBLISH_HELP = """= Hassan Publish =

#type: node
#context: lop
#internal: hassan::publish

\"\"\"Publishes the stage as a versioned USD asset of the project (and, optionally, of the Backpack library).\"\"\"

Writes `<Cache Folder>/<Name>/v<###>/<Name>_v<###>.usd` (flattened by
default: one file that needs nothing else), which the Project Browser lists
as a product, with a Karma `thumbnail.jpg` next to it.

__Copy to Library__ also copies it to
`<Library Folder>/<Name>/<Name>.usd` with `<Name>_preview.jpg`: a 3D asset
of the Moseng's Backpack library (`$BACKPACK/ASSETS/Models/3D_Assets/…`)
with its thumbnail.
"""


def _publish_parms():
    g = hou.ParmTemplateGroup()
    g.append(_button("publish", "Publish", "publish"))
    g.append(hou.SeparatorParmTemplate("sep1"))
    g.append(_folder_parm("cache_dir", "Cache Folder", "$CACHE, or the shot's / asset's cache folder."))
    g.append(_button("detect", "Detect from Scene", "detect"))
    g.append(hou.StringParmTemplate("name", "Name", 1, default_value=("$OS",)))
    _version_parms(g, 999)
    g.append(_p(hou.StringParmTemplate, "output", "Output File", 1, default_value=(
        '`chs("cache_dir")`/`chs("name")`/v`padzero(3, ch("version"))`/`chs("name")`_v`padzero(3, ch("version"))`.usd',),
        disable_when=READ_ONLY))
    g.append(_button("open_folder", "Open Folder", "open_folder"))
    g.append(hou.MenuParmTemplate("savestyle", "Save Style",
                                  ("flattenimplicitlayers", "flattenalllayers", "separate", "flattenstage"),
                                  ("Flatten Implicit Layers", "Flatten All Layers", "Separate Layers",
                                   "Flatten Stage (one file)"), default_value=3))
    g.append(hou.SeparatorParmTemplate("sep2"))
    g.append(hou.ToggleParmTemplate("thumbnail", "Render Thumbnail", default_value=True))
    g.append(_p(hou.StringParmTemplate, "thumb_renderer", "Thumbnail Renderer", 1,
                default_value=("BRAY_HdKarma",), menu_type=hou.menuType.Normal,
                item_generator_script=RENDERER_MENU,
                item_generator_script_language=hou.scriptLanguage.Python, disable_when="{ thumbnail == 0 }"))
    g.append(hou.ToggleParmTemplate("library", "Copy to Library", default_value=False))
    library_dir = _folder_parm("library_dir", "Library Folder", "A 3D asset folder of the Backpack library.")
    library_dir.setDefaultValue(("$BACKPACK/ASSETS/Models/3D_Assets/Published",))
    library_dir.setConditional(hou.parmCondType.DisableWhen, "{ library == 0 }")
    g.append(library_dir)
    return g


def build_publish() -> str:
    sub = hou.node("/stage").createNode("subnet", "hassan_publish")
    rop = sub.createNode("usd_rop", "publish")
    rop.setInput(0, sub.indirectInputs()[0])
    out = sub.node("output0") or sub.createNode("output", "output0")
    out.setInput(0, sub.indirectInputs()[0])
    sub.layoutChildren()
    parms = _publish_parms()

    def link(node):
        rop = node.node("publish")
        rop.parm("lopoutput").set('`chs("../output")`')
        rop.parm("savestyle").set(node.parm("savestyle"))
        rop.parm("trange").set("off")
    path = _asset(sub, "hassan::publish", "hassan_publish.hda", "Hassan Publish", "ROP_usd", parms,
                  PUBLISH_MODULE, PUBLISH_HELP, ON_CREATED_DETECT, (1, 1), link)
    return path


# ── Hassan Flipbook ───────────────────────────────────────────────────────────

FLIPBOOK_MODULE = '''import os

from hassan_hou import media, project

node_label = "Hassan Flipbook"
_VFMT = "v%03d"


def detect(node):
    node.parm("render_dir").set("$RENDER" if project.variable("RENDER") else project.context()["render"])
    from_project(node)
    if not node.evalParm("camera"):
        cams = [n for n in hou.node("/obj").allSubChildren() if n.type().name() == "cam"]
        if cams:
            node.parm("camera").set(cams[0].path())


def from_project(node):
    node.parmTuple("res").set(project.settings()["resolution"])


def _versions_folder(node):
    return node.evalParm("render_dir") + "/" + node.evalParm("name")
''' + VERSION_FUNCS + '''

def _range(node):
    if node.evalParm("trange") == 0:
        return None
    return int(node.evalParm("f1")), int(node.evalParm("f2"))


def make_movie(node):
    """<name>.mp4 next to the frames (Houdini's hffmpeg)."""
    frames = _range(node)
    if frames is None:
        return None
    movie = media.make_movie(os.path.dirname(node.evalParm("output")), node.evalParm("name"), frames[0])
    if movie is None:
        _status("could not make the movie (hffmpeg)", True)
    return movie


def run(node):
    os.makedirs(os.path.dirname(node.evalParm("output")), exist_ok=True)
    node.node("rop/opengl").render()
    if node.evalParm("movie"):
        make_movie(node)


def flipbook(node):
    if not node.evalParm("camera"):
        _status("pick a camera first", True)
        return
    run(node)
    _status("wrote " + os.path.dirname(node.evalParm("output")))
'''

FLIPBOOK_HELP = """= Hassan Flipbook =

#type: node
#context: obj
#internal: hassan::flipbook

\"\"\"OpenGL flipbook of a camera into the shot's render folder, versioned, with an MP4.\"\"\"

Writes `<Render Folder>/<Name>/v<###>/<Name>.$F4.jpg` (and `<Name>.mp4` with
__Make Movie__, through Houdini's hffmpeg) at the project resolution.
Moseng's Backpack lists it as media with its versions. Works in batch
(hython) too, unlike the viewport flipbook.
"""


def _flipbook_parms():
    g = hou.ParmTemplateGroup()
    g.append(_button("flipbook", "Flipbook", "flipbook"))
    g.append(hou.SeparatorParmTemplate("sep1"))
    g.append(hou.StringParmTemplate("camera", "Camera", 1, string_type=hou.stringParmType.NodeReference,
                                    tags={"opfilter": "!!OBJ/CAMERA!!", "oprelative": "/"}))
    g.append(_res_parm())
    g.append(_button("from_project", "Resolution from Project", "from_project"))
    g.append(hou.StringParmTemplate("vobjects", "Objects", 1, default_value=("*",),
                                    help="The objects to draw (pattern)."))
    g.append(hou.SeparatorParmTemplate("sep2"))
    g.append(_folder_parm("render_dir", "Render Folder", "$RENDER, or the shot's render folder."))
    g.append(_button("detect", "Detect from Scene", "detect"))
    g.append(hou.StringParmTemplate("name", "Name", 1, default_value=("flipbook",)))
    _version_parms(g, 999)
    g.append(_p(hou.StringParmTemplate, "output", "Output Picture", 1, default_value=(
        '`chs("render_dir")`/`chs("name")`/v`padzero(3, ch("version"))`/`chs("name")`.$F4.jpg',),
        disable_when=READ_ONLY))
    g.append(_button("open_folder", "Open Folder", "open_folder"))
    g.append(hou.ToggleParmTemplate("movie", "Make Movie (MP4)", default_value=True))
    g.append(hou.SeparatorParmTemplate("sep3"))
    _range_parms(g)
    return g


def build_flipbook() -> str:
    sub = hou.node("/obj").createNode("subnet", "hassan_flipbook")
    ropnet = sub.createNode("ropnet", "rop")
    ropnet.createNode("opengl", "opengl").parm("camera").set("")

    def link(node):
        gl = node.node("rop/opengl")
        gl.parm("camera").set('`chs("../../camera")`')
        gl.parm("picture").set('`chs("../../render_dir")`/`chs("../../name")`/v`padzero(3, ch("../../version"))`'
                               '/`chs("../../name")`.$F4.jpg')
        gl.parm("tres").set(1)
        gl.parm("res1").set(node.parm("res1"))
        gl.parm("res2").set(node.parm("res2"))
        gl.parm("vobjects").set(node.parm("vobjects"))
        _link(gl, node, ("trange", "f1", "f2", "f3"))
    return _asset(sub, "hassan::flipbook", "hassan_flipbook.hda", "Hassan Flipbook", "ROP_opengl",
                  _flipbook_parms(), FLIPBOOK_MODULE, FLIPBOOK_HELP, ON_CREATED_DETECT, (0, 0), link,
                  ignore_external=True)   # the OpenGL ROP draws /obj


# ── Hassan Scene Check ────────────────────────────────────────────────────────

SCENE_CHECK_MODULE = '''from hassan_hou import scene_check


def check(node):
    # Escape $ and ` so the report shows paths as written.
    text = scene_check.report(scene_check.check())
    bs = chr(92)
    node.parm("report").set(text.replace(bs, bs + bs).replace("$", bs + "$").replace("`", bs + "`"))


def fix(node):
    done = scene_check.fix(scene_check.check())
    check(node)
    if hou.isUIAvailable():
        hou.ui.setStatusMessage("Hassan Scene Check: %d fixed" % done)
'''

SCENE_CHECK_HELP = """= Hassan Scene Check =

#type: node
#context: obj
#internal: hassan::scene_check

\"\"\"Finds what would break a render or a cache: missing files, absolute paths, frame range, variables, versions.\"\"\"

__Check__ lists:

* files a node reads that do not exist,
* absolute paths inside the project or the Backpack library (fixed to
  `$JOB/…` / `$BACKPACK/…`, so the scene moves with them), and paths outside both,
* FPS / frame range different from the project settings,
* `$JOB` / `$CACHE` / `$RENDER` not set to this shot,
* File Caches without versions, Hassan Renders about to overwrite a version.

__Fix__ applies every fix marked [fixable]. Hassan Render runs the same check
before rendering.
"""


def _scene_check_parms():
    g = hou.ParmTemplateGroup()
    g.append(_button("check", "Check", "check", join=True))
    g.append(_button("fix", "Fix", "fix", "Apply every fix marked [fixable], then check again."))
    g.append(_p(hou.StringParmTemplate, "report", "Report", 1, tags={"editor": "1", "editorlines": "10-40"},
                disable_when=READ_ONLY))
    return g


def build_scene_check() -> str:
    sub = hou.node("/obj").createNode("subnet", "hassan_scene_check")
    return _asset(sub, "hassan::scene_check", "hassan_scene_check.hda", "Hassan Scene Check", "MISC_present",
                  _scene_check_parms(), SCENE_CHECK_MODULE, SCENE_CHECK_HELP,
                  'kwargs["node"].hdaModule().check(kwargs["node"])\n')


# ── Hassan Camera ─────────────────────────────────────────────────────────────

# Camera parameters the asset shows (by parm name; tuples such as resx/resy come whole).
CAMERA_PARMS = ("resx", "aspect", "projection", "focal", "aperture", "orthowidth", "near", "far", "focus", "fstop",
                "shutter")

CAMERA_MODULE = '''from hassan_hou import project


def from_project(node):
    """Resolution (and shutter) from the scene's Hassan Project, else the project settings."""
    settings = project.settings()
    resx, resy = settings["resolution"]
    node.parm("resx").set(resx)
    node.parm("resy").set(resy)
    if settings["shutter"] is not None:
        node.parm("shutter").set(settings["shutter"])


def look_through(node):
    if not hou.isUIAvailable():
        return
    viewer = hou.ui.paneTabOfType(hou.paneTabType.SceneViewer)
    if viewer is not None:
        viewer.curViewport().setCamera(node.node("camera"))
'''

CAMERA_HELP = """= Hassan Camera =

#type: node
#context: obj
#internal: hassan::camera

\"\"\"A camera with the project's resolution.\"\"\"

On creation the resolution and shutter come from the scene's Hassan
Project (its Shutter Angle), else the resolution from the project settings
(`cache/pipeline.json`; __Resolution from Project__ reads them again). Look through it
like a camera (its representative node is the camera inside). Renderers and
Solaris take the camera inside: `<this node>/camera`.
"""


def build_camera() -> str:
    sub = hou.node("/obj").createNode("subnet", "hassan_camera")
    cam = sub.createNode("cam", "camera")
    cam_group = cam.parmTemplateGroup()
    group = sub.parmTemplateGroup()
    folder = hou.FolderParmTemplate("camera_folder", "Camera", folder_type=hou.folderType.Tabs)
    folder.addParmTemplate(_button("from_project", "Resolution from Project", "from_project", join=True))
    folder.addParmTemplate(_button("look_through", "Look Through", "look_through"))
    tuples = []
    for name in CAMERA_PARMS:
        t = cam.parm(name).parmTemplate()
        t.setConditional(hou.parmCondType.DisableWhen, "")
        t.setConditional(hou.parmCondType.HideWhen, "")
        folder.addParmTemplate(t)
        tuples.append(t.name())
    group.insertBefore(group.entries()[0], folder)

    def link(node):
        inner = node.node("camera")
        for name in tuples:
            inner.parmTuple(name).set(node.parmTuple(name))
    return _asset(sub, "hassan::camera", "hassan_camera.hda", "Hassan Camera", "OBJ_camera", group,
                  CAMERA_MODULE, CAMERA_HELP, 'kwargs["node"].hdaModule().from_project(kwargs["node"])\n',
                  (0, 1), link, extra_info="rep=./camera")


BUILDERS = {
    "project": build_project,
    "cache": build_cache,
    "cache_load": build_cache_load,
    "render": build_render,
    "publish": build_publish,
    "flipbook": build_flipbook,
    "scene_check": build_scene_check,
    "camera": build_camera,
}


if __name__ == "__main__":
    for key in sys.argv[1:] or BUILDERS:
        print("wrote", BUILDERS[key]())
    shutil.rmtree(os.path.join(OTLS, "backup"), ignore_errors=True)
