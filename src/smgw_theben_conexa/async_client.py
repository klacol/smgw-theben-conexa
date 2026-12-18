"""Optional asyncio client based on httpx.

Install the extra with ``pip install "smgw-theben-conexa[httpx]"`` (or
``uv add "smgw-theben-conexa[httpx]"``). The sync client stays based on
requests; both clients share models, validation and response parsing.
"""

from __future__ import annotations

import asyncio
import logging
import os
import ssl
from collections.abc import Callable, Sequence
from datetime import datetime
from time import perf_counter
from typing import Any

import httpx

from ._version import __version__
from .client import (
    _STATUS_MESSAGES,
    ConexaClient,
    _build_log_parameters,
    _build_readings_parameters,
    _client_kwargs_from_env,
    _coerce_database,
    _load_env_file,
    _numbered_credential_indices,
    _parse_channel_readings,
    _parse_gateway_info,
    _parse_log_entries,
    _parse_usage_point_info,
    _parse_usage_points,
    _response_excerpt,
)
from .exceptions import (
    ConexaAPIError,
    ConexaAuthenticationError,
    ConexaNetworkError,
    ConexaProtocolError,
)
from .models import (
    ChannelReadings,
    DatabaseType,
    LogEntry,
    SmgwInfo,
    UsagePoint,
    UsagePointInfo,
    group_usage_points_by_meter,
    select_active_usage_points,
    select_preferred_usage_points,
)
from .timings import RequestTiming

logger = logging.getLogger(__name__)


class ThebenHttpxDigestAuth(httpx.DigestAuth):
    """httpx Digest authentication that always uses MD5.

    CONEXA firmware advertises SHA-256 first and MD5 second, but accepts only
    MD5. httpx selects the first Digest challenge; this wrapper replaces its
    algorithm with MD5 before the Authorization header is computed.
    """

    def _parse_challenge(
        self,
        request: httpx.Request,
        response: httpx.Response,
        auth_header: str,
    ) -> Any:
        challenge = super()._parse_challenge(request, response, auth_header)
        return challenge._replace(algorithm="MD5")


class _TimedAsyncHTTPTransport(httpx.AsyncHTTPTransport):
    """Async transport that reports the wall time of every HTTP attempt."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._http_timing_callback: Callable[[float], None] | None = None

    def set_http_timing_callback(self, callback: Callable[[float], None] | None) -> None:
        self._http_timing_callback = callback

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        callback = self._http_timing_callback
        if callback is None:
            return await super().handle_async_request(request)
        started = perf_counter()
        try:
            return await super().handle_async_request(request)
        finally:
            callback(perf_counter() - started)


def _httpx_ssl_context(verify_ssl: bool, cert_file: os.PathLike[str]) -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    if verify_ssl:
        context.verify_mode = ssl.CERT_REQUIRED
        context.check_hostname = True
        context.load_verify_locations(cafile=os.fspath(cert_file))
    else:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    return context


class AsyncConexaClient(ConexaClient):
    """Async counterpart of :class:`ConexaClient`, using httpx.AsyncClient.

    Use ``async with AsyncConexaClient(...) as client: await client.connect()``.
    The constructor accepts the same arguments as the sync client.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._httpx_client: httpx.AsyncClient | None = None

    def _new_httpx_client(self) -> httpx.AsyncClient:
        verify: ssl.SSLContext | bool = True
        if self.scheme == "https":
            if self.cert_file is None:  # pragma: no cover - guarded by construction
                raise ConexaAuthenticationError("No certificate path configured")
            verify = _httpx_ssl_context(self.verify_ssl, self.cert_file)

        auth = None
        if self.username is not None and self.password is not None:
            auth = ThebenHttpxDigestAuth(self.username, self.password)

        transport = _TimedAsyncHTTPTransport(verify=verify)
        transport.set_http_timing_callback(self._record_http_roundtrip)
        return httpx.AsyncClient(
            auth=auth,
            headers={
                "Accept": "application/json",
                "User-Agent": f"smgw-theben-conexa/{__version__}",
            },
            timeout=httpx.Timeout(self.timeout),
            follow_redirects=True,
            max_redirects=5,
            transport=transport,
        )

    async def _post_json(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        started = perf_counter()
        http_roundtrips: list[float] = []
        previous_roundtrips = self._active_http_roundtrips
        self._active_http_roundtrips = http_roundtrips
        try:
            return await self._post_json_impl(method, params)
        finally:
            total_seconds = perf_counter() - started
            gateway_seconds = sum(http_roundtrips)
            self._active_http_roundtrips = previous_roundtrips
            self.timings.append(
                RequestTiming(
                    method=method,
                    total_seconds=total_seconds,
                    gateway_seconds=gateway_seconds,
                    client_seconds=max(0.0, total_seconds - gateway_seconds),
                    http_roundtrips=len(http_roundtrips),
                )
            )

    async def _post_json_impl(
        self, method: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        if not self._session_prepared or self._httpx_client is None:
            raise ConexaAuthenticationError("Not connected; call connect() first")

        url = f"{self.base_url}{self.api_path}"
        payload: dict[str, Any] = {"method": method}
        if params:
            payload.update(params)

        extensions: dict[str, Any] | None = None
        if self.server_hostname is not None:
            extensions = {"sni_hostname": self.server_hostname}

        logger.debug("POST %s method=%s (httpx)", url, method)
        request = self._httpx_client.build_request("POST", url, json=payload, extensions=extensions)
        try:
            response = await self._httpx_client.send(request)
        except httpx.TimeoutException as exc:
            raise ConexaNetworkError(
                f"Timeout after {self.timeout:g} s while calling {method}"
            ) from exc
        except httpx.ConnectError as exc:
            detail = str(exc)
            if self.scheme == "https" and (
                "certificate" in detail.lower() or "ssl" in detail.lower()
            ):
                hostname = self.server_hostname or self.ip_address
                raise ConexaNetworkError(
                    "TLS verification failed. Check the connection address or server_hostname "
                    f"against the gateway certificate ({hostname}): {detail}"
                ) from exc
            raise ConexaNetworkError(f"Network error while calling {method}: {detail}") from exc
        except httpx.HTTPError as exc:
            raise ConexaNetworkError(f"Network error while calling {method}: {exc}") from exc

        status = response.status_code
        if status == 401:
            excerpt = _response_excerpt(response)
            message = f"Authentication failed (HTTP 401) for {method}"
            if excerpt:
                message += f": {excerpt}"
            raise ConexaAuthenticationError(message, status_code=401, response_body=excerpt)
        if status != 200:
            excerpt = _response_excerpt(response)
            hint = _STATUS_MESSAGES.get(status, f"Unexpected HTTP status {status}")
            message = f"{hint} (HTTP {status}) for {method}"
            if excerpt:
                message += f": {excerpt}"
            raise ConexaAPIError(message, status_code=status, response_body=excerpt)

        try:
            data = response.json()
        except ValueError as exc:
            raise ConexaProtocolError(
                f"Gateway response for {method} is not valid JSON: {exc}"
            ) from exc
        if not isinstance(data, dict):
            raise ConexaProtocolError(f"Gateway response for {method} is not a JSON object")
        return data

    async def connect(self, check_ping: bool = True, validate: bool = True) -> bool:  # type: ignore[override]
        """Prepare the async session and optionally validate via ``smgw-info``."""

        if check_ping:
            reachable, error = await asyncio.to_thread(self.check_connectivity)
            if not reachable:
                logger.warning("Reachability check failed: %s; trying anyway", error)

        if self.scheme == "https":
            await asyncio.to_thread(self.download_certificate)
            self._infer_server_hostname_from_certificate()
            if self.verify_ssl:
                self.session.verify = str(self.cert_file)
            else:
                self.session.verify = False

        if self._httpx_client is not None:
            await self._httpx_client.aclose()
        self._httpx_client = self._new_httpx_client()
        self._session_prepared = True
        if validate:
            try:
                await self.get_gateway_info()
            except Exception:
                self._session_prepared = False
                self.is_connected = False
                raise

        self.is_connected = True
        self.user_id = ""
        logger.info("Async connection prepared for %s", self.base_url)
        return True

    async def get_gateway_info(self) -> SmgwInfo:  # type: ignore[override]
        logger.info("Fetching gateway information (httpx)")
        result = _parse_gateway_info(await self._post_json("smgw-info"))
        self.gateway_info = result
        return result

    async def get_user_info(self) -> list[UsagePoint]:  # type: ignore[override]
        logger.info("Fetching tariff usage points (httpx)")
        return _parse_usage_points(await self._post_json("user-info"))

    async def get_active_usage_points(self) -> list[UsagePoint]:  # type: ignore[override]
        return select_active_usage_points(await self.get_user_info())

    async def get_preferred_usage_points(self) -> list[UsagePoint]:  # type: ignore[override]
        return select_preferred_usage_points(await self.get_user_info())

    async def get_meter_ids(self) -> list[str]:  # type: ignore[override]
        return list(group_usage_points_by_meter(await self.get_user_info()))

    async def get_usage_point_info(  # type: ignore[override]
        self,
        usage_point_id: str,
        database: DatabaseType | str | None = None,
    ) -> UsagePointInfo:
        params: dict[str, Any] = {"usage-point-id": usage_point_id}
        if database is not None:
            params["database"] = _coerce_database(database).value
        return _parse_usage_point_info(await self._post_json("usage-point-info", params))

    async def get_log(  # type: ignore[override]
        self,
        fromtime: str | datetime | None = None,
        totime: str | datetime | None = None,
        fromindex: int | None = None,
        count: int | None = None,
    ) -> list[LogEntry]:
        params = _build_log_parameters(fromtime, totime, fromindex, count)
        return _parse_log_entries(await self._post_json("log", params))

    async def get_readings(  # type: ignore[override]
        self,
        usage_point_id: str,
        database: DatabaseType | str,
        channels: Sequence[str] | None = None,
        last_reading: bool = False,
        fromtime: str | datetime | None = None,
        totime: str | datetime | None = None,
    ) -> list[ChannelReadings]:
        params = _build_readings_parameters(
            usage_point_id, database, channels, last_reading, fromtime, totime
        )
        return _parse_channel_readings(await self._post_json("readings", params))

    async def trigger_self_test(self) -> bool:  # type: ignore[override]
        try:
            await self._post_json("self-test")
        except ConexaAPIError as exc:
            if exc.status_code == 403:
                logger.warning(
                    "Self-test refused: it may only run once every 10 minutes or already be running"
                )
            raise
        return True

    async def aclose(self) -> None:
        """Close the httpx client and the inherited requests session."""

        if self._httpx_client is not None:
            await self._httpx_client.aclose()
            self._httpx_client = None
        ConexaClient.close(self)

    def close(self) -> None:
        raise RuntimeError("AsyncConexaClient is async; use 'async with' or 'await aclose()'")

    def __enter__(self) -> Any:
        raise TypeError("AsyncConexaClient must be used with 'async with'")

    async def __aenter__(self) -> AsyncConexaClient:
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        await self.aclose()

    def __repr__(self) -> str:
        return (
            f"AsyncConexaClient(host={self.ip_address!r}, port={self.port}, "
            f"scheme={self.scheme!r}, connected={self.is_connected})"
        )


def create_async_clients_from_env(*, load_env_file: bool = True) -> list[AsyncConexaClient]:
    """Create one async client for every configured credential pair."""

    _load_env_file(load_env_file)
    clients: list[AsyncConexaClient] = []
    classic_configured = any(
        os.getenv(name) is not None for name in ("CONEXA_USERNAME", "CONEXA_PASSWORD")
    )
    if classic_configured:
        clients.append(AsyncConexaClient(**_client_kwargs_from_env()))
    for index in _numbered_credential_indices():
        clients.append(AsyncConexaClient(**_client_kwargs_from_env(str(index))))
    if not clients:
        clients.append(AsyncConexaClient(**_client_kwargs_from_env()))
    return clients


__all__ = [
    "AsyncConexaClient",
    "ThebenHttpxDigestAuth",
    "create_async_clients_from_env",
]
