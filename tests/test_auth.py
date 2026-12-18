"""Tests for the CONEXA-specific MD5 Digest authentication."""

from __future__ import annotations

import hashlib

import pytest
from requests.utils import parse_dict_header

from smgw_theben_conexa.auth import ThebenDigestAuth


def _auth_with_challenge(**overrides: str) -> ThebenDigestAuth:
    challenge = {
        "realm": "conexa-TEST",
        "nonce": "fixed-nonce",
        "qop": "auth",
        "algorithm": "SHA-256",
        "opaque": "fixed-opaque",
    }
    challenge.update(overrides)
    auth = ThebenDigestAuth("test-user", "test-password")
    auth.init_per_thread_state()
    auth._thread_local.chal = challenge
    return auth


def _header_parts(header: str | None) -> dict[str, str]:
    assert header is not None
    assert header.startswith("Digest ")
    return parse_dict_header(header[len("Digest ") :])


def test_sha256_challenge_is_forced_to_md5() -> None:
    header = _auth_with_challenge(algorithm="SHA-256").build_digest_header(
        "POST", "https://gw.example/smgw/m2m/TEST.sm/json"
    )

    parts = _header_parts(header)
    assert parts["algorithm"] == "MD5"
    assert len(parts["response"]) == 32
    int(parts["response"], 16)


@pytest.mark.parametrize("algorithm", ["SHA-256", "SHA-256-sess", "SHA-512", "SHA", "unknown"])
def test_any_advertised_algorithm_results_in_md5(algorithm: str) -> None:
    header = _auth_with_challenge(algorithm=algorithm).build_digest_header(
        "POST", "https://gw.example/smgw/m2m/"
    )

    assert _header_parts(header)["algorithm"] == "MD5"


def test_missing_algorithm_is_set_to_md5() -> None:
    auth = _auth_with_challenge()
    del auth._thread_local.chal["algorithm"]

    parts = _header_parts(auth.build_digest_header("POST", "https://gw.example/smgw/m2m/"))

    assert parts["algorithm"] == "MD5"
    assert len(parts["response"]) == 32


def test_qop_auth_header_fields_and_md5_formula() -> None:
    header = _auth_with_challenge().build_digest_header(
        "POST", "https://gw.example/smgw/m2m/TEST.sm/json?x=1"
    )
    parts = _header_parts(header)

    assert parts["qop"] == "auth"
    assert parts["nc"] == "00000001"
    assert parts["cnonce"]
    assert parts["opaque"] == "fixed-opaque"
    assert parts["uri"] == "/smgw/m2m/TEST.sm/json?x=1"

    def md5(value: str) -> str:
        return hashlib.md5(value.encode(), usedforsecurity=False).hexdigest()

    ha1 = md5("test-user:conexa-TEST:test-password")
    ha2 = md5("POST:/smgw/m2m/TEST.sm/json?x=1")
    expected = md5(f"{ha1}:fixed-nonce:{parts['nc']}:{parts['cnonce']}:auth:{ha2}")
    assert parts["response"] == expected


def test_header_without_qop() -> None:
    auth = _auth_with_challenge()
    del auth._thread_local.chal["qop"]

    parts = _header_parts(auth.build_digest_header("POST", "https://gw.example/smgw/m2m/"))

    assert "qop" not in parts
    assert "nc" not in parts
    assert "cnonce" not in parts
    assert len(parts["response"]) == 32


def test_repeated_builds_keep_forcing_md5() -> None:
    auth = _auth_with_challenge(algorithm="SHA-256")

    first = _header_parts(auth.build_digest_header("POST", "https://gw.example/a"))
    second = _header_parts(auth.build_digest_header("POST", "https://gw.example/b"))

    assert first["algorithm"] == second["algorithm"] == "MD5"
    assert first["uri"] == "/a"
    assert second["uri"] == "/b"


def test_challenge_algorithm_is_replaced_in_thread_state() -> None:
    auth = _auth_with_challenge(algorithm="SHA-256")

    auth.build_digest_header("POST", "https://gw.example/")

    assert auth._thread_local.chal["algorithm"] == "MD5"
