"""Real HTTPS, TLS verification and TOFU pinning against local test servers."""

from __future__ import annotations

import hashlib
import ssl
from pathlib import Path
from typing import Any

import pytest

from smgw_theben_conexa import ConexaClient, ConexaNetworkError, ConexaProtocolError
from tests.factories import smgw_info_payload
from tests.servers import GatewayServer

CERT_DIR = Path(__file__).parent / "certs"
SERVER_CERT = str(CERT_DIR / "server.pem")
SERVER_KEY = str(CERT_DIR / "server.key")
WRONG_CERT = CERT_DIR / "wrong.pem"
DNS_ONLY_CERT = str(CERT_DIR / "dns-only.pem")
DNS_ONLY_KEY = str(CERT_DIR / "dns-only.key")
MULTI_SAN_CERT = str(CERT_DIR / "multi-san.pem")
MULTI_SAN_KEY = str(CERT_DIR / "multi-san.key")


def _responder(record: dict[str, Any]) -> tuple[int, Any, Any]:
    if (record["json"] or {}).get("method") == "smgw-info":
        return 200, smgw_info_payload(), {}
    return 400, {"error": "unexpected method"}, {}


def _https_server() -> GatewayServer:
    return GatewayServer(_responder, tls_cert=SERVER_CERT, tls_key=SERVER_KEY)


def _https_server_with_dns_only_certificate() -> GatewayServer:
    return GatewayServer(_responder, tls_cert=DNS_ONLY_CERT, tls_key=DNS_ONLY_KEY)


def _https_server_with_multi_san_certificate() -> GatewayServer:
    return GatewayServer(_responder, tls_cert=MULTI_SAN_CERT, tls_key=MULTI_SAN_KEY)


def test_https_tofu_download_pin_and_validated_request(tmp_path: Path) -> None:
    pin = tmp_path / "gateway-pin.pem"
    with (
        _https_server() as server,
        ConexaClient(
            "127.0.0.1",
            port=server.port,
            cert_file=pin,
            timeout=5,
        ) as client,
    ):
        assert client.connect(check_ping=False) is True
        assert client.gateway_info is not None
        assert client.gateway_info.firmware_info.version == "v3.87.0-cc"
        assert pin.exists()
        assert pin.read_text(encoding="ascii").startswith("-----BEGIN CERTIFICATE-----")
        assert not pin.with_name(pin.name + ".tmp").exists()
        fingerprint = client.certificate_fingerprint()
        assert fingerprint is not None
        assert fingerprint.startswith("sha256:")
        assert len(fingerprint) == len("sha256:") + 64
        assert len(server.requests) == 1
        assert server.requests[0]["json"] == {"method": "smgw-info"}


def test_existing_pin_is_reused_without_download(tmp_path: Path, monkeypatch) -> None:
    pin = tmp_path / "gateway-pin.pem"
    with _https_server() as server:
        client = ConexaClient("127.0.0.1", port=server.port, cert_file=pin, timeout=5)
        with client:
            assert client.connect(check_ping=False) is True
            import socket

            def must_not_connect(*args, **kwargs):
                raise AssertionError("download_certificate must not connect with an existing pin")

            with monkeypatch.context() as scoped:
                scoped.setattr(socket, "create_connection", must_not_connect)
                client.download_certificate()
            # The session still works using the existing pin.
            assert client.get_gateway_info().smgw_id == "ETHE-TEST-0001"


def test_changed_certificate_fails_against_wrong_pin_then_force_recovers(
    tmp_path: Path,
) -> None:
    pin = tmp_path / "gateway-pin.pem"
    pin.write_text(WRONG_CERT.read_text(encoding="ascii"), encoding="ascii")
    with _https_server() as server:
        client = ConexaClient("127.0.0.1", port=server.port, cert_file=pin, timeout=5)
        with client:
            with pytest.raises(ConexaNetworkError) as caught:
                client.connect(check_ping=False)
            assert "TLS verification failed" in str(caught.value)
            assert "pinned certificate" in str(caught.value)
            assert client.is_connected is False
            assert client.certificate_fingerprint() == (
                "sha256:"
                + hashlib.sha256(
                    ssl.PEM_cert_to_DER_cert(WRONG_CERT.read_text(encoding="ascii"))
                ).hexdigest()
            )

            client.download_certificate(force=True)
            assert client.certificate_fingerprint() != (
                "sha256:"
                + hashlib.sha256(
                    ssl.PEM_cert_to_DER_cert(WRONG_CERT.read_text(encoding="ascii"))
                ).hexdigest()
            )
            assert client.connect(check_ping=False) is True
            assert server.requests[-1]["json"] == {"method": "smgw-info"}


def test_verify_ssl_false_allows_self_signed_connection(tmp_path: Path) -> None:
    pin = tmp_path / "gateway-pin.pem"
    with (
        _https_server() as server,
        ConexaClient(
            "127.0.0.1",
            port=server.port,
            cert_file=pin,
            verify_ssl=False,
            timeout=5,
        ) as client,
    ):
        assert client.connect(check_ping=False) is True
        assert pin.exists()


def test_server_hostname_verifies_dns_name_when_connecting_via_ip(tmp_path: Path) -> None:
    pin = tmp_path / "gateway-pin.pem"
    with (
        _https_server_with_dns_only_certificate() as server,
        ConexaClient(
            "127.0.0.1",
            port=server.port,
            cert_file=pin,
            timeout=5,
            server_hostname="localhost",
        ) as client,
    ):
        assert client.connect(check_ping=False) is True
        assert client.server_hostname == "localhost"
        assert client.get_gateway_info().smgw_id == "ETHE-TEST-0001"


def test_dns_only_certificate_auto_infers_unique_server_hostname(tmp_path: Path) -> None:
    pin = tmp_path / "gateway-pin.pem"
    with (
        _https_server_with_dns_only_certificate() as server,
        ConexaClient(
            "127.0.0.1",
            port=server.port,
            cert_file=pin,
            timeout=5,
        ) as client,
    ):
        assert client.connect(check_ping=False) is True
        assert client.server_hostname == "localhost"
        assert client.get_gateway_info().smgw_id == "ETHE-TEST-0001"


def test_first_connect_with_empty_tofu_directory_and_ip_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SMGW_THEBEN_CONEXA_STATE_DIR", str(tmp_path / "tofu"))
    with (
        _https_server_with_dns_only_certificate() as server,
        ConexaClient(
            "127.0.0.1",
            port=server.port,
            timeout=5,
        ) as client,
    ):
        assert client.cert_file is not None
        assert client.cert_file.parent == tmp_path / "tofu"
        assert not client.cert_file.exists()
        assert client.server_hostname is None

        assert client.connect(check_ping=False) is True
        assert client.cert_file.exists()
        assert client.server_hostname == "localhost"
        assert client.get_gateway_info().smgw_id == "ETHE-TEST-0001"


def test_multiple_dns_sans_require_explicit_server_hostname(tmp_path: Path) -> None:
    pin = tmp_path / "gateway-pin.pem"
    with (
        _https_server_with_multi_san_certificate() as server,
        ConexaClient(
            "127.0.0.1",
            port=server.port,
            cert_file=pin,
            timeout=5,
        ) as client,
        pytest.raises(ConexaNetworkError) as caught,
    ):
        client.connect(check_ping=False)

    assert "TLS verification failed" in str(caught.value)
    assert "server_hostname" in str(caught.value)
    assert client.server_hostname is None
    assert client.is_connected is False

    with (
        _https_server_with_multi_san_certificate() as server,
        ConexaClient(
            "127.0.0.1",
            port=server.port,
            cert_file=pin,
            timeout=5,
            server_hostname="localhost",
        ) as client,
    ):
        assert client.connect(check_ping=False) is True


def test_certificate_san_parser_returns_dns_names_and_tolerates_bad_files(
    tmp_path: Path,
) -> None:
    from smgw_theben_conexa.client import _certificate_dns_sans, _is_ip_address

    assert _certificate_dns_sans(CERT_DIR / "server.pem") == ["localhost"]
    assert _certificate_dns_sans(CERT_DIR / "multi-san.pem") == [
        "localhost",
        "alt.localhost",
    ]
    broken = tmp_path / "broken.pem"
    broken.write_text("not a certificate", encoding="ascii")
    assert _certificate_dns_sans(broken) == []
    assert _is_ip_address("192.0.2.1") is True
    assert _is_ip_address("::1") is True
    assert _is_ip_address("gateway.example") is False


def test_certificate_fingerprint_none_without_pin(tmp_path: Path) -> None:
    client = ConexaClient("127.0.0.1", cert_file=tmp_path / "missing.pem")
    assert client.certificate_fingerprint() is None


def test_invalid_pinned_certificate_raises_protocol_error(tmp_path: Path) -> None:
    pin = tmp_path / "broken.pem"
    pin.write_text("not a certificate", encoding="ascii")
    client = ConexaClient("127.0.0.1", cert_file=pin)

    with pytest.raises(ConexaProtocolError, match="pinned certificate"):
        client.certificate_fingerprint()


def test_download_certificate_connection_error_is_network_error(
    tmp_path: Path, monkeypatch
) -> None:
    import socket

    client = ConexaClient("127.0.0.1", cert_file=tmp_path / "pin.pem", timeout=5)

    def fail(*args, **kwargs):
        raise OSError("refused")

    monkeypatch.setattr(socket, "create_connection", fail)
    with pytest.raises(ConexaNetworkError, match="download gateway certificate"):
        client.download_certificate()
    assert not (tmp_path / "pin.pem").exists()


def test_download_certificate_over_http_is_noop() -> None:
    client = ConexaClient("127.0.0.1", scheme="http")
    client.download_certificate()
    assert client.cert_file is None
