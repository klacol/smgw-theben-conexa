"""Tests for the optional httpx-based async client."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

import httpx
import pytest
from requests.utils import parse_dict_header

import smgw_theben_conexa
from smgw_theben_conexa import (
    AsyncConexaClient,
    ConexaAPIError,
    ConexaAuthenticationError,
    ConexaNetworkError,
    ConexaProtocolError,
)
from smgw_theben_conexa.async_client import (
    ThebenHttpxDigestAuth,
    create_async_clients_from_env,
)
from tests.servers import GatewayServer
from tests.test_digest_integration import (
    PASSWORD,
    USERNAME,
    DigestGateway,
)
from tests.test_tls_integration import (
    DNS_ONLY_CERT,
    DNS_ONLY_KEY,
    MULTI_SAN_CERT,
    MULTI_SAN_KEY,
)
from tests.test_tls_integration import _responder as tls_responder


def test_async_client_is_lazily_exported() -> None:
    assert smgw_theben_conexa.AsyncConexaClient is AsyncConexaClient
    assert smgw_theben_conexa.ThebenHttpxDigestAuth is ThebenHttpxDigestAuth
    assert smgw_theben_conexa.create_async_clients_from_env is create_async_clients_from_env


def _gateway(record: dict[str, Any]) -> tuple[int, Any, Any]:
    from tests.test_http_integration import _gateway as sync_gateway

    return sync_gateway(record)


@pytest.mark.parametrize("md5_first", [True, False])
def test_async_digest_forces_md5_for_both_challenge_orders(md5_first: bool) -> None:
    gateway = DigestGateway(md5_first=md5_first)

    async def scenario() -> None:
        with GatewayServer(gateway) as server:
            async with AsyncConexaClient(
                "127.0.0.1",
                port=server.port,
                scheme="http",
                username=USERNAME,
                password=PASSWORD,
                timeout=5,
            ) as client:
                assert await client.connect(check_ping=False) is True
                assert client.gateway_info is not None
                assert client.gateway_info.smgw_id == "ETHE-TEST-0001"

            auth_headers = [
                request["headers"]["authorization"]
                for request in server.requests
                if "authorization" in request["headers"]
            ]
            assert auth_headers
            parsed = parse_dict_header(auth_headers[-1][len("Digest ") :])
            assert parsed["algorithm"] == "MD5"
            assert len(parsed["response"]) == 32

    asyncio.run(scenario())
    assert gateway.rejected == []


def test_async_digest_wrong_password_is_authentication_error() -> None:
    gateway = DigestGateway()

    async def scenario() -> None:
        with GatewayServer(gateway) as server:
            async with AsyncConexaClient(
                "127.0.0.1",
                port=server.port,
                scheme="http",
                username=USERNAME,
                password="wrong",
                timeout=5,
            ) as client:
                with pytest.raises(ConexaAuthenticationError) as caught:
                    await client.connect(check_ping=False)
                assert caught.value.status_code == 401
                assert client.is_connected is False

    asyncio.run(scenario())
    assert gateway.rejected


def test_async_full_http_flow() -> None:
    async def scenario() -> None:
        with GatewayServer(_gateway) as server:
            async with AsyncConexaClient(
                "127.0.0.1", port=server.port, scheme="http", timeout=5
            ) as client:
                assert await client.connect(check_ping=False) is True
                info = await client.get_gateway_info()
                assert info.smgw_id == "ETHE-TEST-0001"
                points = await client.get_preferred_usage_points()
                # The synthetic fixture uses a different meter for each point, so
                # both are independent meters and both preferred views are returned.
                assert [point.taf_number for point in points] == ["1", "7"]
                assert await client.get_meter_ids() == ["TESTMETER0001", "TESTMETER0002"]
                details = await client.get_usage_point_info(points[0].usage_point_id, "origin")
                assert details.channels("origin")[0].obis == "0100010800ff"
                readings = await client.get_readings(
                    points[0].usage_point_id,
                    "origin",
                    channels=["0100010800ff"],
                    last_reading=True,
                )
                assert readings[0].readings[0].value == "1234567"
                entries = await client.get_log(count=5)
                assert entries[0].message == "Beispiel-Logeintrag"
                assert await client.trigger_self_test() is True
                assert len(client.timings) == 8
                assert all(timing.http_roundtrips == 1 for timing in client.timings)
                assert all(timing.gateway_seconds > 0 for timing in client.timings)
                assert all(
                    timing.total_seconds >= timing.gateway_seconds for timing in client.timings
                )
                assert client.timing_summary.calls == 8

    asyncio.run(scenario())


def test_async_httpx_server_hostname_with_dns_only_certificate(tmp_path: Path) -> None:
    pin = tmp_path / "pin.pem"

    async def scenario() -> None:
        with GatewayServer(tls_responder, tls_cert=DNS_ONLY_CERT, tls_key=DNS_ONLY_KEY) as server:
            async with AsyncConexaClient(
                "127.0.0.1",
                port=server.port,
                cert_file=pin,
                timeout=5,
                server_hostname="localhost",
            ) as client:
                assert await client.connect(check_ping=False) is True
                info = await client.get_gateway_info()
                assert info.smgw_id == "ETHE-TEST-0001"
                assert pin.exists()

    asyncio.run(scenario())


def test_async_httpx_dns_only_certificate_auto_infers_server_hostname(
    tmp_path: Path,
) -> None:
    pin = tmp_path / "pin.pem"

    async def scenario() -> None:
        with GatewayServer(tls_responder, tls_cert=DNS_ONLY_CERT, tls_key=DNS_ONLY_KEY) as server:
            async with AsyncConexaClient(
                "127.0.0.1",
                port=server.port,
                cert_file=pin,
                timeout=5,
            ) as client:
                assert await client.connect(check_ping=False) is True
                assert client.server_hostname == "localhost"
                assert (await client.get_gateway_info()).smgw_id == "ETHE-TEST-0001"

    asyncio.run(scenario())


def test_async_first_connect_with_empty_tofu_directory_and_ip_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SMGW_THEBEN_CONEXA_STATE_DIR", str(tmp_path / "tofu"))

    async def scenario() -> None:
        with GatewayServer(tls_responder, tls_cert=DNS_ONLY_CERT, tls_key=DNS_ONLY_KEY) as server:
            async with AsyncConexaClient("127.0.0.1", port=server.port, timeout=5) as client:
                assert client.cert_file is not None
                assert not client.cert_file.exists()
                assert await client.connect(check_ping=False) is True
                assert client.cert_file.exists()
                assert client.server_hostname == "localhost"
                assert (await client.get_gateway_info()).smgw_id == "ETHE-TEST-0001"

    asyncio.run(scenario())


def test_async_httpx_multiple_san_requires_explicit_server_hostname(
    tmp_path: Path,
) -> None:
    pin = tmp_path / "pin.pem"

    async def scenario() -> None:
        with GatewayServer(tls_responder, tls_cert=MULTI_SAN_CERT, tls_key=MULTI_SAN_KEY) as server:
            async with AsyncConexaClient(
                "127.0.0.1",
                port=server.port,
                cert_file=pin,
                timeout=5,
            ) as client:
                with pytest.raises(ConexaNetworkError) as caught:
                    await client.connect(check_ping=False)
                assert "TLS verification failed" in str(caught.value)
                assert client.server_hostname is None

    asyncio.run(scenario())


def test_async_httpx_verify_ssl_false_allows_self_signed_certificate(
    tmp_path: Path,
) -> None:
    pin = tmp_path / "pin.pem"

    async def scenario() -> None:
        with GatewayServer(tls_responder, tls_cert=DNS_ONLY_CERT, tls_key=DNS_ONLY_KEY) as server:
            async with AsyncConexaClient(
                "127.0.0.1",
                port=server.port,
                cert_file=pin,
                timeout=5,
                verify_ssl=False,
            ) as client:
                assert await client.connect(check_ping=False) is True

    asyncio.run(scenario())


def test_async_invalid_json_maps_to_protocol_error() -> None:
    async def scenario() -> None:
        with GatewayServer(lambda record: (200, [], {})) as server:
            async with AsyncConexaClient(
                "127.0.0.1", port=server.port, scheme="http", timeout=5
            ) as client:
                await client.connect(check_ping=False, validate=False)
                with pytest.raises(ConexaProtocolError):
                    await client.get_gateway_info()

    asyncio.run(scenario())


def test_async_request_before_connect_requires_authentication() -> None:
    async def scenario() -> None:
        client = AsyncConexaClient("127.0.0.1", scheme="http")
        with pytest.raises(ConexaAuthenticationError, match="call connect"):
            await client._post_json("smgw-info")
        await client.aclose()

    asyncio.run(scenario())


def test_async_client_requires_async_context_and_aclose() -> None:
    client = AsyncConexaClient("127.0.0.1", scheme="http")

    with pytest.raises(TypeError, match="async with"), client:
        pass
    with pytest.raises(RuntimeError, match="await aclose"):
        client.close()


def test_async_clients_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONEXA_IP_ADDRESS", "gateway.example")
    monkeypatch.setenv("CONEXA_USERNAME1", "user-one")
    monkeypatch.setenv("CONEXA_PASSWORD1", "password-one")
    monkeypatch.setenv("CONEXA_USERNAME2", "user-two")
    monkeypatch.setenv("CONEXA_PASSWORD2", "password-two")

    clients = create_async_clients_from_env(load_env_file=False)

    assert [client.username for client in clients] == ["user-one", "user-two"]
    assert all(isinstance(client, AsyncConexaClient) for client in clients)
    assert all(isinstance(client, smgw_theben_conexa.ConexaClient) for client in clients)

    async def close_all() -> None:
        for client in clients:
            await client.aclose()

    asyncio.run(close_all())


def test_async_client_shares_request_validation_before_network() -> None:
    async def scenario() -> None:
        client = AsyncConexaClient("127.0.0.1", scheme="http")
        with pytest.raises(ValueError, match="exceeds 31 days"):
            await client.get_readings(
                "UP",
                "origin",
                fromtime="2026-01-01T00:00:00Z",
                totime="2026-03-01T00:00:00Z",
            )
        await client.aclose()

    asyncio.run(scenario())


def test_async_401_without_body_and_api_error_with_body() -> None:
    async def scenario() -> None:
        with GatewayServer(lambda record: (401, b"", {})) as server:
            async with AsyncConexaClient(
                "127.0.0.1", port=server.port, scheme="http", timeout=5
            ) as client:
                await client.connect(check_ping=False, validate=False)
                with pytest.raises(ConexaAuthenticationError) as caught:
                    await client.get_gateway_info()
                assert caught.value.status_code == 401
                assert caught.value.response_body == ""

        with GatewayServer(lambda record: (403, {"error": "denied"}, {})) as server:
            async with AsyncConexaClient(
                "127.0.0.1", port=server.port, scheme="http", timeout=5
            ) as client:
                await client.connect(check_ping=False, validate=False)
                with pytest.raises(ConexaAPIError) as caught:
                    await client.get_gateway_info()
                assert caught.value.status_code == 403
                assert "denied" in (caught.value.response_body or "")

    asyncio.run(scenario())


def test_async_invalid_json_bytes_maps_to_protocol_error() -> None:
    async def scenario() -> None:
        with GatewayServer(lambda record: (200, b"not-json", {})) as server:
            async with AsyncConexaClient(
                "127.0.0.1", port=server.port, scheme="http", timeout=5
            ) as client:
                await client.connect(check_ping=False, validate=False)
                with pytest.raises(ConexaProtocolError, match="not valid JSON"):
                    await client.get_gateway_info()

    asyncio.run(scenario())


def _mock_transport_client(exc: Exception) -> AsyncConexaClient:
    client = AsyncConexaClient("127.0.0.1", scheme="http")
    client._session_prepared = True
    client.is_connected = True

    def handler(request: httpx.Request) -> httpx.Response:
        raise exc

    client._httpx_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return client


def test_async_timeout_maps_to_network_error() -> None:
    async def scenario() -> None:
        client = _mock_transport_client(httpx.ReadTimeout("slow"))
        client.timeout = 5.0
        with pytest.raises(ConexaNetworkError, match="Timeout after 5 s"):
            await client._post_json("smgw-info")
        await client.aclose()

    asyncio.run(scenario())


def test_async_non_tls_connect_error_maps_to_network_error() -> None:
    async def scenario() -> None:
        client = _mock_transport_client(httpx.ConnectError("connection refused"))
        with pytest.raises(ConexaNetworkError, match="Network error while calling smgw-info"):
            await client._post_json("smgw-info")
        await client.aclose()

    asyncio.run(scenario())


def test_async_other_http_error_maps_to_network_error() -> None:
    async def scenario() -> None:
        client = _mock_transport_client(httpx.RemoteProtocolError("protocol broke"))
        with pytest.raises(ConexaNetworkError, match="Network error while calling readings"):
            await client._post_json("readings")
        await client.aclose()

    asyncio.run(scenario())


def test_async_ping_failure_warns_and_continues(caplog: pytest.LogCaptureFixture) -> None:
    async def scenario() -> None:
        client = AsyncConexaClient("127.0.0.1", scheme="http")
        client.check_connectivity = lambda timeout=3: (False, "no ping")  # type: ignore[method-assign]
        with caplog.at_level(logging.WARNING, logger="smgw_theben_conexa.async_client"):
            assert await client.connect(check_ping=True, validate=False) is True
        await client.aclose()

    asyncio.run(scenario())
    assert "Reachability check failed: no ping; trying anyway" in caplog.text


def test_async_reconnect_closes_previous_httpx_client() -> None:
    async def scenario() -> None:
        client = AsyncConexaClient("127.0.0.1", scheme="http")
        await client.connect(check_ping=False, validate=False)
        first = client._httpx_client
        assert first is not None
        await client.connect(check_ping=False, validate=False)
        assert first.is_closed
        assert client._httpx_client is not first
        await client.aclose()
        assert client._httpx_client is None

    asyncio.run(scenario())


def test_async_helpers_active_points_optional_database_and_repr() -> None:
    async def scenario() -> None:
        with GatewayServer(_gateway) as server:
            async with AsyncConexaClient(
                "127.0.0.1", port=server.port, scheme="http", timeout=5
            ) as client:
                await client.connect(check_ping=False)
                points = await client.get_active_usage_points()
                assert len(points) == 2
                info = await client.get_usage_point_info(points[0].usage_point_id)
                assert info.databases
                assert "AsyncConexaClient" in repr(client)

    asyncio.run(scenario())


def test_async_self_test_403_logs_rate_limit_hint(caplog: pytest.LogCaptureFixture) -> None:
    async def scenario() -> None:
        with GatewayServer(lambda record: (403, b"Forbidden", {})) as server:
            async with AsyncConexaClient(
                "127.0.0.1", port=server.port, scheme="http", timeout=5
            ) as client:
                await client.connect(check_ping=False, validate=False)
                with (
                    caplog.at_level(logging.WARNING, logger="smgw_theben_conexa.async_client"),
                    pytest.raises(ConexaAPIError),
                ):
                    await client.trigger_self_test()

    asyncio.run(scenario())
    assert "10 minutes" in caplog.text


def test_async_env_helpers_classic_and_no_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in (
        "CONEXA_USERNAME1",
        "CONEXA_PASSWORD1",
        "CONEXA_USERNAME2",
        "CONEXA_PASSWORD2",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CONEXA_IP_ADDRESS", "gateway.example")
    monkeypatch.setenv("CONEXA_USERNAME", "classic-user")
    monkeypatch.setenv("CONEXA_PASSWORD", "classic-password")

    classic = create_async_clients_from_env(load_env_file=False)
    assert len(classic) == 1
    assert classic[0].username == "classic-user"

    monkeypatch.delenv("CONEXA_USERNAME")
    monkeypatch.delenv("CONEXA_PASSWORD")
    anonymous = create_async_clients_from_env(load_env_file=False)
    assert len(anonymous) == 1
    assert anonymous[0].username is None

    async def close_all() -> None:
        for client in [*classic, *anonymous]:
            await client.aclose()

    asyncio.run(close_all())
