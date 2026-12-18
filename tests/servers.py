"""Tiny local HTTP/HTTPS server for end-to-end tests (no external network)."""

from __future__ import annotations

import json
import ssl
import sys
import threading
from collections.abc import Callable, Iterable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

Responder = Callable[[dict[str, Any]], tuple[int, Any, Any]]


class _QuietThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request: Any, client_address: Any) -> None:
        error = sys.exc_info()[1]
        if isinstance(error, (OSError, ssl.SSLError, ConnectionError)):
            return
        super().handle_error(request, client_address)


class GatewayServer:
    """Run a responder on an ephemeral localhost port.

    ``responder`` receives a recorded request and returns
    ``(status, payload, headers)``. ``payload`` may be ``bytes`` or a
    JSON-serialisable value. ``headers`` may be a mapping or an iterable of
    ``(name, value)`` pairs (for repeated headers such as WWW-Authenticate).
    """

    def __init__(
        self,
        responder: Responder,
        *,
        tls_cert: str | None = None,
        tls_key: str | None = None,
    ) -> None:
        self.responder = responder
        self.requests: list[dict[str, Any]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self) -> None:  # noqa: N802 (stdlib naming)
                length = int(self.headers.get("Content-Length", "0") or 0)
                raw = self.rfile.read(length)
                try:
                    body = json.loads(raw) if raw else None
                except json.JSONDecodeError:
                    body = None
                record = {
                    "method": "POST",
                    "path": self.path,
                    "headers": {key.lower(): value for key, value in self.headers.items()},
                    "raw": raw,
                    "json": body,
                }
                outer.requests.append(record)
                status, payload, extra_headers = outer.responder(record)
                if isinstance(payload, bytes):
                    content = payload
                elif payload is None:
                    content = b""
                else:
                    content = json.dumps(payload).encode("utf-8")

                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(content)))
                self.send_header("Connection", "close")
                if extra_headers:
                    items: Iterable[tuple[str, str]]
                    items = (
                        extra_headers.items() if isinstance(extra_headers, dict) else extra_headers
                    )
                    for key, value in items:
                        self.send_header(key, value)
                self.end_headers()
                self.wfile.write(content)
                self.close_connection = True

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

        self.httpd = _QuietThreadingHTTPServer(("127.0.0.1", 0), Handler)
        if tls_cert is not None:
            if tls_key is None:
                raise ValueError("tls_key is required together with tls_cert")
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(tls_cert, tls_key)
            self.httpd.socket = context.wrap_socket(self.httpd.socket, server_side=True)
        self.port = int(self.httpd.server_address[1])
        self._thread: threading.Thread | None = None

    def __enter__(self) -> GatewayServer:
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)
