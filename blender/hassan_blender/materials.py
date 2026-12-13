"""Principled BSDF materials from Backpack's PBR maps (main thread).

import_material(name, maps)  a new material, assigned to the selected objects
add_texture(path, sub_type)  one Image Texture in the active object's material,
                             wired when its input is still free
build(name, maps)            the material alone (plants)

Wiring (one shared Texture Coordinate → Mapping drives every image):
  albedo (× ao)  → Base Color          roughness (or 1 − gloss) → Roughness
  metallic       → Metallic            specular  → Specular IOR Level
  normal         → Normal Map ┐        bump      → Bump (height) → Normal
  emissive       → Emission Color      opacity   → Alpha
  translucency   → Subsurface Weight   displacement → Displacement → Output
"""

import os

import bpy

COLOR_MAPS = {"albedo", "specular", "emissive"}
ORDER = ["albedo", "ao", "roughness", "gloss", "metallic", "specular", "normal", "bump",
         "emissive", "opacity", "translucency", "displacement"]
_DIRECT = {
    "metallic": "Metallic",
    "specular": "Specular IOR Level",
    "emissive": "Emission Color",
    "opacity": "Alpha",
    "translucency": "Subsurface Weight",
}

_X_TEX, _X_MID, _ROW = -700.0, -300.0, -280.0


def _image(path: str, sub_type: str):
    if not os.path.isfile(path):
        raise FileNotFoundError("%s does not exist" % path)
    img = bpy.data.images.load(path, check_existing=True)
    if sub_type not in COLOR_MAPS:
        try:
            img.colorspace_settings.name = "Non-Color"
        except TypeError:
            pass
    return img


def _texture(nt, path: str, sub_type: str, vector=None):
    node = nt.nodes.new("ShaderNodeTexImage")
    node.image = _image(path, sub_type)
    node.label = sub_type.capitalize() if sub_type else os.path.basename(path)
    node.name = "%s_%s" % (sub_type or "texture", os.path.splitext(os.path.basename(path))[0])
    if vector is not None:
        nt.links.new(vector, node.inputs["Vector"])
    return node


def _surface(nt):
    out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None)
    out = out or next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    return bsdf, out


def _free(socket) -> bool:
    return socket is not None and not socket.is_linked


def _mix_multiply(nt, a, b, at):
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs[0].default_value = 1.0
    nt.links.new(a, mix.inputs[6])
    nt.links.new(b, mix.inputs[7])
    mix.location = at
    mix.label = "Albedo × AO"
    return mix.outputs[2]


def wire(nt, sub_type: str, tex, bsdf, out, only_free: bool = False) -> bool:
    """Connect `tex` for `sub_type`; False when there is nowhere to (or,
    with `only_free`, the input is taken)."""
    links = nt.links
    loc = tex.location
    color = tex.outputs["Color"]
    if sub_type == "albedo" or not sub_type:
        target = bsdf.inputs["Base Color"]
    elif sub_type == "roughness":
        target = bsdf.inputs["Roughness"]
    elif sub_type == "gloss":
        target = bsdf.inputs["Roughness"]
        if only_free and not _free(target):
            return False
        inv = nt.nodes.new("ShaderNodeInvert")
        inv.location = (_X_MID, loc.y)
        links.new(color, inv.inputs["Color"])
        color = inv.outputs["Color"]
    elif sub_type in _DIRECT:
        target = bsdf.inputs.get(_DIRECT[sub_type])
        if sub_type == "emissive" and target is not None and (not only_free or _free(target)):
            bsdf.inputs["Emission Strength"].default_value = 1.0
    elif sub_type == "normal":
        target = bsdf.inputs["Normal"]
        if only_free and not _free(target):
            return False
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.location = (_X_MID, loc.y)
        links.new(color, nm.inputs["Color"])
        color = nm.outputs["Normal"]
    elif sub_type == "bump":
        target = bsdf.inputs["Normal"]
        bump = nt.nodes.new("ShaderNodeBump")
        bump.location = (_X_MID + 120, loc.y)
        bump.inputs["Strength"].default_value = 0.5
        links.new(color, bump.inputs["Height"])
        if target.is_linked:  # chain a normal map through the bump
            links.new(target.links[0].from_socket, bump.inputs["Normal"])
        color = bump.outputs["Normal"]
        only_free = False
    elif sub_type == "displacement":
        if out is None:
            return False
        target = out.inputs["Displacement"]
        if only_free and not _free(target):
            return False
        disp = nt.nodes.new("ShaderNodeDisplacement")
        disp.location = (_X_MID + 120, loc.y)
        disp.inputs["Scale"].default_value = 0.1
        links.new(color, disp.inputs["Height"])
        color = disp.outputs["Displacement"]
    else:
        return False
    if target is None or (only_free and not _free(target)):
        return False
    links.new(color, target)
    return True


def build(name: str, maps: dict):
    """A new material from `maps` ({sub_type: path})."""
    maps = {k: v for k, v in maps.items() if v}
    if not maps:
        raise ValueError("No texture maps for %s" % name)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf, out = _surface(nt)
    bsdf.location, out.location = (0, 0), (350, 0)
    coords = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    coords.location, mapping.location = (-1250, 0), (-1050, 0)
    nt.links.new(coords.outputs["UV"], mapping.inputs["Vector"])
    vector = mapping.outputs["Vector"]

    order = sorted(maps, key=lambda k: ORDER.index(k) if k in ORDER else len(ORDER))
    nodes = {}
    for row, sub in enumerate(order):
        tex = _texture(nt, maps[sub], sub, vector)
        tex.location = (_X_TEX, row * _ROW)
        nodes[sub] = tex
    for sub in order:
        tex = nodes[sub]
        if sub == "ao":
            continue
        if sub == "albedo" and "ao" in nodes:
            mixed = _mix_multiply(nt, tex.outputs["Color"], nodes["ao"].outputs["Color"],
                                  (_X_MID, tex.location.y))
            nt.links.new(mixed, bsdf.inputs["Base Color"])
            continue
        if sub == "gloss" and "roughness" in nodes:
            continue
        wire(nt, sub, tex, bsdf, out)
    if "opacity" in nodes and hasattr(mat, "blend_method"):
        try:
            mat.blend_method = "HASHED"
        except TypeError:
            pass
    if "displacement" in nodes:
        for owner in (mat, getattr(mat, "cycles", None)):
            if owner is not None and hasattr(owner, "displacement_method"):
                owner.displacement_method = "BOTH"
                break
    return mat


def _selected_objects():
    return [ob for ob in bpy.context.view_layer.objects
            if ob.select_get() and ob.type in {"MESH", "CURVE", "SURFACE", "META", "FONT"}]


def import_material(name: str, maps: dict) -> str:
    mat = build(name, maps)
    targets = _selected_objects()
    for ob in targets:
        if ob.data.materials:
            ob.data.materials[ob.active_material_index] = mat
        else:
            ob.data.materials.append(mat)
    if targets:
        return "%s (on %d objects)" % (mat.name, len(targets))
    return mat.name


def add_texture(path: str, sub_type: str = "") -> str:
    """An Image Texture in the active object's active material."""
    ob = bpy.context.view_layer.objects.active
    mat = ob.active_material if ob is not None else None
    if mat is None:
        raise RuntimeError("Select an object with a material to add the texture to")
    mat.use_nodes = True
    nt = mat.node_tree
    xs = [n.location.x for n in nt.nodes] or [0.0]
    ys = [n.location.y for n in nt.nodes] or [0.0]
    mapping = next((n for n in nt.nodes if n.type == "MAPPING"), None)
    tex = _texture(nt, path, sub_type, mapping.outputs["Vector"] if mapping else None)
    tex.location = (min(xs) - 400, min(ys) - 300)
    for n in nt.nodes:
        n.select = False
    tex.select = True
    nt.nodes.active = tex
    bsdf, out = _surface(nt)
    wired = bsdf is not None and wire(nt, sub_type or "albedo", tex, bsdf, out, only_free=True)
    return "%s/%s%s" % (mat.name, tex.name, " (wired)" if wired else "")
