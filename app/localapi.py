"""A loopback-only read-only JSON endpoint for other widgets and scripts."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit


class _Handler(BaseHTTPRequestHandler):
    server_version = "CodeMode/1.0"

    def do_GET(self) -> None:  # noqa: N802 (HTTP API)
        if urlsplit(self.path).path not in ("/usage.json", "/usage"):
            self.send_error(404, "Not found")
            return
        try:
            body = json.dumps(self.server.snapshot(), ensure_ascii=False).encode("utf-8")
        except Exception:
            self.send_error(500, "Snapshot unavailable")
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, handler, snapshot):
        self.snapshot = snapshot
        super().__init__(address, handler)


class UsageServer:
    def __init__(self, snapshot):
        self._snapshot = snapshot
        self._server: _Server | None = None
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._server is not None

    @property
    def port(self) -> int | None:
        if self._server is None:
            return None
        return int(self._server.server_address[1])

    def start(self, port: int) -> int:
        if self._server is not None:
            self.stop()
        server = _Server(("127.0.0.1", int(port)), _Handler, self._snapshot)
        thread = threading.Thread(target=server.serve_forever, name="codemode-usage-api", daemon=True)
        thread.start()
        self._server = server
        self._thread = thread
        return int(server.server_address[1])

    def stop(self) -> None:
        server, thread = self._server, self._thread
        self._server = None
        self._thread = None
        if server is None:
            return
        try:
            server.shutdown()
        except Exception:
            pass
        try:
            server.server_close()
        except Exception:
            pass
        if thread is not None:
            thread.join(timeout=2)
