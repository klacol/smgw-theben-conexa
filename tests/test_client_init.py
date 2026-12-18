"""Constructor, configuration and TLS-context tests."""

from __future__ import annotations

import logging
import ssl
from pathlib import Path

import pytest

from smgw_theben_conexa import __version__
from smgw_theben_conexa import client as client_module
from smgw_theben_conexa._transport import TLSAdapter
from smgw_theben_conexa.auth import ThebenDigestAuth
from smgw_theben_conexa.client import ConexaClient


def test_defaults() -> None:
    client = ConexaClient("gateway.example")

    assert client.port == 443
    assert client.scheme == "https"
    assert client.protocol == "https"
    assert client.base_url == "https://gateway.example:443"
    assert client.api_path == "/smgw/m2m/"
    assert client.verify_ssl is True
    assert client.timeout == 30.0
    assert client.is_connected is False
    assert client.user_id is None
    assert client.cert_file is not None
    assert client.cert_file.name == "gateway.example_public_cert.pem"
    assert client.cert_file.parent.name in {"smgw-theben-conexa", ".smgw-theben-conexa"}


def test_state_directory_can_be_overridden(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("SMGW_THEBEN_CONEXA_STATE_DIR", str(tmp_path))

    client = ConexaClient("gateway.example")

    assert client.cert_file == tmp_path / "gateway.example_public_cert.pem"


def test_unwritable_state_directory_uses_writable_fallback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    blocked = tmp_path / "blocked"
    blocked.write_text("a file where a directory is expected", encoding="ascii")
    fallback = tmp_path / "fallback"
    monkeypatch.setattr(
        client_module,
        "_state_dir_candidates",
        lambda: [blocked, fallback],
    )

    assert client_module._default_state_dir() == fallback
    assert fallback.is_dir()


def test_explicit_certificate_path_is_preserved(tmp_path: Path) -> None:
    cert = tmp_path / "custom.pem"

    client = ConexaClient("gateway.example", cert_file=str(cert))

    assert client.cert_file == cert


def test_http_has_no_certificate_path() -> None:
    client = ConexaClient("gateway.example", scheme="http")

    assert client.base_url == "http://gateway.example:443"
    assert client.cert_file is None


def test_ipv6_host_is_bracketed_in_url() -> None:
    client = ConexaClient("::1", port=8443)

    assert client.base_url == "https://[::1]:8443"
    assert client.cert_file is not None
    assert client.cert_file.name == "__1_public_cert.pem"


def test_host_is_stripped() -> None:
    client = ConexaClient("  gateway.example  ")

    assert client.ip_address == "gateway.example"
    assert client.base_url == "https://gateway.example:443"


@pytest.mark.parametrize("host", ["", "   ", None, 123])
def test_invalid_host_is_rejected(host: object) -> None:
    with pytest.raises(ValueError, match="ip_address"):
        ConexaClient(host)  # type: ignore[arg-type]


@pytest.mark.parametrize("port", [0, -1, 65536, True, "443"])
def test_invalid_port_is_rejected(port: object) -> None:
    with pytest.raises(ValueError, match="port"):
        ConexaClient("gateway.example", port=port)  # type: ignore[arg-type]


@pytest.mark.parametrize("timeout", [0, -1, -0.1, True, False])
def test_invalid_timeout_is_rejected(timeout: object) -> None:
    with pytest.raises(ValueError, match="timeout"):
        ConexaClient("gateway.example", timeout=timeout)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("username", "password"),
    [(None, "secret"), ("user", None), ("user", ""), ("", "secret")],
)
def test_username_and_password_must_be_provided_together(
    username: str | None, password: str | None
) -> None:
    with pytest.raises(ValueError, match="username and password"):
        ConexaClient("gateway.example", username=username, password=password)


def test_credentials_configure_md5_digest_auth() -> None:
    client = ConexaClient("gateway.example", username="user", password="secret")

    assert isinstance(client.session.auth, ThebenDigestAuth)
    assert client.session.auth.username == "user"
    assert client.session.auth.password == "secret"


def test_no_credentials_means_no_session_auth() -> None:
    assert ConexaClient("gateway.example").session.auth is None


@pytest.mark.parametrize("scheme", ["ftp", "", "HTTPX", " https "])
def test_invalid_scheme_is_rejected(scheme: str) -> None:
    expected = "scheme must be" if scheme.strip().lower() not in {"https", "http"} else ""
    if not expected:
        assert ConexaClient("gateway.example", scheme=scheme).scheme == "https"
    else:
        with pytest.raises(ValueError, match="scheme"):
            ConexaClient("gateway.example", scheme=scheme)


def test_scheme_is_normalized() -> None:
    client = ConexaClient("gateway.example", scheme=" HTTPS ")

    assert client.scheme == "https"
    assert client.base_url.startswith("https://")


@pytest.mark.parametrize("api_path", ["smgw/m2m/", "", "https://gw/smgw"])
def test_api_path_must_be_absolute_path(api_path: str) -> None:
    with pytest.raises(ValueError, match="api_path"):
        ConexaClient("gateway.example", api_path=api_path)


def test_custom_api_path_is_kept() -> None:
    path = "/smgw/m2m/TEST.taf1.sm/json"

    assert ConexaClient("gateway.example", api_path=path).api_path == path


@pytest.mark.parametrize("verify", [True, False])
def test_tls_adapter_gets_expected_ssl_context(verify: bool) -> None:
    client = ConexaClient("gateway.example", verify_ssl=verify)
    adapter = client.session.get_adapter("https://gateway.example")

    assert isinstance(adapter, TLSAdapter)
    context = adapter._ssl_context
    assert context.minimum_version == ssl.TLSVersion.TLSv1_2
    assert context.check_hostname is verify
    assert context.verify_mode == (ssl.CERT_REQUIRED if verify else ssl.CERT_NONE)


def test_http_can_be_selected_explicitly_and_warns(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="smgw_theben_conexa.client"):
        client = ConexaClient("gateway.example", scheme="http")

    assert client.base_url.startswith("http://")
    assert "TLS verification has no effect" in caplog.text


def test_session_headers_and_redirect_limit() -> None:
    client = ConexaClient("gateway.example")

    assert client.session.headers["Accept"] == "application/json"
    assert client.session.headers["User-Agent"] == f"smgw-theben-conexa/{__version__}"
    assert client.session.max_redirects == 5


def test_repr_does_not_leak_password() -> None:
    client = ConexaClient("gateway.example", username="user", password="top-secret")

    assert "top-secret" not in repr(client)
    assert "gateway.example" in repr(client)
    assert "connected=False" in repr(client)


def test_timeout_accepts_float_and_is_stored_as_float() -> None:
    assert ConexaClient("gateway.example", timeout=2).timeout == 2.0


def test_server_hostname_is_stored_and_trimmed() -> None:
    client = ConexaClient(
        "192.0.2.10",
        server_hostname="  ethe0300186023.sm  ",
    )

    assert client.server_hostname == "ethe0300186023.sm"
    adapter = client.session.get_adapter("https://192.0.2.10")
    assert adapter._server_hostname == "ethe0300186023.sm"
    assert adapter.poolmanager.connection_pool_kw["server_hostname"] == "ethe0300186023.sm"
    assert adapter.poolmanager.connection_pool_kw["assert_hostname"] == "ethe0300186023.sm"


def test_empty_server_hostname_is_rejected() -> None:
    with pytest.raises(ValueError, match="server_hostname"):
        ConexaClient("gateway.example", server_hostname="   ")


def test_server_hostname_defaults_to_none() -> None:
    client = ConexaClient("gateway.example")

    assert client.server_hostname is None
    adapter = client.session.get_adapter("https://gateway.example")
    assert "server_hostname" not in adapter.poolmanager.connection_pool_kw
