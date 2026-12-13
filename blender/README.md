# Moseng's Hassan for Blender

The Blender side of Moseng's Backpack, like Moseng's Hassan is for Houdini.
It listens on `127.0.0.1:29701` (the Houdini Hassan uses 29700, so both can
run at once) and speaks the same protocol (`hassan_blender/protocol.py`).

A Blender 4.2+ extension (tested with 5.3).

## Install

Build the extension zip:

```
mkdir -p dist
blender --command extension build --source-dir blender/hassan_blender --output-dir dist
```

Then in Blender go to *Edit → Preferences → Get Extensions → ⌄ → Install from Disk…* and pick
`dist/hassan_blender-<version>.zip`. Or, from a shell:

```
blender --command extension install-file -r user_default -e dist/hassan_blender-<version>.zip
```

The server starts with Blender (*Preferences → Add-ons → Moseng's Hassan →
Start with Blender*). The **Hassan** tab in the 3D View's sidebar (N) shows
whether it listens, along with Start and Stop buttons and the last thing that happened.

## What Backpack can do with it

In Backpack, open *Window → Drop* (wired to an Explorer) and switch it to **Blender** at the top.

| From Backpack | In Blender |
|---|---|
| *Save as v00N…* / *Save into shot…* | saves the open scene as that version (never overwrites); Backpack records the comment |
| Project Browser: *Open in Blender* on a `.blend` version | opens it (asks first when the open scene has unsaved changes) |
| Project Browser: *Blender* on a cache | imports it into a new collection: Alembic and VDB (sequences play), USD, OBJ / PLY / STL (the frame at the current frame), FBX, glTF. `.bgeo` caches can't be read by Blender |
| A material | a Principled BSDF material on the selected objects: albedo (× AO), roughness (or inverted gloss), metallic, specular, normal, bump, emissive, opacity, translucency (subsurface), displacement; all images share one Mapping node |
| A texture | an Image Texture in the active object's material, wired when its input is still free |
| A Quixel 3D plant | a `<plant>` collection with one collection per variation at the chosen LOD (the nearest one it has), side by side, with the Atlas material (Billboard on the billboard LOD) |

Each change is one undo step. Errors open a popup in Blender and are also sent back to Backpack.

Houdini-only fields (`context`, `renderer`, `library`) are ignored: Blender
has no path variables like `$BACKPACK`, so textures keep their absolute paths.

## Test

```
blender -b --factory-startup --python blender/tests/test_hassan_blender.py
```

Starts the server on a free port (`HASSAN_BLENDER_PORT`), sends everything
Backpack sends through the socket and checks the scene.
