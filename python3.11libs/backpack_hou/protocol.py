"""Wire protocol shared between Moseng Backpack (sender) and Backpack for Houdini (receiver).

Message framing: 4-byte big-endian length prefix + UTF-8 JSON body.

Payload schema (action = "import_material"):
{
    "version": 1,
    "action" : "import_material",
    "name"   : "Rock_Mossy_01",
    "maps"   : {
        "albedo"      : "C:/Backpack/textures/rock/rock_albedo_4k.png",
        "normal"      : "C:/Backpack/textures/rock/rock_normal_4k.png",
        "roughness"   : "C:/Backpack/textures/rock/rock_roughness_4k.png",
        "metallic"    : "C:/Backpack/textures/rock/rock_metallic_4k.png",
        "displacement": "C:/Backpack/textures/rock/rock_disp_4k.exr",
        "ao"          : "C:/Backpack/textures/rock/rock_ao_4k.png"
    },
    "preview": "C:/Backpack/.thumbs/rock_albedo_4k.png",  // optional
    "context": "obj",                                     // or "stage" (Solaris)
    "renderer": "karma",  // stage only: redshift | karma | mtlx | arnold | arnold_mtlx
    "library": "M:/BACKPACK"  // optional: paths inside it become $BACKPACK/…
}

Protocol 2 adds:
  {"action": "ping"}                       → {"status": "pong", "protocol": 2,
                                               "hip", "name", "houdini", "unsaved"}
  {"action": "save_scene", "path": ...}    → {"status": "saved", "path"} | error
  {"action": "open_scene", "path": ...}    → {"status": "received"}
  {"action": "import_cache", "path": ".../fire.$F4.bgeo.sc", "name": "fire",
   "kind": "bgeo.sc", "context": "obj" | "stage"} → {"status": "received"}
  {"action": "import_plant", "name", "lod", "max_lod", "billboard_lod",
   "variations": [{"name": "Var1", "template": ".../Var1_LOD{lod}.fbx", "lods": [0, 1]}],
   "maps", "billboard", "renderer", "library"} → {"status": "built", "node"} | error
"""

import json

HOST             = "127.0.0.1"
PORT             = 29700
# 2: ping answers with the open scene; save_scene, open_scene, import_cache;
#    import_material takes "context": "stage" and "renderer": it builds in the
#    active Material Library LOP and answers "built" (with "node") or "error".
PROTOCOL_VERSION = 2

# All recognized sub-type keys (matches backpack.constants.SUB_TYPE_PATTERNS labels)
KNOWN_SUB_TYPES = {
    "albedo", "normal", "roughness", "metallic", "specular",
    "displacement", "bump", "ao", "emissive", "opacity",
    "gloss", "cavity", "curvature", "translucency", "fuzz",
}


def encode_message(payload: dict) -> bytes:
    """Encode a dict into a length-prefixed UTF-8 JSON message."""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return len(body).to_bytes(4, "big") + body


def decode_message(raw: bytes) -> dict:
    """Decode the body bytes (without the 4-byte prefix) into a dict."""
    return json.loads(raw.decode("utf-8"))


def recv_message(sock) -> dict | None:
    """Blocking read of one framed message from a connected socket.

    Returns None on EOF / error.
    """
    header = _recv_exact(sock, 4)
    if header is None:
        return None
    length = int.from_bytes(header, "big")
    body   = _recv_exact(sock, length)
    if body is None:
        return None
    try:
        return decode_message(body)
    except Exception:
        return None


def _recv_exact(sock, n: int) -> bytes | None:
    buf = b""
    while len(buf) < n:
        try:
            chunk = sock.recv(n - len(buf))
        except OSError:
            return None
        if not chunk:
            return None
        buf += chunk
    return buf
