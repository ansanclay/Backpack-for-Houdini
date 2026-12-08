"""Tell a running Moseng's Backpack something: it shows the notice and reads
the open project again, so its Project Browser lists the new caches.

Backpack listens on 127.0.0.1:29711 (where a second launch hands it dropped
files): it greets with a banner, takes one JSON body and answers OK.
HASSAN_BACKPACK_PORT points elsewhere (tests: not the artist's Backpack).
"""

import json
import os
import socket

_BANNER = b"MOSENG-BACKPACK 1\n"
_ACK = b"OK\n"


def _recv(sock, n: int) -> bytes:
    data = b""
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk:
            break
        data += chunk
    return data


def notify(text: str) -> bool:
    """Show `text` in Moseng's Backpack; False when it is not running."""
    port = int(os.environ.get("HASSAN_BACKPACK_PORT") or 29711)
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5) as sock:
            sock.settimeout(2.0)
            if _recv(sock, len(_BANNER)) != _BANNER:
                return False
            sock.sendall(json.dumps({"notice": text}).encode("utf-8"))
            sock.shutdown(socket.SHUT_WR)
            return _recv(sock, len(_ACK)) == _ACK
    except OSError:
        return False
