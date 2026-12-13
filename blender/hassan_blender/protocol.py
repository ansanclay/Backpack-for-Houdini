"""Wire protocol between Moseng's Backpack (sender) and Moseng's Hassan for
Blender (receiver): the same as the Houdini Hassan's (hassan_hou/protocol.py),
on its own port so both can run at once.

Framing: 4-byte big-endian length prefix + UTF-8 JSON body; one request per
connection, answered with one frame of the same shape.

Actions (protocol 2):
  ping                → {"status": "pong", "protocol": 2, "app": "blender",
                         "hip": <open .blend, "" when never saved>, "name",
                         "blender": <version>, "unsaved"}
  save_scene  path    → {"status": "saved", "path"} | error (never overwrites)
  open_scene  path    → {"status": "received"}
  import_cache path (frame as $F4 / $F), name, kind → {"status": "received"}
  import_material name, maps {sub_type: path}       → {"status": "built", "node"}
  send_image path, sub_type, name                   → {"status": "built", "node"}
  import_plant name, lod, max_lod, billboard_lod, variations, maps, billboard
                                                    → {"status": "received"}
Houdini-only fields ("context", "renderer", "library") are ignored.
"""

import json
import os

HOST = "127.0.0.1"
PORT = 29701
PROTOCOL_VERSION = 2


def port() -> int:
    """HASSAN_BLENDER_PORT points elsewhere (tests)."""
    return int(os.environ.get("HASSAN_BLENDER_PORT") or PORT)


def encode_message(payload: dict) -> bytes:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return len(body).to_bytes(4, "big") + body


def recv_message(sock):
    """One framed message from a connected socket; None on EOF / error."""
    header = _recv_exact(sock, 4)
    if header is None:
        return None
    body = _recv_exact(sock, int.from_bytes(header, "big"))
    if body is None:
        return None
    try:
        return json.loads(body.decode("utf-8"))
    except ValueError:
        return None


def _recv_exact(sock, n: int):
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
