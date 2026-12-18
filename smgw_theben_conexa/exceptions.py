"""Exception hierarchy for :mod:`smgw_theben_conexa`."""

from __future__ import annotations


class ConexaClientError(Exception):
    """Base class for all errors raised by this library."""


class ConexaNetworkError(ConexaClientError):
    """The gateway could not be reached or the connection failed."""


class ConexaProtocolError(ConexaClientError):
    """The gateway returned a response that does not match the IF_GW_CON schema."""


class ConexaAPIError(ConexaClientError):
    """The gateway rejected a request or answered with an unexpected status."""

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        response_body: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.response_body = response_body


class ConexaAuthenticationError(ConexaAPIError):
    """The gateway rejected the credentials (HTTP 401)."""


__all__ = [
    "ConexaAPIError",
    "ConexaAuthenticationError",
    "ConexaClientError",
    "ConexaNetworkError",
    "ConexaProtocolError",
]
