"""TCP server — listens for material payloads from Moseng Backpack.

Runs in a daemon background thread so it never blocks Houdini's main loop.
When a valid "import_material" packet arrives, it defers the scene-graph
call to the main thread via hdefereval.executeDeferred().
"""

import socket
import threading
import traceback

from backpack_hou.protocol import HOST, PORT, recv_message

# ── Singleton ─────────────────────────────────────────────────────────────────

_SERVER: "BackpackServer | None" = None


def get_server() -> "BackpackServer":
    global _SERVER
    if _SERVER is None:
        _SERVER = BackpackServer()
    return _SERVER


# ── Server class ──────────────────────────────────────────────────────────────

class BackpackServer:
    """Thread-safe TCP server.  One instance per Houdini session."""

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
            self._sock.settimeout(1.0)   # allow periodic stop-check
        except OSError as exc:
            _log("Cannot start server: %s" % exc)
            return

        self._running = True
        self._thread  = threading.Thread(
            target=self._accept_loop,
            name="BackpackHouServer",
            daemon=True,
        )
        self._thread.start()
        _log("Listening on %s:%d — ready to receive from Moseng Backpack." % (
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
                self._dispatch_import(msg)
            elif action == "ping":
                _log("Ping from %s" % str(addr))
            else:
                _log("Unknown action: %r" % action)
        except Exception:
            traceback.print_exc()
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _dispatch_import(self, msg: dict) -> None:
        """Defer the heavy Houdini scene work to the main thread."""
        name    = msg.get("name", "Unnamed_Material")
        maps    = msg.get("maps", {})
        preview = msg.get("preview", "")

        _log("Received material: %r  maps: %s" % (name, list(maps.keys())))

        # hdefereval schedules the callable on Houdini's main event loop thread
        try:
            import hdefereval
            hdefereval.executeDeferred(_build_deferred, name, maps, preview)
        except ImportError:
            # Fallback for unit-test / non-Houdini context
            _build_deferred(name, maps, preview)


# ── Deferred builder (runs on main thread) ────────────────────────────────────

def _build_deferred(name: str, maps: dict, preview: str) -> None:
    from backpack_hou.material_builder import build_rs_material
    try:
        build_rs_material(name, maps)
        _log("Material built: %r" % name)
    except Exception:
        traceback.print_exc()
        _log("ERROR: failed to build material %r — see console." % name)


# ── Logging ───────────────────────────────────────────────────────────────────

def _log(msg: str) -> None:
    print("[Backpack] " + msg)
    try:
        import hou
        hou.ui.setStatusMessage("[Backpack] " + msg)
    except Exception:
        pass
