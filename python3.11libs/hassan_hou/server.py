"""TCP server — listens for requests from Moseng's Backpack.

Runs in a daemon background thread so it never blocks Houdini's main loop.
Scene work always happens on the main thread: requests that only change the
scene (materials, textures, cache imports, opening a scene) are ACKed at
once and deferred with hdefereval.executeDeferred(); requests whose answer
Moseng's Backpack needs (ping with the open scene, saving a version) wait for the
main thread with hdefereval.executeInMainThreadWithResult().

Actions (protocol 2): ping, import_material (context "obj" | "stage"),
send_image, save_scene, open_scene, import_cache, import_plant.

What happens shows in Houdini's status bar; what fails opens an error dialog
(hassan_hou.messages), also when Moseng's Backpack was already answered.
"""

import json
import os
import socket
import threading

from hassan_hou.protocol import HOST, PORT, PROTOCOL_VERSION, recv_message

# ── Singleton ─────────────────────────────────────────────────────────────────

_SERVER: "HassanServer | None" = None


def get_server() -> "HassanServer":
    global _SERVER
    if _SERVER is None:
        _SERVER = HassanServer()
    return _SERVER


# ── Server class ──────────────────────────────────────────────────────────────

class HassanServer:
    """Thread-safe TCP server — one instance per Houdini session."""

    def __init__(self, host: str = HOST, port: int = PORT):
        self._host    = host
        self._port    = port
        self._running = False
        self._thread: threading.Thread | None = None
        self._sock:   socket.socket   | None = None

    # ── Public API ────────────────────────────────────────────────────────────

    def start(self) -> None:
        if self._running:
            _log("Server already running on port %d." % self._port)
            return
        try:
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self._sock.bind((self._host, self._port))
            self._sock.listen(5)
            self._sock.settimeout(1.0)   # allows periodic stop-check
        except OSError as exc:
            from hassan_hou import messages
            messages.warning("Cannot listen on port %d (%s). Is another Houdini running Moseng's Hassan? "
                             "Moseng's Backpack talks to that one." % (self._port, exc), _TITLE)
            return

        self._running = True
        self._thread  = threading.Thread(
            target=self._accept_loop,
            name="HassanServer",
            daemon=True,
        )
        self._thread.start()
        _log("Listening on %s:%d — ready to receive from Moseng's Backpack." % (
            self._host, self._port))

    def stop(self) -> None:
        self._running = False
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        _log("Server stopped.")

    def is_running(self) -> bool:
        return self._running

    # ── Internal ─────────────────────────────────────────────────────────────

    def _accept_loop(self) -> None:
        while self._running:
            try:
                conn, addr = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(
                target=self._handle_connection,
                args=(conn, addr),
                daemon=True,
            ).start()

    def _handle_connection(self, conn: socket.socket, addr) -> None:
        try:
            msg = recv_message(conn)
            if msg is None:
                return

            action = msg.get("action", "")

            if action == "import_material":
                self._dispatch_import(msg, conn)
                return   # conn closed inside _dispatch_import after ACK

            elif action == "import_plant":
                try:
                    path = _on_main(_plant, msg)
                    _log("Plant built: %s" % path)
                    _send_response(conn, {"status": "built", "node": path, "message": "Built %s" % path})
                except Exception as exc:
                    _send_response(conn, {"status": "error", "message": str(exc)})
                    _error(exc, "Building the plant")

            elif action == "send_image":
                self._dispatch_image(msg, conn)
                return

            elif action == "ping":
                reply = {"status": "pong", "protocol": PROTOCOL_VERSION}
                try:
                    from hassan_hou import pipeline_ops
                    reply.update(_on_main(pipeline_ops.session_info))
                except Exception as exc:
                    reply["error"] = str(exc)
                _send_response(conn, reply)

            elif action == "save_scene":
                path = msg.get("path", "")
                try:
                    from hassan_hou import pipeline_ops
                    saved = _on_main(pipeline_ops.save_scene, path)
                    _log("Saved %s" % saved)
                    _send_response(conn, {"status": "saved", "path": saved})
                except Exception as exc:
                    _send_response(conn, {"status": "error", "message": str(exc)})
                    _error(exc, "Saving %s" % os.path.basename(path))

            elif action == "open_scene":
                path = msg.get("path", "")
                _send_response(conn, {"status": "received", "message": "Opening %s" % os.path.basename(path)})
                _defer(_ops_call, "open_scene", path)

            elif action == "hassan_updated":
                # Moseng's Backpack installed a new Hassan: ask for a restart.
                from hassan_hou import update
                _send_response(conn, update.on_updated(msg))

            elif action == "import_cache":
                name = msg.get("name", "cache")
                context = msg.get("context", "obj")
                where = "/stage" if context == "stage" else "/obj"
                _send_response(conn, {"status": "received", "message": "Importing %s into %s" % (name, where)})
                _defer(_ops_call, "import_cache", msg.get("path", ""), name, msg.get("kind", ""), context)

            else:
                _log("Unknown action: %r" % action)
                _send_response(conn, {"status": "error", "message": "unknown action"})

        except Exception as exc:
            _error(exc, "A request from Moseng's Backpack")
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _dispatch_import(self, msg: dict, conn: socket.socket) -> None:
        """ACK immediately, then defer the heavy scene work to the main thread."""
        import re
        name      = msg.get("name", "Unnamed_Material")
        maps      = msg.get("maps", {})
        preview   = msg.get("preview", "")
        context   = msg.get("context", "obj")
        library   = msg.get("library", "")
        safe_name = re.sub(r"[^A-Za-z0-9_]", "_", name).strip("_") or "Material"

        _log("Received material: %r  maps: %s" % (name, list(maps.keys())))

        # Solaris: build now and answer with the result, so Moseng's Backpack can say
        # what went wrong (no active Material Library, renderer missing).
        if context == "stage":
            renderer = msg.get("renderer", "redshift")
            try:
                path = _on_main(_stage_material, name, maps, renderer, library)
                _log("Material built: %r  →  %s" % (name, path))
                _send_response(conn, {"status": "built", "node": path,
                                      "message": "Built %s" % path})
            except Exception as exc:
                _send_response(conn, {"status": "error", "message": str(exc)})
                _error(exc, "Building the material %s" % name)
            return

        # Send ACK before closing the socket — Moseng's Backpack is waiting
        _send_response(conn, {
            "status" : "received",
            "node"   : safe_name,
            "message": "Building Redshift network for \"%s\"" % name,
        })
        try:
            conn.close()
        except OSError:
            pass

        # Defer scene modification to Houdini's main thread
        _defer(_build_deferred, name, maps, preview, library)

    def _dispatch_image(self, msg: dict, conn: socket.socket) -> None:
        """ACK immediately, then add a rsTexture node to the active builder."""
        path     = msg.get("path", "")
        sub_type = msg.get("sub_type", "")
        name     = msg.get("name", path)
        library  = msg.get("library", "")

        _send_response(conn, {
            "status" : "received",
            "message": "Adding rsTexture_%s to active builder" % (sub_type.capitalize() or "Texture"),
        })
        try:
            conn.close()
        except OSError:
            pass

        _log("Received image: %r  sub_type: %r" % (name, sub_type))

        try:
            import hdefereval
            hdefereval.executeDeferred(_image_deferred, path, sub_type, name, library)
        except ImportError:
            _image_deferred(path, sub_type, name, library)


# ── Deferred callbacks (run on main thread) ───────────────────────────────────

def _reload_material_builder():
    """Always reload material_builder so pulled code takes effect immediately."""
    import importlib
    import sys
    mod_name = "hassan_hou.material_builder"
    if mod_name in sys.modules:
        importlib.reload(sys.modules[mod_name])
    else:
        import hassan_hou.material_builder  # noqa: F401


def _linker():
    """backpack_vars, reloaded so pulled code takes effect."""
    import importlib
    from hassan_hou import backpack_vars
    return importlib.reload(backpack_vars)


def _stage_material(name: str, maps: dict, renderer: str, library: str) -> str:
    maps = _linker().link_maps(maps, library)
    return _ops_result("import_material_stage", name, maps, renderer)


def _plant(msg: dict) -> str:
    """A Quixel 3D plant in /stage (plants.py, reloaded)."""
    import importlib
    from hassan_hou import pipeline_ops, plants, stage_materials
    _reload_material_builder()
    for mod in (pipeline_ops, stage_materials, plants):
        importlib.reload(mod)
    link = _linker()
    library = msg.get("library", "")
    msg = dict(msg)
    msg["maps"] = link.link_maps(msg.get("maps", {}), library)
    msg["billboard"] = link.link_maps(msg.get("billboard") or {}, library)
    msg["variations"] = [dict(v, template=link.link_path(v.get("template", ""), library))
                         for v in msg.get("variations", [])]
    return plants.import_plant(msg)


def _build_deferred(name: str, maps: dict, preview: str, library: str = "") -> None:
    _reload_material_builder()
    from hassan_hou.material_builder import build_rs_material
    try:
        maps = _linker().link_maps(maps, library)
        node_path = build_rs_material(name, maps)
        _log("Material built: %r  →  %s" % (name, node_path))
    except Exception as exc:
        _error(exc, "Building the material %s" % name)


def _image_deferred(path: str, sub_type: str, name: str, library: str = "") -> None:
    _reload_material_builder()
    from hassan_hou.material_builder import add_texture_to_active_builder
    try:
        path = _linker().link_path(path, library)
        node_path = add_texture_to_active_builder(path, sub_type)
        _log("Texture added: %r  →  %s" % (name, node_path))
    except Exception as exc:
        _error(exc, "Adding the texture %s" % name)


def _ops_result(func_name: str, *args):
    """Run a pipeline_ops function (reloaded, so pulled code takes effect)
    and return its result; exceptions propagate."""
    import importlib
    import sys
    _reload_material_builder()
    mod = sys.modules.get("hassan_hou.pipeline_ops")
    if mod is not None:
        importlib.reload(mod)
    from hassan_hou import pipeline_ops
    return getattr(pipeline_ops, func_name)(*args)


def _ops_call(func_name: str, *args) -> None:
    """Run a pipeline_ops function, logging the result or the error."""
    try:
        result = _ops_result(func_name, *args)
        _log("%s → %s" % (func_name, result))
    except Exception as exc:
        _error(exc, {"open_scene": "Opening the scene", "import_cache": "Importing the cache"}.get(func_name, func_name))


# ── Helpers ───────────────────────────────────────────────────────────────────

def _ui() -> bool:
    try:
        import hou
        return hou.isUIAvailable()
    except Exception:
        return False


def _defer(fn, *args) -> None:
    """Run `fn` on Houdini's main thread later (directly without a UI)."""
    if _ui():
        import hdefereval
        hdefereval.executeDeferred(fn, *args)
    else:
        fn(*args)


def _on_main(fn, *args):
    """Run `fn` on Houdini's main thread and return its result."""
    if _ui():
        import hdefereval
        return hdefereval.executeInMainThreadWithResult(fn, *args)
    return fn(*args)


def _send_response(conn: socket.socket, payload: dict) -> None:
    """Write one length-prefixed JSON frame to the open connection."""
    try:
        body  = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        frame = len(body).to_bytes(4, "big") + body
        conn.sendall(frame)
    except OSError:
        pass


_TITLE = "Moseng's Hassan"


def _log(msg: str) -> None:
    """The status bar (printed without a UI)."""
    from hassan_hou import messages
    messages.status(msg, _TITLE)


def _error(exc: BaseException, what: str) -> None:
    """An error dialog with the traceback (call inside `except`)."""
    from hassan_hou import messages
    messages.report(exc, _TITLE, what)
