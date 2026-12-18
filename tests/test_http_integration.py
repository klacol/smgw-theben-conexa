"""End-to-end HTTP tests against a local gateway double (no external network)."""

from __future__ import annotations

from typing import Any

import pytest

from smgw_theben_conexa import ConexaAPIError, ConexaClient, DatabaseType
from tests.factories import (
    log_payload,
    readings_payload,
    self_test_payload,
    smgw_info_payload,
    usage_point_info_payload,
    user_info_payload,
)
from tests.servers import GatewayServer


def _gateway(record: dict[str, Any]) -> tuple[int, Any, Any]:
    method = (record["json"] or {}).get("method")
    payloads = {
        "smgw-info": smgw_info_payload(),
        "user-info": user_info_payload(),
        "usage-point-info": usage_point_info_payload(),
        "readings": readings_payload(),
        "log": log_payload(),
        "self-test": self_test_payload(),
    }
    if method in payloads:
        return 200, payloads[method], {}
    return 400, {"error": "unknown method"}, {}


def test_full_plain_http_flow_without_authentication() -> None:
    with (
        GatewayServer(_gateway) as server,
        ConexaClient("127.0.0.1", port=server.port, scheme="http", timeout=5) as client,
    ):
        assert client.connect(check_ping=False) is True

        info = client.get_gateway_info()
        assert info.smgw_id == "ETHE-TEST-0001"
        assert info.firmware_info.version == "v3.87.0-cc"

        active = client.get_active_usage_points()
        assert [point.taf_number for point in active] == ["7", "1"]

        details = client.get_usage_point_info(active[0].usage_point_id, DatabaseType.ORIGIN)
        assert details.databases[0]["channels"][0]["obis"] == "0100010800ff"

        readings = client.get_readings(
            active[0].usage_point_id,
            DatabaseType.ORIGIN,
            channels=["0100010800ff"],
            last_reading=True,
        )
        assert readings[0].readings[0].value == "1234567"

        entries = client.get_log(count=5)
        assert entries[0].message == "Beispiel-Logeintrag"
        assert client.trigger_self_test() is True

    methods = [request["json"]["method"] for request in server.requests]
    assert methods == [
        "smgw-info",  # connect(validate=True)
        "smgw-info",
        "user-info",
        "usage-point-info",
        "readings",
        "log",
        "self-test",
    ]
    for request in server.requests:
        assert request["path"] == "/smgw/m2m/"
        assert request["headers"]["content-type"].startswith("application/json")
        assert request["headers"]["user-agent"].startswith("smgw-theben-conexa/")
    readings_body = next(
        request["json"] for request in server.requests if request["json"]["method"] == "readings"
    )
    assert readings_body["channels"] == [{"obis": "0100010800ff"}]
    assert readings_body["last-reading"] is True


def test_307_redirect_to_user_specific_path_keeps_post_body() -> None:
    target = "/smgw/m2m/test-user.sm/json"

    def responder(record: dict[str, Any]) -> tuple[int, Any, Any]:
        if record["path"] == "/smgw/m2m/":
            return 307, b"", [("Location", target)]
        if record["path"] == target:
            return 200, smgw_info_payload(), {}
        return 404, {"error": "not found"}, {}

    with (
        GatewayServer(responder) as server,
        ConexaClient("127.0.0.1", port=server.port, scheme="http", timeout=5) as client,
    ):
        assert client.connect(check_ping=False) is True
        assert client.gateway_info is not None

    assert [request["path"] for request in server.requests] == ["/smgw/m2m/", target]
    assert server.requests[0]["json"] == {"method": "smgw-info"}
    assert server.requests[1]["json"] == {"method": "smgw-info"}
    assert server.requests[1]["raw"] == server.requests[0]["raw"]
    assert "authorization" not in server.requests[0]["headers"]


def test_resolved_redirect_url_is_reused_for_later_calls() -> None:
    target = "/smgw/m2m/test-user.sm/json"

    def responder(record: dict[str, Any]) -> tuple[int, Any, Any]:
        if record["path"] == "/smgw/m2m/":
            return 307, b"", [("Location", target)]
        if record["path"] == target:
            return _gateway(record)
        return 404, {"error": "not found"}, {}

    with (
        GatewayServer(responder) as server,
        ConexaClient("127.0.0.1", port=server.port, scheme="http", timeout=5) as client,
    ):
        assert client.connect(check_ping=False) is True
        assert client.get_gateway_info().smgw_id == "ETHE-TEST-0001"
        assert client.get_user_info()[0].usage_point_id == "TEST.taf1.sm"

    assert [request["path"] for request in server.requests] == [
        "/smgw/m2m/",
        target,
        target,
        target,
    ]
    assert [request["json"]["method"] for request in server.requests] == [
        "smgw-info",
        "smgw-info",
        "smgw-info",
        "user-info",
    ]
    assert [
        (timing.method, timing.http_roundtrips, timing.status) for timing in client.timings
    ] == [
        ("smgw-info", 2, 200),
        ("smgw-info", 1, 200),
        ("user-info", 1, 200),
    ]
    assert all(timing.gateway_seconds > 0 for timing in client.timings)
    assert all(timing.total_seconds >= timing.gateway_seconds for timing in client.timings)
    assert client._resolved_api_url is None  # close() resets the cache


def test_direct_api_path_avoids_redirect() -> None:
    target = "/smgw/m2m/test-user.sm/json"
    seen: list[str] = []

    def responder(record: dict[str, Any]) -> tuple[int, Any, Any]:
        seen.append(record["path"])
        return 200, smgw_info_payload(), {}

    with GatewayServer(responder) as server:
        client = ConexaClient(
            "127.0.0.1",
            port=server.port,
            scheme="http",
            timeout=5,
            api_path=target,
        )
        with client:
            assert client.connect(check_ping=False) is True

    assert seen == [target]


def test_api_error_from_real_http_response_is_mapped() -> None:
    def responder(record: dict[str, Any]) -> tuple[int, Any, Any]:
        return 403, {"error": "self-test denied"}, {}

    with GatewayServer(responder) as server:
        client = ConexaClient("127.0.0.1", port=server.port, scheme="http", timeout=5)
        with client:
            client.connect(check_ping=False, validate=False)
            with pytest.raises(ConexaAPIError) as caught:
                client.get_gateway_info()
            assert caught.value.status_code == 403
            assert "self-test denied" in (caught.value.response_body or "")
