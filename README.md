# Moseng's Hassan

**EN** | [한국어](#한국어)

---

## English

A Houdini Python plugin that receives PBR materials from **[Moseng's Backpack](https://github.com/ansanclay/Moseng-Backpack)** and automatically builds Redshift material networks — similar to how Megascans Bridge works.

---

### What it does

- Errors and warnings open a dialog (the traceback under Details) — from the HDAs' buttons, requests
  from Moseng's Backpack and failed Hassan Cache (TOPs) work items; progress goes to the status bar.
  Nothing is printed in a Houdini with a UI (on Windows a print opens the console window); without a
  UI (hython, TOP work items) messages are printed (`hassan_hou/messages.py`)
- Listens on `localhost:29700` for incoming material payloads
- Builds a complete **RS OpenPBR Material** network inside `/mat` — or, sent to
  Solaris, a **Redshift / Karma / MaterialX / Arnold / Arnold MaterialX** material inside the
  **Material Library LOP** you have active (open in the Network Editor, or
  selected; never created for you). Arnold MaterialX puts an Arnold **MtlX Color Correct** between
  albedo × AO and Base Color (plants: a referenced copy after the translucency too)
- Adds a single `rsTexture_<name>` node to the active Material Builder (for single-image sends)
- Links library files through **`$BACKPACK`**: texture paths inside the Backpack library are
  written as `$BACKPACK/…`, and `$BACKPACK` is set as a scene variable (saved with the hip file,
  like `$JOB`) unless it already points there (e.g. from `houdini.env`)
- Builds **Quixel 3D plants** in Solaris (`plants.py`): a `/stage/<Plant>` subnet with every
  variation as a prototype (`lod` parameter; the billboard LOD gets a material that specializes
  the atlas material and swaps only its textures (`billboard_<type>` parameters), so edits to the
  atlas network carry over — Redshift: a separate material), its
  materials, and a Point Instancer that picks prototypes by the point attribute `s@variant`
- **Hassan Scatter** SOP (`otls/hassan_scatter.hda`, built by
  `hython tools/build_hassan_scatter.py` in Houdini 20.5): a Scatter that writes `s@variant`,
  `s@variation`, `i@lod`, `p@orient`, `f@pscale` for a plant's instancer. Variations are picked
  at random, by noise, or by a painted 0..1 point attribute. Orientation: up = world Y,
  the object's normal or a set normal, random rotation with its own seed, and a wind lean
  (direction, angle, noise variation). pscale = Scale × fit(rand ^ Power, Min, Max).
  Optimize tab: **Occlusion LOD** raises the LOD of points hidden behind geometry (the surface or
  the optional second input) with their depth behind it; **Frustum** removes points outside the
  camera view (with padding) or gives them LOD Max. **Set LOD From Camera** (Solaris or
  object camera) gives LOD Min near the camera and LOD Max (the plant's last LOD) at Far; it turns
  on the plant's **Load Every LOD**, which makes one prototype per variation and LOD (`Var3_LOD2`)
- **Hassan Biome** SOP (`otls/hassan_biome.hda`, `hython tools/build_hassan_biome.py`): one 0..1 point
  mask per layer (`f@grass`, `f@rocks`, …) from slope, height, noise and a painted attribute, layers
  higher in the list first (Exclusive), the strongest in `s@biome`. **Connect Plants** feeds the
  surface to each layer's plant Point Instancer and makes its Hassan Scatter scatter by the layer
- **Hassan Biome Tool** SOP (`otls/hassan_biome_tool.hda`, `hython tools/build_hassan_biome_tool.py`):
  makes natural pieces on a surface — **Type** rock (boulder, pebble, slab, layered), coral
  (branching, brain, fan, tube), plant (grass, leafy, shrub, seaweed) or cover (moss, lichen, snow,
  sand: a shell grown over the surface); each **Style** loads a preset. Pieces come packed and tagged
  `s@biome_kind` / `s@biome_style` / `s@biome_tool`, so chained Biome Tools build a structure:
  **Grow On** (`ground`, `rock`, …) picks what the next one grows on and **Avoid** keeps it out of
  rocks and corals. The second input takes your own points (`N`, `orient`, `pscale`, `variant`);
  with nothing connected it shows every variation in a row
  - Rocks: a jointed block (fracture planes a little off square) weathered round from its corners,
    with sharp fresh breaks, cleavage steps, strata worn back unevenly (differential erosion) and
    honeycomb hollows (tafoni) in the soft layers
  - Corals: branching colonies and sea fans grow by space colonization toward the free room
    (fans thicken by the pipe model and fuse into a net), brain coral's valleys are a Turing
    pattern (activator-inhibitor) with septa across them, tube sponges bud hollow tubes
  - Plants: grass blades and leaves bend under their own weight (an elastica), leaves sit in a
    golden-angle spiral with teeth fed by pinnate veins, shrubs grow by space colonization and
    thicken by the pipe model, seaweed blades stream with the current from gas bladders
  - Covers follow the place (rays for open sky and shelter, neighbours for hollows): moss colonies
    keep to damp shade, lichen colonies spread over open rock and stop where they meet, snow
    falls from the open sky and drifts in the lee, sand pools in hollows with wind ripples
- **Hassan Tree SOPs** for SideFX Labs trees (`otls/hassan_tree_*.hda`, `hython tools/build_hassan_tree.py`):
  - **Tree Skeleton** turns a Labs tree's Curve Output into a KineFX skeleton: a chain of joints
    along each branch (**Joint Spacing**), each branch's first joint parented to the joint it grows
    from, `transform` carried down the branch without twist; **Limit Levels** gives only the
    thicker branches joints
  - **Tree Deform** moves the Labs mesh with that skeleton once its joints move (Rig Pose, a Rig
    Wrangle, Secondary Motion, Vellum): every point follows the joints of its own branch, leaves
    and packed pieces stay rigid, a branch follows the wood where it grows out (so joints never
    open), joints moved without their `transform` turn to aim down the branch again
  - **Tree Growth** grows the tree with **Growth** 0..1: shoots lengthen from pointed tips, a
    branch sprouts once its parent's tip has passed its bud (**Bud Delay**), thin shoots grow
    slower (**Apical Dominance**), wood thickens by the pipe model, leaves unfold last; its second
    output is the grown skeleton, for Tree Deform (wind on a growing tree)
  - **Tree Wind** blows wind through the tree by the beam and drag laws: the wind grows with
    height and carries gusts through the crown, wood and leaf cards feel drag (leaves streamline
    in strong wind), every joint bends by the load above it over the stiffness of its wood (r^4,
    at least as thick as the pipe model asks) and answers as a damped oscillator at its branch's
    own frequency, so the trunk sways slowly and twigs quiver; leaves flutter. Nothing is
    simulated (every frame stands on its own); its third input takes Tree Growth's skeleton for a
    tree growing in the wind, its second output is the skeleton in the wind
  - Leaves fused onto each other or onto their twigs stay whole: a leaf piece only turns and
    scales as one, and a point it shares with the wood stays with the wood
  - Where branches that do not grow from one another cross, the Labs mesh shares points between
    them; those points are split so each branch grows and moves on its own (no polygons stretched
    from one growing tip to another)
  - **Tree Weight** lets the tree hang under its own weight and snow by the beam law: every joint
    bends by the moment of the wood, leaves and snow above it over the stiffness of its wood,
    worked out again on the bent shape (large deflection); a `snow` point attribute marks where
    snow lies, for shading. Its second output goes into Tree Wind for wind on the loaded tree
  - **Tree Growth** now grows by light: the sky light through the crown is worked out on a grid
    (Beer-Lambert); shaded shoots grow slower (*Light*) and branches the closing crown shades too
    deeply die and stay bare (*Self Pruning*). The tree carries `birth`, `age`, `light` and `dead`
    point attributes for shading, handed on by Deform, Wind and Weight
  - **Tree Wind** takes animated Speed and Direction (gusts travel the way the air really went),
    gives the bending stress `stress` in MPa (added to Tree Weight's), and keeps branches out of
    colliders on a fourth input
  - **Tree Break** breaks branches where Tree Wind or Tree Weight bends them past the strength of
    their wood (weak spots and dead wood first) and lets them fall: downwind, tumbling, slowed by
    air, tipping over to lie on the ground. The stress of earlier frames is cooked once and kept
    in a cache; the mesh splits cleanly at each break
  - **Tree Season** turns the leaves in autumn, each in its own time (exposed leaves first):
    chlorophyll fades to the yellow carotenoids, sunlit leaves add red, then they brown and fall,
    swinging and rocking down with the wind to lie flat on the ground; animate *Autumn* 0 to 1
  - **Tree Prune** cuts branches away (by level, lifting the crown, thinning, dead or shaded
    wood, a cutter shape for topiary, or a joint group), leaving a short stub closed with a cap in
    the `wound` group; its outputs are the mesh and rest skeleton for the other Tree nodes
  - **Tree Roots** grows the tree's roots by space colonization through soil richest near the
    surface: main roots around the trunk's foot, an optional tap root, pipe-model thickness and
    the thick roots near the trunk heaving out of the ground
  - **Forest Wind** blows one wind through a tree copied onto points (turned by `orient`, sized by
    `pscale`, e.g. Hassan Scatter on a Hassan Biome layer): the gusts of one turbulent air swept
    over the ground, so neighbours sway together and a gust runs from tree to tree
  - **Tree Export** makes the tree a KineFX character (captured mesh, capture pose, animated pose,
    weights exactly Tree Deform's binding) and saves it as FBX, optionally into the Backpack library
    (`Models/Foliages/<name>/` with a preview); for USD, SOP Character Import
- **Pipeline HDAs** (`otls/hassan_*.hda`, built by `hython tools/build_hassan_pipeline.py` in
  Houdini 20.5). They read the scene's place in a Moseng's Backpack project — the nearest folder
  above the hip file with `cache/pipeline.json` (`hassan_hou/project.py`) — and write where the
  Project Browser lists things, versioned:
  - **Hassan Project** (OBJ; TD Globals' features for a Backpack project), three tabs:
    - **Project**: pick Projects Folder / Project / Shot or Asset / Work Version (`0001`) / Scene
      Version from what is on disk (Version Up for both); **Save File** saves the scene there (a new
      shot goes into `pipeline.json`, a plain folder becomes a project), **Load File** opens it;
      **Save Version** saves `_v003` → `_v004` with a note the Project Browser shows
      (`cache/versions/…`, `hassan_hou/versions.py`)
    - **Scene**: FPS, Start/End (applied as it changes), resolution with presets, renderer, shutter
      angle — Hassan Render / Flipbook / Camera and Scene Check take them from this node
    - **Storage**: asset / cache / render folders; **Set Variables** sets `$JOB`, `$PROJECT`,
      `$ENTITY`, `$SHOT` / `$ASSET`, `$ASSETS`, `$CACHE`, `$RENDER` (scene variables, saved with the hip)
  - **Hassan Cache** (SOP): File Cache → `$CACHE/<name>/v<N>/<name>_v<N>.$F4.bgeo.sc` (a product)
  - **Hassan Cache Load** (SOP): pick a product and a version (or Latest) of the cache folder
  - **Hassan Render** (LOP): USD Render ROP (Karma, Arnold, …) →
    `$RENDER/v###/<name>/<name>.$F4.exr` (media; each name is a layer), project resolution,
    Scene Check before rendering
  - **Hassan Publish** (LOP): the stage → `$CACHE/<name>/v###/<name>_v###.usd` (flattened) with a Karma
    `thumbnail.jpg`; optionally copied into the library as a 3D asset with `<name>_preview.jpg`
  - **Hassan Flipbook** (OBJ): OpenGL ROP → `$RENDER/<name>/v###/<name>.$F4.jpg` + MP4 (hffmpeg);
    works in batch too
  - **Hassan Scene Check** (OBJ, also a shelf tool; `hassan_hou/scene_check.py`): missing files,
    absolute paths inside the project / library (fixed to `$JOB/…` / `$BACKPACK/…`), frame range / FPS,
    variables, unversioned caches, renders about to overwrite a version, a Hassan Cache (TOPs) writing
    Frames in Parallel below a simulation (fixed to Simulation) or wedging with nothing changing, a Hassan
    Wedge Linker without a cache
  - **Hassan Camera** (OBJ): a camera rig at the project resolution (look through it; renderers use
    `<node>/camera`)
- **TOP HDAs** (`hython tools/build_hassan_tops.py`):
  - **Hassan Shots**: a work item per shot (or asset) — the latest version of each Houdini scene, with
    `@hip`, `@entity`, `@task`, `@label`, `@range`, `@cache`, `@render`
  - **Hassan Shot Task**: opens each `@hip` in its own hython (`hassan_hou/batch.py`) and saves its
    Hassan Caches / renders its Hassan Renders / Hassan Flipbooks (Version Up first, optionally saves).
    Caches are saved in dependency order, not scene order — a cache after the caches above it (through
    inputs, Object Merges and Hassan Cache Loads), sim → mesh → VDB — and each is read from disk by what
    comes after it once saved. A File Cache or ROP that fails to cook does not raise in hython, so the work
    item fails when a node did not write every file it should (missing, or still the old file), and
    Moseng's Backpack is told which node failed
  - **Hassan Library Thumbnails**: renders `<folder>/<folder>_preview.jpg` with Karma for every 3D asset
    folder of the Backpack library without a preview image (Moseng's Backpack shows it after Refresh)
- **Hassan Cache (TOPs)** SOP (`otls/hassan_cache_tops.hda`, `hython tools/build_hassan_tops.py cache_tops`;
  `hassan_hou/cache_tops.py`): a Hassan Cache that cooks through its own TOP network, each work item a
  hython that loads the saved scene — **Simulation** (a work item per wedge, frames in order),
  **Frames in Parallel** (a work item per N frames) or **Single Frame**; **Processes** sets the Local
  Scheduler's slots; **Skip Existing** leaves out frames already on disk (to finish a cache that
  stopped). With **Wedge**, each wedge is its own product `<name>_w00`, `<name>_w01`, … (each
  Wedge Parameter goes from Start to End); **Load Wedge** picks the one to read back. Each wedge's
  version folder gets a `wedge.json` (which wedge of how many, and the values it was cooked with), which
  Moseng's Backpack shows beside the version. When a cook ends, a running Moseng's Backpack shows a
  notice and reads the project again (`hassan_hou/backpack.py`; Hassan Shot Task does the same per
  scene). Hassan Shot Task (Save Caches) runs it too
- **Hassan Wedge Linker** SOP (`otls/hassan_wedge_linker.hda`, `hython tools/build_hassan_tops.py
  wedge_linker`): a value per wedge of a Hassan Cache (TOPs) — the wedge being written, else the cache's
  Load Wedge (so it previews too). Each channel — a float or a vector — goes Start → End, picks from a
  list (`5 7 11`) or is random (with a seed); **Link Parameters** channel-references the listed parameters
  or tuples to it (`ch("../wedge_linker1/value1")`), and the geometry gets the values as detail attributes
  plus `i@wedgeindex`
- **Hassan Wedge Compare** SOP (`otls/hassan_wedge_compare.hda`, `hython tools/build_hassan_tops.py
  wedge_compare`; `hassan_hou/wedge_compare.py`): every wedge of a Hassan Cache (TOPs) at the current frame,
  side by side on a grid (on the ground or facing the front; Packed Disk Primitives, so heavy caches stay
  light), labelled `w02` with what changes in that wedge. **Make Contact Sheet** draws it with an OpenGL
  ROP, framed automatically, into `$RENDER/<name>_wedges/v###/` (a frame, or the cache's range with an
  MP4) — media in Moseng's Backpack
- **Deadline** (`hassan_hou/deadline.py`), for any Houdini version (Deadline 10.4's own Houdini plugin and
  submitter stop at 20.5):
  - **Submit to Deadline** on Hassan Cache, Hassan Cache (TOPs) and Hassan Render, and the **Submit to
    Deadline** shelf tool for all of them in the scene: a job per node, which Deadline's CommandLine plugin
    runs with this Houdini's hython (`hython deadline.py --hip … --node …`; the Workers need this Houdini and
    Moseng's Hassan at the same paths). A Hassan Cache is one task for a Simulation, else Frames per Task
    frames a task; a Hassan Cache (TOPs) is a task per work item (wedges, Skip Existing); a Hassan Render
    Frames per Task frames a task. Caches wait for the caches above them (as in Hassan Shot Task) and read
    them from disk; renders wait for every cache submitted with them. Pool, Group, Priority and Frames per
    Task are asked at each submission and kept in the scene. The scene is saved first and the tasks load it
    from disk: save a new version before changing it while its jobs are queued. While Houdini is open the
    jobs are watched (every 30 s): a failed one opens an error dialog, a finished one tells Moseng's Backpack
  - **Scheduler** on Hassan Cache (TOPs): This Computer (TOP Local Scheduler) or Deadline (TOP Deadline
    Scheduler, with Pool / Group / Priority): Save to Disk with TOPs then cooks the work items as a Deadline
    job while Houdini stays open
- **Updates** (`hassan_hou/update.py`): once a Houdini session with a UI, Hassan asks GitHub (at most every six
  hours) for the latest release of this repo; when it is newer than `package.json`'s `version` a dialog says so,
  with the release notes under Details — *Update with Moseng's Backpack* opens Backpack's Updates dialog, which
  installs it into the Hassan folder set in its Settings (see [Updating](#updating)). When Backpack has updated
  Hassan, Houdini asks to be restarted
- Works with Moseng's Backpack's **Project Browser** (protocol 2): tells Backpack
  which scene is open, saves it as the next version, opens a version, and
  imports caches — into `/obj` (File / Alembic / USD Import SOP) or into
  Solaris `/stage` (Reference LOP for USD / Alembic / bgeo, Volume LOP for VDB,
  SOP Create LOP for anything else), appended after the display node

#### Network built automatically

```
rsTexture_Albedo ──┐
                   ├─ RSColorComposite (Multiply) ──→ OpenPBR.base_color
rsTexture_Ao ──────┘
rsTexture_Normal ──→ rsBumpMap (Tangent-Space) ────→ OpenPBR.geometry_normal
rsTexture_Roughness ───────────────────────────────→ OpenPBR.specular_roughness
rsTexture_Metallic  ───────────────────────────────→ OpenPBR.base_metalness
rsTexture_Specular  ───────────────────────────────→ OpenPBR.specular_color
rsTexture_Emissive  ───────────────────────────────→ OpenPBR.emission_color
rsTexture_Opacity   ───────────────────────────────→ OpenPBR.geometry_opacity
rsTexture_Displacement ──→ rsDisplacement ─────────→ redshift_material1.Displacement
OpenPBR.outColor ──────────────────────────────────→ redshift_material1.Surface
```

- If both Normal and Bump maps are present, **Normal takes priority** (Bump is skipped)
- AO is composited with Albedo using Multiply blend mode automatically

---

### Requirements

- Houdini 19.5+ (Python 3.10 or 3.11)
- Redshift for Houdini (3.6+ recommended for OpenPBR support)

---

### Installation

1. Clone this repository:
   ```bash
   git clone https://github.com/ansanclay/Backpack-for-Houdini.git Moseng_Hassan
   ```

2. Create a Houdini package file.  
   Path: `~/houdini{VERSION}/packages/MosengsHassan.json`

   ```json
   {
       "path": "C:/path/to/Moseng_Hassan"
   }
   ```
   Replace the path with where you cloned the repo.

3. Restart Houdini — the **Moseng's Hassan** shelf tab will appear automatically.

**From a release (no git):** unpack `MosengsHassan-<version>.zip` from the
[Releases](https://github.com/ansanclay/Backpack-for-Houdini/releases) page (it holds a `Moseng_Hassan/`
folder) somewhere of its own, e.g. `J:/HOU/Moseng_Hassan`, and point the package file there (Houdini 22 is
Python 3.13 and only adds `python3.13libs` by itself, hence the `PYTHONPATH` entry):

```json
{
    "path": "J:/HOU/Moseng_Hassan",
    "env": [
        { "PYTHONPATH": { "value": "J:/HOU/Moseng_Hassan/python3.11libs", "method": "prepend" } }
    ]
}
```

Then set the same folder in Moseng's Backpack (*Settings → Updates → Hassan folder*): it keeps it updated.
Backpack can also do the first install into an empty folder.

#### Deadline for Houdini 21 / 22

Hassan's own Submit to Deadline needs only the Deadline Client (`deadlinecommand`, `DEADLINE_PATH`). For
Deadline's own Houdini jobs (the Deadline ROP) and the TOP Deadline Scheduler with a Houdini newer than
20.5, on the Deadline repository and each artist's machine:

1. `<repository>/custom/plugins/Houdini/`: a copy of `<repository>/plugins/Houdini/` whose `Houdini.param`
   has `[Houdini21_0_Hython_Executable]` / `[Houdini22_0_Hython_Executable]` (and `…_SimTracker`, in
   `python3.11libs` / `python3.13libs`) beside `[Houdini20_5_…]`; a custom plugin replaces the stock one
2. `<repository>/custom/plugins/PDGDeadline/`: from `$HFS/houdini/pdg/plugins/PDGDeadline` of the newest
   Houdini — only for TOP Deadline Schedulers with Copy Plugin to Working Directory off (by default each
   cook sends its Houdini's own copy)
3. `~/houdini22.0/packages/Deadline.json` (as in `houdini20.5`) and
   `~/houdini22.0/python3.13libs/CallDeadlineCommand.py` (from `<repository>/submission/Houdini/Client/`;
   `python3.11libs` for 21.0). Name the package file `z_Deadline.json` when another package puts `&` in
   `HOUDINI_PATH` (Arnold's `htoa.json` does): packages apply in filename order, and one named before it ends
   up behind Houdini's own menus, so Deadline's Render menu item has no parent and Houdini crashes at startup

#### Deadline on Telegram

`tools/deadline_telegram.py` (Python 3, standard library only, on any machine with the Deadline Client) is a
Telegram bot for the Deadline jobs: frames left and the estimated time of each active job (by batch), a
message as soon as a job completes or fails, and a summary every 30 minutes while something renders.

1. Make a bot with @BotFather in Telegram and copy its token.
2. `python tools/deadline_telegram.py --setup` and paste the token (stored in
   `~/.moseng_hassan/telegram.json`, never in the repository; `HASSAN_TELEGRAM_TOKEN` overrides it).
3. `python tools/deadline_telegram.py` keeps the bot running; send it `/start` from your chat (the first
   chat that does gets the messages; add others to `chats` in the JSON).

Commands: `/status` (the summary now), `/every <minutes>` (the summary interval while rendering, 0: off).
`python tools/deadline_telegram.py --print` prints the summary without Telegram. The estimate is the average
time of the job's finished tasks (before the first one finishes, the rendering ones' progress) times the
tasks left, shared by the Workers rendering it now.

Moseng's Backpack can run the same bot in the background instead (Settings → Deadline: switch, token,
interval, status; it also sends a finished render's last frame as a picture). Both use the same
`telegram.json`; while Backpack runs it (`"backpack": true`), the script refuses to start, since Telegram
lets only one program read a bot's messages.

---

### Shelf Tools

| Tool | Description |
|------|-------------|
| **Start Hassan** | Start the TCP server (port 29700) |
| **Stop Hassan** | Stop the server |
| **Reload Hassan** | Reload all modules after `git pull` — no restart needed |
| **Hassan Status** | Show current server status |
| **Save Version** | Save the scene as its next version with a note (shown in the Project Browser) |
| **Scene Check** | Check the scene (missing files, absolute paths, frame range, …) and fix what can be fixed |
| **Submit to Deadline** | Every Hassan Cache / Cache (TOPs) / Render of the scene to Deadline, a job each, in dependency order |
| **Build from Clipboard** | Paste a JSON payload and build a material manually |
| **RS Node Diag** | List all available Redshift VOP node types — useful for debugging |

---

### Updating

**A release install** is updated by Moseng's Backpack. Set *Settings → Updates → Hassan folder* to the folder
the package file's `"path"` points to. When a newer release (`vMAJOR.MINOR.PATCH`) is out, Backpack's title bar
shows it (and so does Houdini, above); *Update Hassan* downloads `MosengsHassan-<version>.zip`, checks its
SHA-256 against the release's `SHA256SUMS.txt`, unpacks it beside the folder, checks it is that version of
Hassan and swaps the folders by renaming — the previous version stays as `.<folder>.old` (e.g.
`J:/HOU/.Moseng_Hassan.old`) until the next update. This works while Houdini runs: a running Houdini is told
and asks to be restarted (it still runs the Hassan it started with). Backpack never writes into a git
checkout or a folder that isn't Hassan.

**A git checkout** (a clone, as in Installation) is only told about releases:

```bash
cd /path/to/Moseng_Hassan
git pull
```

Then click **Reload Hassan** on the shelf. No Houdini restart required.

The check in Houdini keeps its last answer, the time and a skipped version in `~/.moseng_hassan/update.json`.
`HASSAN_NO_UPDATE_CHECK=1` turns it off; batch hythons (TOP work items, Deadline tasks) never check.
`HASSAN_UPDATE_API=http://127.0.0.1:8765` points it at a stand-in for GitHub (Moseng's Backpack's
`backpack-rs/tools/fake_github.py`).

#### Making a release

```bash
# bump "version" in package.json, commit
git tag -a v0.2.0 -m "Moseng's Hassan 0.2.0"
git push origin <branch> v0.2.0
python tools/release.py --publish    # dist/v0.2.0/{MosengsHassan-0.2.0.zip, SHA256SUMS.txt} + gh release create
```

Without `--publish` it only builds `dist/v<version>/` (the zip is `git archive` of the tag, or of HEAD before
tagging — uncommitted changes are not in it). The tool never pushes. Tests: `hython tests/test_update.py`
(with `HASSAN_NO_AUTOSTART=1`; fake GitHub and Backpack servers on loopback ports).

---

### Project Structure

```
Moseng_Hassan/
  package.json                        # Houdini package manifest
  scripts/
    456.py                            # Auto-start server on scene load
    pythonrc.py                       # Module path setup at Python init
  toolbar/
    Hassan.shelf                 # Shelf tool definitions
  python3.11libs/
    hassan_hou/
      __init__.py                     # start() / stop() / status()
      server.py                       # TCP server (daemon thread)
      material_builder.py             # Redshift network builder
      pipeline_ops.py                 # Scenes, cache imports, Solaris
      project.py                      # The scene's project / shot (pipeline HDAs)
      versions.py                     # Save as next version + note (Project Browser notes)
      scene_check.py                  # Scene Check
      thumbnail.py                    # Karma thumbnails (Publish, Library Thumbnails TOP)
      batch.py                        # Shot lists and batch tasks for the TOP HDAs
      backpack.py                     # Notices to a running Moseng's Backpack
      deadline.py                     # Deadline jobs (CommandLine plugin + hython), and a task's script
      messages.py                     # Errors / warnings as dialogs, the rest in the status bar
      cache_tops.py                   # Hassan Cache (TOPs): work items, wedges, the job
      wedge_compare.py                # Hassan Wedge Compare: grid, labels, contact sheet
      media.py                        # MP4s from frame sequences (hffmpeg)
      protocol.py                     # Wire protocol helpers
      update.py                       # New releases: the check in Houdini, Backpack's "updated"
  tests/
    test_update.py                    # hython tests of update.py
  tools/
    release.py                        # Build (and publish) a release zip + SHA256SUMS.txt
```

---

### Wire Protocol

Communication uses the same length-prefixed JSON protocol as Megascans Bridge:

```
[ 4 bytes big-endian length ][ UTF-8 JSON body ]
```

Port: `29700`  
The server ACKs immediately, then defers scene work to Houdini's main thread via `hdefereval`.
`ping` and `save_scene` wait for the main thread instead, because Moseng's Backpack needs their answer.

| Action | Payload | Answer |
|---|---|---|
| `ping` | — | `status: pong`, `protocol: 2`, `hip`, `name`, `houdini`, `unsaved` |
| `import_material` | `name`, `maps`, `context: obj \| stage`, `renderer: redshift \| karma \| mtlx \| arnold \| arnold_mtlx` (stage) | obj: `status: received`; stage: `status: built` + `node`, or `error` |
| `send_image` | `path`, `sub_type`, `name` | `status: received` |
| `save_scene` | `path` (must not exist) | `status: saved`, `path` — or `status: error` |
| `open_scene` | `path` | `status: received` |
| `import_cache` | `path` (`$F4` for sequences), `name`, `context: obj \| stage` | `status: received` |
| `import_plant` | `name`, `lod`, `max_lod`, `billboard_lod`, `variations` (`name`, `template` with `{lod}`, `lods`), `maps`, `billboard`, `renderer`, `library` | `status: built` + `node`, or `error` |
| `hassan_updated` | `hassan_version`, `path` (the folder Backpack updated) | `status: ok`, `ours` (this Houdini loads Hassan from `path`); a dialog asks to restart Houdini |

---

### License

MIT

---

---

## 한국어

**[Moseng's Backpack](https://github.com/ansanclay/Moseng-Backpack)**으로부터 PBR 머티리얼을 수신하여 Redshift 머티리얼 네트워크를 자동으로 빌드하는 Houdini Python 플러그인입니다. Megascans Bridge와 유사한 방식으로 동작합니다.

---

### 기능

- 오류·경고는 팝업으로 표시(트레이스백은 Details 안에) — HDA 버튼, Moseng's Backpack에서 온 요청, 실패한
  Hassan Cache (TOPs) 워크 아이템. 진행 메시지는 상태 표시줄로. UI가 있는 Houdini에서는 아무것도 print하지
  않습니다(Windows에서는 print가 콘솔 창을 띄움). UI 없는 hython·TOP 워크 아이템에서는 print
  (`hassan_hou/messages.py`)
- `localhost:29700`에서 머티리얼 페이로드 수신 대기
- `/mat` 안에 **RS OpenPBR Material** 네트워크 자동 빌드 — Solaris로 보내면 활성화된(네트워크
  에디터에서 들어가 있거나 선택한) **Material Library LOP** 안에 **Redshift·Karma·MaterialX·Arnold·Arnold MaterialX**
  머티리얼을 빌드(라이브러리는 새로 만들지 않음). Arnold MaterialX는 albedo × AO와 Base Color 사이에 Arnold
  **MtlX Color Correct**를 넣음(식물은 translucency 뒤에도 레퍼런스 복사본)
- 단일 이미지 전송 시 활성화된 Material Builder에 `rsTexture_<이름>` 노드 추가
- 라이브러리 파일을 **`$BACKPACK`**으로 연결: Backpack 라이브러리 안의 텍스처 경로는 `$BACKPACK/…`로 쓰고,
  `$BACKPACK`은 씬 변수로 설정(`$JOB`처럼 hip 파일에 저장; `houdini.env` 등에서 이미 같은 곳을 가리키면 그대로 사용)
- **Quixel 3D 식물**을 Solaris에 빌드(`plants.py`): 모든 Var를 프로토타입으로 담은 `/stage/<식물>` 서브넷(`lod`
  파라미터; 빌보드 LOD는 아틀라스 머티리얼을 상속(specialize)하고 텍스처만 바꾼 머티리얼(`billboard_<타입>`
  파라미터)이라 아틀라스 네트워크 수정이 그대로 반영됨 — Redshift는 별도 머티리얼), 머티리얼, 포인트 속성 `s@variant`로 고르는 Point Instancer
- **Hassan Scatter** SOP(`otls/hassan_scatter.hda`, Houdini 20.5에서
  `hython tools/build_hassan_scatter.py`로 빌드): 식물 인스턴서용 `s@variant`, `s@variation`, `i@lod`,
  `p@orient`, `f@pscale`을 쓰는 Scatter. 바리에이션은 랜덤·노이즈·페인트한 0..1 포인트 속성으로 지정.
  방향: 위쪽 축(월드 Y / 오브젝트 노멀 따라가기 / 노멀 지정), 회전 시드가 따로 있는 랜덤 회전, 바람 기울기
  (방향·각도·노이즈 변화). pscale = Scale × fit(rand ^ Power, Min, Max).
  Optimize 탭: **Occlusion LOD**는 지오메트리(표면 또는 선택적 두 번째 입력)에 가려진 포인트의 LOD를
  가려진 깊이에 따라 올리고, **Frustum**은 카메라 화면 밖(패딩 포함) 포인트를 지우거나 LOD Max로 둡니다.
  **Set LOD From Camera**(Solaris 또는 오브젝트 카메라)는 카메라 가까이 LOD Min, Far에서 LOD Max(식물의
  마지막 LOD)를 주고, 식물의 **Load Every LOD**(Var·LOD마다 프로토타입, `Var3_LOD2`)를 켭니다
- **Hassan Biome** SOP(`otls/hassan_biome.hda`, `hython tools/build_hassan_biome.py`): 경사·높이·노이즈·
  페인트한 속성으로 레이어마다 0..1 포인트 마스크(`f@grass`, `f@rocks` 등)를 만들고(목록 위 레이어가 먼저
  자리를 차지: Exclusive), 가장 강한 레이어를 `s@biome`에 씁니다. **Connect Plants**는 레이어마다 지정한 식물
  Point Instancer의 Hassan Scatter가 이 표면을 받아 그 레이어 마스크로 스캐터하게 연결합니다
- **Hassan Biome Tool** SOP(`otls/hassan_biome_tool.hda`, `hython tools/build_hassan_biome_tool.py`):
  표면 위에 자연물을 만듭니다 — **Type** 돌(boulder, pebble, slab, layered), 산호(branching, brain, fan,
  tube), 식물(grass, leafy, shrub, seaweed), 덮개(moss, lichen, snow, sand: 표면을 덮는 껍질). **Style**을
  고르면 프리셋이 들어갑니다. 결과는 패킹되어 `s@biome_kind` / `s@biome_style` / `s@biome_tool`이 붙으므로
  Biome Tool을 이어 붙여 구조를 만듭니다: **Grow On**(`ground`, `rock` 등)으로 다음 노드가 자랄 곳을 고르고
  **Avoid**로 돌·산호 안에는 생기지 않게 합니다. 두 번째 입력은 직접 준 포인트(`N`, `orient`, `pscale`,
  `variant`)이고, 아무것도 연결하지 않으면 모든 베리에이션을 한 줄로 보여 줍니다
  - 돌: 절리면(조금씩 비뚤어진 파쇄면)으로 갈라진 블록이 모서리부터 둥글게 풍화(구상 풍화)되고, 날카로운
    새 파단면, 벽개 계단, 고르지 않게 깎인 지층(차별 침식), 무른 층의 벌집 구멍(타포니)이 생깁니다
  - 산호: 가지형 군체와 부채산호는 빈 공간을 향해 자라는 공간 군집화(space colonization)로 만들고(부채는
    파이프 모델로 굵어지며 가지끼리 붙어 그물이 됨), 뇌산호의 골은 튜링 패턴(활성-억제)에 격벽이 가로지르며,
    튜브 해면은 속이 빈 관이 옆에서 싹터 나옵니다
  - 식물: 풀잎과 잎은 제 무게로 휘고(탄성곡선), 잎은 황금각 나선으로 달리며 깃꼴 잎맥이 닿는 톱니를 갖고,
    관목은 공간 군집화로 자라 파이프 모델로 굵어지며, 해조류 잎은 공기주머니에서 나와 물살을 따라 흐릅니다
  - 덮개는 장소를 따릅니다(광선으로 하늘이 트인 정도와 바람막이, 이웃으로 오목한 곳): 이끼 군락은 축축한
    그늘에, 지의류 군락은 트인 바위에 퍼지다 서로 만나면 멈추고, 눈은 트인 하늘에서 내려 바람그늘에 쌓이며,
    모래는 오목한 곳에 고이고 바람 물결을 만듭니다
- **Hassan Tree SOP**들: SideFX Labs 나무용(`otls/hassan_tree_*.hda`, `hython tools/build_hassan_tree.py`)
  - **Tree Skeleton**은 Labs 나무의 Curve Output을 KineFX 스켈레톤으로 만듭니다: 가지마다 관절 사슬
    (**Joint Spacing**), 각 가지의 첫 관절은 그 가지가 돋아난 관절의 자식, `transform`은 비틀림 없이
    가지를 따라 이어집니다. **Limit Levels**로 굵은 가지에만 관절을 둘 수 있습니다
  - **Tree Deform**은 관절이 움직인 스켈레톤(Rig Pose, Rig Wrangle, Secondary Motion, Vellum)으로 Labs
    메시를 움직입니다: 각 점은 자기 가지의 관절만 따르고, 잎과 패킹된 조각은 형태를 유지하며, 가지는
    돋아난 자리의 줄기를 따라가므로 접합부가 벌어지지 않습니다. `transform` 없이 옮겨진 관절은 가지
    방향으로 다시 맞춰집니다
  - **Tree Growth**는 **Growth** 0..1로 나무를 키웁니다: 새순은 뾰족한 끝에서 자라고, 가지는 부모의 끝이
    눈을 지나간 뒤 돋으며(**Bud Delay**), 가는 순은 더 느리게 자라고(**Apical Dominance**), 줄기는
    파이프 모델로 굵어지며, 잎은 마지막에 펴집니다. 두 번째 출력은 자란 스켈레톤으로, Tree Deform에
    넣어 자라는 나무에 바람을 줄 수 있습니다
  - **Tree Wind**는 보와 항력의 법칙으로 나무에 바람을 줍니다: 바람은 높이에 따라 세지고 돌풍을 실어
    나르며, 줄기와 잎 카드는 항력을 받고(센 바람에 잎은 접혀 유선형이 됨), 각 관절은 그 위의 하중을
    나무의 강성(r^4, 최소한 파이프 모델 굵기)으로 나눈 만큼 휘고, 가지마다 고유 진동수의 감쇠 진동으로
    반응해 줄기는 천천히 흔들리고 잔가지는 떨며, 잎은 팔랑입니다. 시뮬레이션이 아니라 프레임마다
    독립적으로 계산됩니다. 세 번째 입력에 Tree Growth의 스켈레톤을 넣으면 바람 속에서 자라는 나무가
    되고, 두 번째 출력은 바람에 움직인 스켈레톤입니다
  - 서로 또는 가지에 용접(fuse)된 잎도 형태를 유지합니다: 잎 조각은 하나로만 돌고 커지며, 줄기와 공유한
    점은 줄기를 따릅니다
  - 서로 부모·자식이 아닌 가지가 엇갈리는 곳에서 Labs 메시가 점을 공유하면, 그 점을 나눠 각 가지가 따로
    자라고 움직입니다(자라는 가지 끝끼리 폴리곤이 늘어나지 않음)
  - **Tree Weight**는 보의 법칙으로 나무가 자기 무게와 눈에 처지게 합니다: 각 관절은 그 위의 나무·잎·눈
    무게의 모멘트를 나무의 강성으로 나눈 만큼 휘고, 휜 모양에서 다시 계산합니다(큰 처짐). 눈이 쌓인
    곳은 `snow` 점 속성으로 셰이딩에 쓸 수 있고, 두 번째 출력을 Tree Wind에 넣으면 처진 나무에 바람을 줍니다
  - **Tree Growth**는 이제 빛을 따라 자랍니다: 수관을 통과하는 하늘빛을 격자로 계산하고(Beer-Lambert),
    그늘진 가지는 느리게 자라며(*Light*) 수관이 닫혀 너무 어두워진 가지는 죽어 맨가지로 남습니다(*Self Pruning*).
    셰이딩용 `birth`, `age`, `light`, `dead` 점 속성이 붙고 Deform·Wind·Weight가 그대로 넘깁니다
  - **Tree Wind**는 Speed·Direction 애니메이션을 받고(돌풍이 실제 공기 흐름을 따라 이동), 굽힘 응력 `stress`(MPa,
    Tree Weight의 응력에 더함)를 내보내며, 네 번째 입력의 컬라이더 안으로 가지가 들어가지 않게 합니다
  - **Tree Break**는 Tree Wind나 Tree Weight가 나무의 강도 이상으로 휘게 한 가지를 부러뜨리고(약한 곳과 죽은
    가지 먼저) 떨어뜨립니다: 바람 방향으로 회전하며 공기 저항을 받고 땅에 닿으면 넘어져 눕습니다.
    이전 프레임의 응력은 한 번만 계산해 캐시에 두고, 메쉬는 부러진 곳에서 깔끔하게 분리됩니다
  - **Tree Season**은 가을에 잎을 하나씩 제때 물들입니다(햇빛 받는 잎 먼저): 엽록소가 빠지며 노란 카로티노이드가
    드러나고, 햇빛 받은 잎은 붉어진 뒤 갈색이 되어 떨어집니다. 좌우로 흔들리며 바람에 실려 내려와 땅에
    눕습니다. *Autumn*을 0에서 1로 애니메이션하세요
  - **Tree Prune**은 가지를 잘라냅니다(레벨, 수관 올리기, 솎아내기, 죽은·그늘진 가지, 토피어리용 커터 형상,
    관절 그룹). 짧은 그루터기를 남기고 단면을 `wound` 그룹 캡으로 막으며, 두 출력은 다른 Tree 노드의
    메쉬와 기본 골격으로 그대로 쓸 수 있습니다
  - **Tree Roots**는 지표 가까이 양분이 많은 흙 속으로 space colonization으로 뿌리를 키웁니다. 줄기 밑동을
    둘러싼 주근, 선택적인 곧은뿌리, 파이프 모델 굵기, 줄기 근처 굵은 뿌리가 땅 위로 드러나는 모습까지
  - **Forest Wind**는 포인트에 복사한 나무들(`orient`로 회전, `pscale`로 크기. 예: Hassan Biome 레이어 위의 Hassan
    Scatter)에 하나의 바람을 붑니다. 지면 위를 흐르는 하나의 난류 돌풍이라
    이웃한 나무는 함께 흔들리고 돌풍이 나무에서 나무로 지나갑니다
  - **Tree Export**는 나무를 KineFX 캐릭터(캡처 메쉬, 캡처 포즈, 애니메이션 포즈, 가중치는 Tree Deform 바인딩과
    동일)로 만들고 FBX로 저장합니다. Backpack 라이브러리(`Models/Foliages/<이름>/`, 미리보기 포함)에 복사할 수도
    있습니다. USD는 SOP Character Import로 연결하세요
- **파이프라인 HDA**(`otls/hassan_*.hda`, Houdini 20.5에서 `hython tools/build_hassan_pipeline.py`로 빌드):
  씬이 Moseng's Backpack 프로젝트의 어디에 있는지 읽고(hip 위로 가장 가까운 `cache/pipeline.json`;
  `hassan_hou/project.py`), Project Browser가 버전별로 보여 주는 위치에 씁니다
  - **Hassan Project**(OBJ; TD Globals의 기능을 Backpack 프로젝트용으로), 탭 세 개:
    - **Project**: Projects Folder / Project / 샷·에셋 / Work Version(`0001`) / Scene Version을 디스크에 있는
      것에서 고르기(둘 다 Version Up). **Save File**은 그 위치에 저장(새 샷은 `pipeline.json`에 추가, 일반 폴더는
      프로젝트가 됨), **Load File**은 열기. **Save Version**은 `_v003` → `_v004`로 저장하고 메모를 Project
      Browser에 남김(`cache/versions/…`, `hassan_hou/versions.py`)
    - **Scene**: FPS, Start/End(바꾸면 바로 적용), 해상도와 프리셋, 렌더러, 셔터 각도 — Hassan Render / Flipbook
      / Camera와 Scene Check가 이 노드의 값을 씀
    - **Storage**: 에셋 / 캐시 / 렌더 폴더. **Set Variables**는 `$JOB`, `$PROJECT`, `$ENTITY`, `$SHOT` / `$ASSET`,
      `$ASSETS`, `$CACHE`, `$RENDER`(씬 변수, hip에 저장) 설정
  - **Hassan Cache**(SOP): File Cache → `$CACHE/<이름>/v<N>/<이름>_v<N>.$F4.bgeo.sc`(프로덕트)
  - **Hassan Cache Load**(SOP): 캐시 폴더의 프로덕트와 버전(또는 Latest)을 골라 불러오기
  - **Hassan Render**(LOP): USD Render ROP(Karma, Arnold 등) → `$RENDER/v###/<이름>/<이름>.$F4.exr`
    (미디어; 이름마다 레이어), 프로젝트 해상도, 렌더 전 Scene Check
  - **Hassan Publish**(LOP): 스테이지 → `$CACHE/<이름>/v###/<이름>_v###.usd`(flatten) + Karma `thumbnail.jpg`;
    선택하면 라이브러리에 3D 에셋으로 복사(`<이름>_preview.jpg` 포함)
  - **Hassan Flipbook**(OBJ): OpenGL ROP → `$RENDER/<이름>/v###/<이름>.$F4.jpg` + MP4(hffmpeg), 배치에서도 동작
  - **Hassan Scene Check**(OBJ, 셸프 도구도 있음; `hassan_hou/scene_check.py`): 없는 파일, 프로젝트/라이브러리
    안의 절대 경로(`$JOB/…` / `$BACKPACK/…`로 수정), 프레임 범위·FPS, 변수, 버전 없는 캐시, 덮어쓸 렌더 버전,
    시뮬레이션 아래에서 Frames in Parallel로 쓰는 Hassan Cache (TOPs)(Simulation으로 수정)나 웨지마다 바뀌는 것이
    없는 웨지, 캐시가 없는 Hassan Wedge Linker
  - **Hassan Camera**(OBJ): 프로젝트 해상도의 카메라 리그(Look Through 가능; 렌더러는 `<노드>/camera` 사용)
- **TOP HDA**(`hython tools/build_hassan_tops.py`):
  - **Hassan Shots**: 샷(또는 에셋)마다 각 Houdini 씬의 최신 버전으로 워크 아이템 생성(`@hip`, `@entity`,
    `@task`, `@label`, `@range`, `@cache`, `@render`)
  - **Hassan Shot Task**: `@hip`마다 별도 hython으로 열어(`hassan_hou/batch.py`) Hassan Cache 저장 / Hassan
    Render 렌더 / Hassan Flipbook 실행(먼저 Version Up, 선택하면 씬 저장). 캐시는 씬에 놓인 순서가 아니라
    의존 순서로 저장(입력·Object Merge·Hassan Cache Load로 이어진 위쪽 캐시가 먼저, sim → mesh → VDB)하고,
    저장된 캐시는 뒤 단계가 디스크에서 읽음. File Cache나 ROP는 hython에서 쿡에 실패해도 오류를 내지 않으므로,
    노드가 써야 할 파일을 다 쓰지 못하면(없거나 예전 파일 그대로) 워크 아이템을 실패 처리하고 어느 노드가
    실패했는지 Moseng's Backpack에 알림
  - **Hassan Library Thumbnails**: Backpack 라이브러리에서 미리보기 이미지가 없는 3D 에셋 폴더마다 Karma로
    `<폴더>/<폴더>_preview.jpg` 렌더(앱에서 Refresh하면 썸네일로 표시)
- **Hassan Cache (TOPs)** SOP(`otls/hassan_cache_tops.hda`, `hython tools/build_hassan_tops.py cache_tops`;
  `hassan_hou/cache_tops.py`): 노드 안의 TOP 네트워크로 쿡하는 Hassan Cache. 워크 아이템마다 저장된 씬을 여는
  hython 하나 — **Simulation**(웨지마다 워크 아이템 하나, 프레임 순서대로), **Frames in Parallel**(N프레임마다
  워크 아이템), **Single Frame**. **Processes**로 Local Scheduler 슬롯 수 지정, **Skip Existing**은 이미 디스크에
  있는 프레임을 빼고 구움(멈춘 캐시 마저 굽기). **Wedge**를 켜면 웨지마다 따로
  프로덕트 `<이름>_w00`, `<이름>_w01`, …(각 Wedge Parameter가 Start→End로 변함), **Load Wedge**로 읽어 올 웨지
  선택. 웨지마다 버전 폴더에 `wedge.json`(몇 개 중 몇 번째 웨지인지, 구운 값)을 쓰고 Moseng's Backpack이 버전 옆에
  보여 줍니다. 쿡이 끝나면 실행 중인 Moseng's Backpack에 알림이 뜨고 프로젝트를 다시 읽습니다
  (`hassan_hou/backpack.py`; Hassan Shot Task도 씬마다 알림). Hassan Shot Task(Save Caches)도 이 노드를 실행
- **Hassan Wedge Linker** SOP(`otls/hassan_wedge_linker.hda`, `hython tools/build_hassan_tops.py wedge_linker`):
  Hassan Cache (TOPs)의 웨지마다 값을 줍니다 — 쓰고 있는 웨지, 아니면 캐시의 Load Wedge(그래서 미리보기도 됨).
  채널(Float 또는 Vector)마다 Start → End, 목록(`5 7 11`), 랜덤(시드) 중에서 고르고, **Link Parameters**로 적어
  둔 파라미터·튜플을 채널 참조로 연결(`ch("../wedge_linker1/value1")`). 지오메트리에는 값이 디테일 속성으로, `i@wedgeindex`와 함께 붙습니다
- **Hassan Wedge Compare** SOP(`otls/hassan_wedge_compare.hda`, `hython tools/build_hassan_tops.py wedge_compare`;
  `hassan_hou/wedge_compare.py`): Hassan Cache (TOPs)의 모든 웨지를 현재 프레임에서 격자로 나란히 놓고(바닥 또는
  정면; Packed Disk Primitive라 무거운 캐시도 가벼움) `w02`와 그 웨지에서 바뀌는 값으로 라벨을 붙입니다.
  **Make Contact Sheet**는 자동으로 잡은 카메라로 OpenGL ROP를 돌려 `$RENDER/<이름>_wedges/v###/`에 씁니다(한 프레임,
  또는 캐시의 프레임 범위 + MP4) — Moseng's Backpack에 미디어로 표시
- **Deadline**(`hassan_hou/deadline.py`), Houdini 버전에 상관없이(Deadline 10.4의 Houdini 플러그인·서브미터는
  20.5까지만 지원):
  - Hassan Cache, Hassan Cache (TOPs), Hassan Render의 **Submit to Deadline** 버튼과 씬의 모든 노드를 보내는
    **Submit to Deadline** 셸프 도구: 노드마다 잡 하나. Deadline의 CommandLine 플러그인이 지금 Houdini의 hython으로
    실행(`hython deadline.py --hip … --node …`; 워커에도 같은 경로에 같은 Houdini와 Moseng's Hassan 필요).
    Hassan Cache는 Simulation이면 태스크 하나, 아니면 Frames per Task 프레임씩; Hassan Cache (TOPs)는 워크
    아이템마다 태스크(웨지, Skip Existing 반영); Hassan Render는 Frames per Task 프레임씩. 캐시는 위쪽 캐시를
    기다렸다가(Hassan Shot Task와 같은 의존 순서) 디스크에서 읽고, 렌더는 함께 보낸 모든 캐시를 기다립니다.
    Pool, Group, Priority, Frames per Task는 보낼 때마다 묻고 씬에 기억. 씬을 먼저 저장하고 태스크는 디스크의
    씬을 열므로, 잡이 대기 중일 때 씬을 고치려면 새 버전으로 저장하세요. Houdini가 열려 있는 동안 잡을 30초마다
    확인해 실패하면 오류 팝업, 끝나면 Moseng's Backpack에 알림
  - Hassan Cache (TOPs)의 **Scheduler**: This Computer(TOP Local Scheduler) 또는 Deadline(TOP Deadline Scheduler,
    Pool / Group / Priority): Save to Disk with TOPs가 워크 아이템을 Deadline 잡으로 쿡(Houdini는 열어 둔 채)
- Moseng's Backpack의 **Project Browser**와 연동(프로토콜 2): 열려 있는 씬을 알려 주고, 다음 버전으로
  저장하고, 버전을 열고, 캐시를 `/obj`(File / Alembic / USD Import SOP) 또는 Solaris `/stage`
  (USD·Alembic·bgeo는 Reference LOP, VDB는 Volume LOP, 그 외는 SOP Create LOP)로 가져옵니다

#### 자동으로 생성되는 네트워크

```
rsTexture_Albedo ──┐
                   ├─ RSColorComposite (Multiply) ──→ OpenPBR.base_color
rsTexture_Ao ──────┘
rsTexture_Normal ──→ rsBumpMap (탄젠트 스페이스) ──→ OpenPBR.geometry_normal
rsTexture_Roughness ───────────────────────────────→ OpenPBR.specular_roughness
rsTexture_Metallic  ───────────────────────────────→ OpenPBR.base_metalness
rsTexture_Specular  ───────────────────────────────→ OpenPBR.specular_color
rsTexture_Emissive  ───────────────────────────────→ OpenPBR.emission_color
rsTexture_Opacity   ───────────────────────────────→ OpenPBR.geometry_opacity
rsTexture_Displacement ──→ rsDisplacement ─────────→ redshift_material1.Displacement
OpenPBR.outColor ──────────────────────────────────→ redshift_material1.Surface
```

- Normal과 Bump 맵이 모두 있는 경우 **Normal 맵이 우선** 적용됩니다 (Bump는 무시)
- AO 맵은 Albedo와 Multiply 블렌드로 자동 합성됩니다

---

### 요구 사항

- Houdini 19.5 이상 (Python 3.10 또는 3.11)
- Redshift for Houdini (OpenPBR 지원을 위해 3.6 이상 권장)

---

### 설치

1. 저장소 클론:
   ```bash
   git clone https://github.com/ansanclay/Backpack-for-Houdini.git Moseng_Hassan
   ```

2. Houdini 패키지 파일 생성.  
   경로: `~/houdini{버전}/packages/MosengsHassan.json`

   ```json
   {
       "path": "C:/클론한/경로/Moseng_Hassan"
   }
   ```

3. Houdini 재시작 — **Moseng's Hassan** 셸프 탭이 자동으로 나타납니다.

**릴리스로 설치(git 없이):** [Releases](https://github.com/ansanclay/Backpack-for-Houdini/releases)의
`MosengsHassan-<버전>.zip`(안에 `Moseng_Hassan/` 폴더가 있음)을 전용 폴더(예: `J:/HOU/Moseng_Hassan`)에 풀고
패키지 파일이 그 폴더를 가리키게 합니다(Houdini 22는 Python 3.13이라 `python3.13libs`만 자동으로 추가하므로
`PYTHONPATH` 항목이 필요합니다):

```json
{
    "path": "J:/HOU/Moseng_Hassan",
    "env": [
        { "PYTHONPATH": { "value": "J:/HOU/Moseng_Hassan/python3.11libs", "method": "prepend" } }
    ]
}
```

그리고 Moseng's Backpack의 *Settings → Updates → Hassan folder*에 같은 폴더를 지정하면 Backpack이 업데이트를
관리합니다. 빈 폴더를 지정하면 첫 설치도 Backpack이 할 수 있습니다.

#### Houdini 21 / 22용 Deadline

Hassan의 Submit to Deadline은 Deadline Client(`deadlinecommand`, `DEADLINE_PATH`)만 있으면 됩니다. 20.5보다 새
Houdini에서 Deadline 자체 Houdini 잡(Deadline ROP)과 TOP Deadline Scheduler를 쓰려면 Deadline 저장소와 각 작업자
PC에:

1. `<저장소>/custom/plugins/Houdini/`: `<저장소>/plugins/Houdini/` 복사본, `Houdini.param`에 `[Houdini20_5_…]` 옆으로
   `[Houdini21_0_Hython_Executable]` / `[Houdini22_0_Hython_Executable]`(그리고 `python3.11libs` / `python3.13libs`의
   `…_SimTracker`) 추가. custom 플러그인이 기본 플러그인을 대신합니다
2. `<저장소>/custom/plugins/PDGDeadline/`: 가장 새 Houdini의 `$HFS/houdini/pdg/plugins/PDGDeadline` — TOP Deadline
   Scheduler의 Copy Plugin to Working Directory를 끈 경우에만 필요(기본값은 쿡마다 그 Houdini의 플러그인을 함께 보냄)
3. `~/houdini22.0/packages/Deadline.json`(`houdini20.5`의 것과 같게)과
   `~/houdini22.0/python3.13libs/CallDeadlineCommand.py`(`<저장소>/submission/Houdini/Client/`에서; 21.0은
   `python3.11libs`). 다른 패키지가 `HOUDINI_PATH`에 `&`를 넣으면(Arnold의 `htoa.json`) 패키지 파일 이름을
   `z_Deadline.json`으로: 패키지는 파일 이름 순으로 적용되어 그보다 앞 이름은 Houdini 기본 메뉴 뒤로 밀리고, Deadline의
   Render 메뉴 항목이 부모를 못 찾아 Houdini가 시작하다 죽습니다

#### Deadline 텔레그램 알림

`tools/deadline_telegram.py`(Python 3 표준 라이브러리만, Deadline Client가 있는 아무 컴퓨터)는 Deadline 잡을 알려 주는
텔레그램 봇입니다: 진행 중인 잡마다(배치별로) 남은 프레임과 예상 시간, 잡이 끝나거나 실패하면 바로 메시지, 렌더 중에는
30분마다 요약.

1. 텔레그램에서 @BotFather로 봇을 만들고 토큰을 복사합니다.
2. `python tools/deadline_telegram.py --setup`에 토큰을 붙여 넣습니다(`~/.moseng_hassan/telegram.json`에 저장, 저장소에는
   들어가지 않음; `HASSAN_TELEGRAM_TOKEN`이 있으면 그것을 씀).
3. `python tools/deadline_telegram.py`로 봇을 켜 두고, 내 채팅에서 봇에게 `/start`를 보냅니다(처음 보낸 채팅이 메시지를
   받음; 다른 채팅은 JSON의 `chats`에 추가).

명령: `/status`(지금 요약), `/every <분>`(렌더 중 요약 간격, 0이면 끔). `python tools/deadline_telegram.py --print`는
텔레그램 없이 요약만 출력합니다. 예상 시간 = 잡의 끝난 태스크 평균 시간(첫 태스크가 끝나기 전에는 렌더 중인 태스크의
진행률로 추정) × 남은 태스크 ÷ 지금 렌더 중인 Worker 수.

같은 봇을 Moseng's Backpack이 백그라운드에서 대신 돌릴 수도 있습니다(설정 → Deadline: 켜기, 토큰, 간격, 상태; 끝난 렌더의
마지막 프레임을 사진으로도 보냄). 둘 다 같은 `telegram.json`을 쓰며, Backpack이 돌리는 동안(`"backpack": true`)에는
스크립트가 시작을 거부합니다(텔레그램은 한 봇의 메시지를 한 프로그램만 읽을 수 있음).

---

### 셸프 도구

| 도구 | 설명 |
|------|------|
| **Start Hassan** | TCP 서버 시작 (포트 29700) |
| **Stop Hassan** | 서버 중지 |
| **Reload Hassan** | `git pull` 후 모듈 리로드 — Houdini 재시작 불필요 |
| **Hassan Status** | 현재 서버 상태 표시 |
| **Save Version** | 메모와 함께 다음 버전으로 저장 (Project Browser에 표시) |
| **Scene Check** | 씬 점검(없는 파일, 절대 경로, 프레임 범위 등)과 자동 수정 |
| **Submit to Deadline** | 씬의 모든 Hassan Cache / Cache (TOPs) / Render를 노드마다 Deadline 잡으로, 의존 순서대로 |
| **Build from Clipboard** | JSON 페이로드를 붙여넣어 수동으로 머티리얼 빌드 |
| **RS Node Diag** | 사용 가능한 Redshift VOP 노드 타입 목록 표시 — 디버깅에 유용 |

---

### 업데이트

**새 버전 알림**(`hassan_hou/update.py`): UI가 있는 Houdini 세션마다 한 번(GitHub에는 최대 6시간에 한 번)
이 저장소의 최신 릴리스를 확인하고, `package.json`의 `version`보다 새로우면 대화상자로 알려 줍니다(Details에
릴리스 노트). *Update with Moseng's Backpack*을 누르면 Backpack의 Updates 대화상자가 열립니다.
*Skip This Version*은 그 버전을 다시 알리지 않습니다. 마지막 확인 결과·시각·건너뛴 버전은
`~/.moseng_hassan/update.json`에 저장되고, `HASSAN_NO_UPDATE_CHECK=1`이면 확인하지 않습니다. 배치
hython(TOP 워크 아이템, Deadline 작업)은 확인하지 않습니다.

**릴리스로 설치한 Hassan**은 Moseng's Backpack이 업데이트합니다. *Settings → Updates → Hassan folder*에
패키지 파일의 `"path"`가 가리키는 폴더를 지정하면, 새 릴리스(`vMAJOR.MINOR.PATCH`)가 나왔을 때 Backpack
타이틀 바에 표시되고, *Update Hassan*을 누르면 `MosengsHassan-<버전>.zip`을 받아 릴리스의
`SHA256SUMS.txt`로 SHA-256을 검증한 뒤 폴더 옆에 풀고, 그 버전의 Hassan인지 확인하고 이름 바꾸기로 폴더를
교체합니다. 이전 버전은 다음 업데이트 전까지 `.<폴더>.old`(예: `J:/HOU/.Moseng_Hassan.old`)로 남습니다.
Houdini가 실행 중이어도 되며, 실행 중인 Houdini에는 알림이 가서 재시작을 요청합니다(실행 중인 세션은 시작할
때의 Hassan을 계속 씁니다). git 체크아웃이나 Hassan이 아닌 폴더에는 아무것도 쓰지 않습니다.

**git 체크아웃**(설치의 클론 방식)은 알림만 받습니다:

```bash
cd /path/to/Moseng_Hassan
git pull
```

이후 셸프에서 **Reload Hassan**을 클릭하세요. Houdini 재시작이 필요 없습니다.

**릴리스 만들기:** `package.json`의 `version`을 올려 커밋 → `git tag -a v0.2.0 -m "…"` →
`git push origin <브랜치> v0.2.0` → `python tools/release.py --publish`(`dist/v0.2.0/`에 zip과
`SHA256SUMS.txt`를 만들고 `gh release create`). `--publish` 없이 실행하면 `dist/`만 만듭니다. 도구는 push하지
않습니다. 테스트: `hython tests/test_update.py`(`HASSAN_NO_AUTOSTART=1`).

---

### 라이선스

MIT
