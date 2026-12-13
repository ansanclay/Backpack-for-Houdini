"""TCP server: listens for Moseng's Backpack on 127.0.0.1:29701.

Connections are served on background threads; everything that touches
Blender's data runs on the main thread, in `pump()` (a persistent
bpy.app.timers timer; tests call it themselves). Requests whose answer
Backpack needs (ping, save_scene, a material or texture) wait for the main
thread; the rest (open_scene, import_cache, import_plant) are acknowledged at
once and done afterwards. While Blender is busy (rendering, a modal tool) a
ping goes unanswered, which Backpack reads as "busy".
"""

import queue
import socket
import threading
import traceback

from . import messages, protocol

# How long a request waits for the main thread (Backpack waits 4 s; a ping 1.5 s).
WAIT = 3.5
PING_WAIT = 1.2


class _Job:
    def __init__(self, fn, args, what: str, undo: bool = False):
        self.fn, self.args, self.what, self.undo = fn, args, what, undo
        self.done = threading.Event()
        self.result = None
        self.error = None
        self.cancelled = False


_jobs: "queue.Queue[_Job]" = queue.Queue()


def pump() -> None:
    """Run what the connections queued (main thread)."""
    while True:
        try:
            job = _jobs.get_nowait()
        except queue.Empty:
            return
        if job.cancelled:
            continue
        try:
            job.result = job.fn(*job.args)
            if job.undo:
                _undo_push(job.what)
            if job.what and isinstance(job.result, str):
                messages.status(job.result)
        except Exception as exc:
            job.error = exc
            messages.error("%s: %s" % (job.what or "A request from Moseng's Backpack", exc),
                           traceback.format_exc())
        job.done.set()


def _undo_push(what: str) -> None:
    """An undo step for a change Backpack made, which also marks the file
    as changed (scripted edits alone don't)."""
    import bpy
    from . import ops
    if bpy.app.background:  # no undo there
        return
    try:
        with ops.window():
            bpy.ops.ed.undo_push(message="Moseng's Hassan: %s" % what)
    except RuntimeError:  # no window (background)
        pass


def on_main(fn, *args, what: str = "", timeout: float = WAIT, undo: bool = False):
    """Run `fn` on the main thread and return its result (exceptions
    propagate). TimeoutError when Blender doesn't get to it in time; then it
    never runs."""
    job = _Job(fn, args, what, undo)
    _jobs.put(job)
    if not job.done.wait(timeout):
        job.cancelled = True
        raise TimeoutError("Blender is busy")
    if job.error is not None:
        raise job.error
    return job.result


def defer(fn, *args, what: str = "", undo: bool = False) -> None:
    """Run `fn` on the main thread later; errors open a dialog."""
    _jobs.put(_Job(fn, args, what, undo))


class Server:
    def __init__(self):
        self._sock = None
        self._thread = None
        self._running = False
        self.port = protocol.port()

    def running(self) -> bool:
        return self._running

    def start(self) -> bool:
        if self._running:
            return True
        self.port = protocol.port()
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows: no second listener on the port
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((protocol.HOST, self.port))
            sock.listen(5)
            sock.settimeout(1.0)
        except OSError as exc:
            messages.error("Cannot listen on port %d (%s). Is another Blender running Moseng's Hassan? "
                           "Moseng's Backpack talks to that one." % (self.port, exc))
            return False
        self._sock = sock
        self._running = True
        self._thread = threading.Thread(target=self._accept_loop, name="HassanServer", daemon=True)
        self._thread.start()
        messages.status("Listening on %s:%d for Moseng's Backpack" % (protocol.HOST, self.port))
        return True

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        try:
            self._sock.close()
        except OSError:
            pass
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        self._sock = self._thread = None
        messages.status("Stopped")

    def _accept_loop(self) -> None:
        while self._running:
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn) -> None:
        try:
            conn.settimeout(5.0)
            msg = protocol.recv_message(conn)
            if msg is not None:
                reply = handle(msg)
                if reply is not None:
                    conn.sendall(protocol.encode_message(reply))
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass


def _error(exc: BaseException) -> dict:
    return {"status": "error", "message": str(exc) or type(exc).__name__}


def handle(msg: dict):
    """The answer to one request (None: none, Blender is busy)."""
    from . import materials, ops, plants

    action = msg.get("action", "")
    if action == "ping":
        try:
            info = on_main(ops.session_info, timeout=PING_WAIT)
        except TimeoutError:
            return None
        return dict(status="pong", protocol=protocol.PROTOCOL_VERSION, **info)

    if action == "save_scene":
        path = msg.get("path", "")
        try:
            return {"status": "saved", "path": on_main(ops.save_scene, path, what="Saving the scene")}
        except Exception as exc:
            return _error(exc)

    if action == "open_scene":
        path = msg.get("path", "")
        defer(ops.open_scene, path, what="Opening the scene")
        return {"status": "received", "message": "Opening %s" % ops.basename(path)}

    if action == "import_cache":
        name = msg.get("name") or "cache"
        defer(ops.import_cache, msg.get("path", ""), name, what="Importing the cache %s" % name, undo=True)
        return {"status": "received", "message": "Importing %s into Blender" % name}

    if action == "import_material":
        name = msg.get("name") or "Material"
        try:
            built = on_main(materials.import_material, name, msg.get("maps") or {},
                            what="Building the material %s" % name, undo=True)
            return {"status": "built", "node": built, "message": "Built %s" % built}
        except Exception as exc:
            return _error(exc)

    if action == "send_image":
        name = msg.get("name") or msg.get("path", "")
        try:
            built = on_main(materials.add_texture, msg.get("path", ""), msg.get("sub_type", ""),
                            what="Adding the texture %s" % name, undo=True)
            return {"status": "built", "node": built, "message": "Added %s" % built}
        except Exception as exc:
            return _error(exc)

    if action == "import_plant":
        name = msg.get("name") or "Plant"
        defer(plants.import_plant, msg, what="Importing the plant %s" % name, undo=True)
        return {"status": "received", "message": "Importing %s into Blender" % name}

    return {"status": "error", "message": "unknown action %r" % action}


_SERVER = Server()


def get() -> Server:
    return _SERVER
