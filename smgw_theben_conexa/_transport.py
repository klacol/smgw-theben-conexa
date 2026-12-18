"""Internal requests transport helpers."""

from __future__ import annotations

import ssl
from typing import Any

from requests.adapters import HTTPAdapter


class TLSAdapter(HTTPAdapter):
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


__all__ = ["TLSAdapter", "build_ssl_context"]
