"""End-to-end Digest authentication test with two advertised algorithms."""

from __future__ import annotations

import hashlib
import re
from typing import Any

import pytest
from requests.utils import parse_dict_header

from smgw_theben_conexa import ConexaAuthenticationError, ConexaClient
from tests.factories import smgw_info_payload
from tests.servers import GatewayServer

REALM = "conexa-TEST"
NONCE = "test-nonce-123"
OPAQUE = "test-opaque"
USERNAME = "digest-user"
PASSWORD = "digest-password"


def _md5(value: str) -> str:
    return hashlib.md5(value.encode("utf-8"), usedforsecurity=False).hexdigest()


def _challenge_headers() -> list[tuple[str, str]]:
    # MD5 first, SHA-256 second: a DigestAuth that simply takes the last
    # advertised algorithm would use SHA-256 and fail the server check.
    return [
        (
            "WWW-Authenticate",
            f'Digest realm="{REALM}", qop="auth", algorithm=MD5, '
            f'nonce="{NONCE}", opaque="{OPAQUE}"',
        ),
        (
            "WWW-Authenticate",
            f'Digest realm="{REALM}", qop="auth", algorithm=SHA-256, '
            f'nonce="{NONCE}", opaque="{OPAQUE}"',
        ),
    ]


class DigestGateway:
    def __init__(self, *, password: str = PASSWORD) -> None:
        self.password = password
        self.rejected: list[str] = []

    def __call__(self, record: dict[str, Any]) -> tuple[int, Any, Any]:
        authorization = record["headers"].get("authorization")
        if not authorization:
            return 401, "Unauthorized", _challenge_headers()
        if not authorization.startswith("Digest "):
            self.rejected.append("not a Digest header")
            return 401, "Unauthorized", _challenge_headers()

        parts = parse_dict_header(authorization[len("Digest ") :])
        expected_uri = record["path"]
        checks = [
            parts.get("username") == USERNAME,
            parts.get("realm") == REALM,
            parts.get("nonce") == NONCE,
            parts.get("uri") == expected_uri,
            parts.get("qop") == "auth",
            parts.get("opaque") == OPAQUE,
            bool(re.fullmatch(r"[0-9a-f]{32}", parts.get("response", ""))),
        ]
        if not all(checks):
            self.rejected.append(f"bad digest fields: {parts}")
            return 401, "Unauthorized", _challenge_headers()

        ha1 = _md5(f"{USERNAME}:{REALM}:{self.password}")
        ha2 = _md5(f"POST:{expected_uri}")
        expected = _md5(f"{ha1}:{NONCE}:{parts['nc']}:{parts['cnonce']}:auth:{ha2}")
        if parts["response"] != expected:
            self.rejected.append("response hash mismatch")
            return 401, "Unauthorized", _challenge_headers()
        return 200, smgw_info_payload(), {}


def test_real_http_digest_with_sha256_advertised_but_md5_expected() -> None:
    gateway = DigestGateway()
    with (
        GatewayServer(gateway) as server,
        ConexaClient(
            "127.0.0.1",
            port=server.port,
            scheme="http",
            username=USERNAME,
            password=PASSWORD,
            timeout=5,
        ) as client,
    ):
        assert client.connect(check_ping=False) is True
        assert client.gateway_info is not None
        assert client.gateway_info.smgw_id == "ETHE-TEST-0001"

    assert gateway.rejected == []
    assert len(server.requests) == 2
    assert "authorization" not in server.requests[0]["headers"]
    auth_header = server.requests[1]["headers"]["authorization"]
    assert auth_header.startswith("Digest ")
    parsed = parse_dict_header(auth_header[len("Digest ") :])
    assert parsed["algorithm"] == "MD5"
    assert len(parsed["response"]) == 32


def test_real_http_digest_with_wrong_password_is_authentication_error() -> None:
    gateway = DigestGateway()
    with (
        GatewayServer(gateway) as server,
        ConexaClient(
            "127.0.0.1",
            port=server.port,
            scheme="http",
            username=USERNAME,
            password="wrong-password",
            timeout=5,
        ) as client,
        pytest.raises(ConexaAuthenticationError) as caught,
    ):
        client.connect(check_ping=False)

    assert caught.value.status_code == 401
    assert gateway.rejected
    assert len(server.requests) == 2
    assert client.is_connected is False
