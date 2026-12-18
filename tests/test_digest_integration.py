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


def _challenge_headers(*, md5_first: bool = True) -> list[tuple[str, str]]:
    md5 = (
        "WWW-Authenticate",
        f'Digest realm="{REALM}", qop="auth", algorithm=MD5, nonce="{NONCE}", opaque="{OPAQUE}"',
    )
    sha256 = (
        "WWW-Authenticate",
        f'Digest realm="{REALM}", qop="auth", algorithm=SHA-256, '
        f'nonce="{NONCE}", opaque="{OPAQUE}"',
    )
    # The real gateway sends SHA-256 first and MD5 second. The reversed order
    # is the stronger regression test: without forcing MD5, requests picks
    # the final (SHA-256) challenge and the server rejects the answer.
    return [md5, sha256] if md5_first else [sha256, md5]


class DigestGateway:
    def __init__(self, *, password: str = PASSWORD, md5_first: bool = True) -> None:
        self.password = password
        self.md5_first = md5_first
        self.rejected: list[str] = []

    def _challenge(self) -> list[tuple[str, str]]:
        return _challenge_headers(md5_first=self.md5_first)

    def __call__(self, record: dict[str, Any]) -> tuple[int, Any, Any]:
        authorization = record["headers"].get("authorization")
        if not authorization:
            return 401, "Unauthorized", self._challenge()
        if not authorization.startswith("Digest "):
            self.rejected.append("not a Digest header")
            return 401, "Unauthorized", self._challenge()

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
            return 401, "Unauthorized", self._challenge()

        ha1 = _md5(f"{USERNAME}:{REALM}:{self.password}")
        ha2 = _md5(f"POST:{expected_uri}")
        expected = _md5(f"{ha1}:{NONCE}:{parts['nc']}:{parts['cnonce']}:auth:{ha2}")
        if parts["response"] != expected:
            self.rejected.append("response hash mismatch")
            return 401, "Unauthorized", self._challenge()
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


def test_real_gateway_challenge_order_sha256_then_md5_still_uses_md5() -> None:
    gateway = DigestGateway(md5_first=False)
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

    assert gateway.rejected == []
    assert len(server.requests) == 2
    auth_header = server.requests[1]["headers"]["authorization"]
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
