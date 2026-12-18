"""Internal requests transport helpers."""

from __future__ import annotations

import ssl
from collections.abc import Callable
from time import perf_counter
from typing import Any

from requests import PreparedRequest, Response
from requests.adapters import HTTPAdapter


class TimingHTTPAdapter(HTTPAdapter):
    """HTTPAdapter that reports the wall time of every HTTP attempt."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._http_timing_callback: Callable[[float], None] | None = None

    def set_http_timing_callback(self, callback: Callable[[float], None] | None) -> None:
        self._http_timing_callback = callback

    def send(self, request: PreparedRequest, *args: Any, **kwargs: Any) -> Response:
        callback = self._http_timing_callback
        if callback is None:
            return super().send(request, *args, **kwargs)
        started = perf_counter()
        try:
            return super().send(request, *args, **kwargs)
        finally:
            callback(perf_counter() - started)


class TLSAdapter(TimingHTTPAdapter):
    """HTTPAdapter that applies the library's TLS context to every connection."""

    def __init__(
        self,
        ssl_context: ssl.SSLContext,
        *,
        server_hostname: str | None = None,
        **kwargs: Any,
    ) -> None:
        self._ssl_context = ssl_context
        self._server_hostname = server_hostname
        super().__init__(**kwargs)

    def init_poolmanager(
        self,
        connections: int,
        maxsize: int,
        block: bool = False,
        **pool_kwargs: Any,
    ) -> None:
        pool_kwargs["ssl_context"] = self._ssl_context
        if self._server_hostname is not None:
            # Connect to the configured address (often an IP), but send this
            # name as SNI and verify the certificate against it.
            pool_kwargs["server_hostname"] = self._server_hostname
            pool_kwargs["assert_hostname"] = self._server_hostname
        super().init_poolmanager(connections, maxsize, block=block, **pool_kwargs)


def build_ssl_context(verify_ssl: bool) -> ssl.SSLContext:
    """Create a TLS 1.2+ client context that starts without any trusted CAs."""

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    if verify_ssl:
        context.verify_mode = ssl.CERT_REQUIRED
        context.check_hostname = True
    else:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    return context


__all__ = ["TLSAdapter", "TimingHTTPAdapter", "build_ssl_context"]
