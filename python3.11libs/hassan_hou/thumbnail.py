"""Thumbnails of assets rendered with Karma (or any Hydra renderer): the
asset framed from a 3/4 view, under a grey dome and a key light.

Used by Hassan Publish and the Hassan Library Thumbnails TOP; on its own:

    hython thumbnail.py <asset file> <out.jpg> [size]

Moseng's Backpack shows a 3D asset folder's image named like the folder
or containing "preview" as its thumbnail: library_preview_path() is
<folder>/<folder name>_preview.jpg.
"""

import os
import sys

import hou

USD_EXTS = (".usd", ".usda", ".usdc", ".usdz")

_FRAMING = '''
from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux
import math
stage = hou.pwd().editableStage()
cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), ["default", "render"], useExtentsHint=True)
box = cache.ComputeWorldBound(stage.GetPseudoRoot()).ComputeAlignedRange()
if box.IsEmpty():
    box = Gf.Range3d(Gf.Vec3d(-1, -1, -1), Gf.Vec3d(1, 1, 1))
center = box.GetMidpoint()
radius = max(box.GetSize().GetLength() * 0.5, 1e-3)
az, el = math.radians(%(azimuth)f), math.radians(%(elevation)f)
direction = Gf.Vec3d(math.sin(az) * math.cos(el), math.sin(el), math.cos(az) * math.cos(el))
focal, aperture = 50.0, 36.0
fov = 2.0 * math.atan(aperture * 0.5 / focal)
distance = radius / math.sin(fov * 0.5) * %(padding)f
eye = center + direction * distance
cam = UsdGeom.Camera.Define(stage, "/hassan_thumbnail/camera")
cam.CreateFocalLengthAttr(focal)
cam.CreateHorizontalApertureAttr(aperture)
cam.CreateVerticalApertureAttr(aperture)
cam.CreateClippingRangeAttr(Gf.Vec2f(max(distance - radius * 2.0, distance * 0.01), distance + radius * 4.0))
# Rows: the camera's x, y, z (it looks down -z) and its position.
z = (eye - center).GetNormalized()
x = Gf.Cross(Gf.Vec3d(0, 1, 0), z).GetNormalized()
y = Gf.Cross(z, x)
UsdGeom.Xformable(cam).AddTransformOp().Set(Gf.Matrix4d(
    x[0], x[1], x[2], 0, y[0], y[1], y[2], 0, z[0], z[1], z[2], 0, eye[0], eye[1], eye[2], 1))
dome = UsdLux.DomeLight.Define(stage, "/hassan_thumbnail/dome")
dome.CreateIntensityAttr(1.0)
dome.CreateColorAttr(Gf.Vec3f(%(background)f))
# Karma: the dome as the background too
dome.GetPrim().CreateAttribute("karma:light:renderlightgeo", Sdf.ValueTypeNames.Bool).Set(True)
key = UsdLux.DistantLight.Define(stage, "/hassan_thumbnail/key")
key.CreateIntensityAttr(2.5)
key.CreateNormalizeAttr(True)   # intensity as irradiance, whatever the angle
key.CreateAngleAttr(4.0)
# The key shines from above, 40 degrees to the side of the camera (lights point down -z).
kaz, kel = az + math.radians(40.0), math.radians(50.0)
kz = Gf.Vec3d(math.sin(kaz) * math.cos(kel), math.sin(kel), math.cos(kaz) * math.cos(kel))
kx = Gf.Cross(Gf.Vec3d(0, 1, 0), kz).GetNormalized()
ky = Gf.Cross(kz, kx)
UsdGeom.Xformable(key).AddTransformOp().Set(Gf.Matrix4d(
    kx[0], kx[1], kx[2], 0, ky[0], ky[1], ky[2], 0, kz[0], kz[1], kz[2], 0, 0, 0, 0, 1))
'''


def library_preview_path(folder: str) -> str:
    return os.path.join(folder, os.path.basename(os.path.normpath(folder)) + "_preview.jpg").replace("\\", "/")


def _load(net, source):
    """A LOP that loads `source`: a LOP node, a USD file (Reference) or any
    geometry Houdini reads (SOP Create with a File SOP)."""
    if isinstance(source, hou.Node):
        fetch = net.createNode("fetch", "asset")
        fetch.parm("loppath").set(source.path())
        return fetch
    if source.lower().endswith(USD_EXTS):
        ref = net.createNode("reference::2.0", "asset")
        ref.parm("filepath1").set(source)
        ref.parm("primpath1").set("/asset")
        return ref
    create = net.createNode("sopcreate", "asset")
    create.parm("pathprefix").set("/asset/")
    file_sop = create.node("sopnet/create").createNode("file", "file")
    file_sop.parm("file").set(source)
    out = create.node("sopnet/create").createNode("output", "output0")
    out.setInput(0, file_sop)
    return create


def render(source, out_path: str, size: int = 512, renderer: str = "BRAY_HdKarma",
           azimuth: float = 35.0, elevation: float = 25.0, padding: float = 0.85, background: float = 0.45) -> str:
    """Render `source` (a LOP node or an asset file) to `out_path`."""
    net = hou.node("/obj").createNode("lopnet", "hassan_thumbnail")
    try:
        loader = _load(net, source)
        frame = net.createNode("pythonscript", "frame")
        frame.setInput(0, loader)
        frame.parm("python").set(_FRAMING % dict(azimuth=azimuth, elevation=elevation, padding=padding,
                                                  background=background))
        rop = net.createNode("usdrender_rop", "render")
        rop.setInput(0, frame)
        rop.parm("renderer").set(renderer)
        rop.parm("override_camera").set("/hassan_thumbnail/camera")
        rop.parm("override_res").set("specific")
        rop.parm("res_user1").set(size)
        rop.parm("res_user2").set(size)
        rop.parm("outputimage").set(out_path.replace("\\", "/"))
        rop.parm("trange").set("off")
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        rop.render(verbose=False)
        if not os.path.isfile(out_path):
            raise RuntimeError("the renderer wrote no image: %s" % out_path)
    finally:
        net.destroy()
    return out_path


def main(argv) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    size = int(argv[2]) if len(argv) > 2 else 512
    print(render(argv[0], argv[1], size))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
