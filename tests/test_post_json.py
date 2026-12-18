"""Tests for the request/response transport in ConexaClient._post_json."""

from __future__ import annotations

import pytest
import requests

from smgw_theben_conexa import (
    ConexaAPIError,
    ConexaAuthenticationError,
    ConexaNetworkError,
    ConexaProtocolError,
)
from smgw_theben_conexa.client import ConexaClient, _response_excerpt


def _wire(
    client: ConexaClient,
    fake_session: type,
    response: object,
) -> object:
    session = fake_session(response)
    client.session = session
    return session


def test_request_before_connect_is_rejected() -> None:
    client = ConexaClient("gateway.example", scheme="http")

    with pytest.raises(ConexaAuthenticationError, match="call connect"):
        client._post_json("smgw-info")


def test_success_returns_decoded_object_and_sends_payload(
    prepared_client: ConexaClient, fake_session: type, fake_response: type
) -> None:
    payload = {"method": "smgw-info", "value": 1}
    session = _wire(prepared_client, fake_session, fake_response(payload=payload))

    result = prepared_client._post_json("smgw-info", {"value": 1})

    assert result is payload
    assert len(session.calls) == 1
    call = session.calls[0]
    assert call.url == f"{prepared_client.base_url}{prepared_client.api_path}"
    assert call.json == {"method": "smgw-info", "value": 1}
    assert call.timeout == 5.0


def test_params_are_optional_and_do_not_mutate_input(
    prepared_client: ConexaClient, fake_session: type, fake_response: type
) -> None:
    params = {"usage-point-id": "TEST.sm"}
    original = dict(params)
    session = _wire(prepared_client, fake_session, fake_response(payload={"ok": True}))

    prepared_client._post_json("readings", params)

    assert session.calls[0].json == {"method": "readings", "usage-point-id": "TEST.sm"}
    assert params == original


def test_custom_api_path_and_base_url_are_used(
    prepared_client: ConexaClient, fake_session: type, fake_response: type
) -> None:
    prepared_client.api_path = "/smgw/m2m/TEST.taf1.sm/json"
    session = _wire(prepared_client, fake_session, fake_response(payload={"ok": True}))

    prepared_client._post_json("smgw-info")

    assert session.calls[0].url == "http://gateway.example:443/smgw/m2m/TEST.taf1.sm/json"


@pytest.mark.parametrize(
    ("status", "expected_fragment"),
    [
        (400, "Invalid request parameters"),
        (403, "Access denied"),
        (404, "Resource not found"),
        (405, "HTTP method not allowed"),
        (500, "Internal gateway error"),
        (503, "Unexpected HTTP status 503"),
        (204, "Unexpected HTTP status 204"),
    ],
)
def test_non_success_status_raises_api_error(
    prepared_client: ConexaClient,
    fake_session: type,
    fake_response: type,
    status: int,
    expected_fragment: str,
) -> None:
    _wire(prepared_client, fake_session, fake_response(status, text="some detail"))

    with pytest.raises(ConexaAPIError, match=expected_fragment) as caught:
        prepared_client._post_json("smgw-info")

    assert not isinstance(caught.value, ConexaAuthenticationError)
    assert caught.value.status_code == status
    assert caught.value.response_body == "some detail"
    assert "smgw-info" in str(caught.value)


def test_401_raises_specific_authentication_error(
    prepared_client: ConexaClient, fake_session: type, fake_response: type
) -> None:
    _wire(prepared_client, fake_session, fake_response(401, text="Unauthorized"))

    with pytest.raises(ConexaAuthenticationError) as caught:
        prepared_client._post_json("smgw-info")

    assert caught.value.status_code == 401
    assert caught.value.response_body == "Unauthorized"
    assert "Authentication failed" in str(caught.value)
    assert isinstance(caught.value, ConexaAPIError)


def test_error_without_body_has_no_empty_detail(
    prepared_client: ConexaClient, fake_session: type, fake_response: type
) -> None:
    _wire(prepared_client, fake_session, fake_response(404, text="   "))

    with pytest.raises(ConexaAPIError) as caught:
        prepared_client._post_json("smgw-info")

    assert str(caught.value) == "Resource not found (HTTP 404) for smgw-info"
    assert caught.value.response_body == ""


def test_response_body_excerpt_is_whitespace_collapsed_and_capped() -> None:
    response = type("Response", (), {"text": "  a\n\tb  " + "x" * 1000})()

    excerpt = _response_excerpt(response)

    assert excerpt.startswith("a b ")
    assert "\n" not in excerpt
    assert len(excerpt) == 500


def test_response_body_preview_is_included_in_error(
    prepared_client: ConexaClient, fake_session: type, fake_response: type
) -> None:
    _wire(prepared_client, fake_session, fake_response(400, text="line one\nline two"))

    with pytest.raises(ConexaAPIError) as caught:
        prepared_client._post_json("smgw-info")

    assert "line one line two" in str(caught.value)
    assert caught.value.response_body == "line one line two"


def test_invalid_json_is_a_protocol_error(
    prepared_client: ConexaClient, fake_session: type, fake_response: type
) -> None:
    _wire(
        prepared_client,
        fake_session,
        fake_response(200, payload=None, text="not-json", json_error=ValueError("bad json")),
    )

    with pytest.raises(ConexaProtocolError, match="not valid JSON") as caught:
        prepared_client._post_json("smgw-info")

    assert not isinstance(caught.value, ConexaNetworkError)


@pytest.mark.parametrize("payload", [[], ["a"], "text", 42, None])
def test_non_object_json_is_a_protocol_error(
    prepared_client: ConexaClient, fake_session: type, fake_response: type, payload: object
) -> None:
    _wire(prepared_client, fake_session, fake_response(200, payload=payload))

    with pytest.raises(ConexaProtocolError, match="not a JSON object"):
        prepared_client._post_json("smgw-info")


def test_timeout_is_wrapped_as_network_error(
    prepared_client: ConexaClient, fake_session: type
) -> None:
    prepared_client.session = fake_session(requests.exceptions.ReadTimeout("slow"))

    with pytest.raises(ConexaNetworkError, match=r"Timeout after 5 s") as caught:
        prepared_client._post_json("readings")

    assert isinstance(caught.value.__cause__, requests.exceptions.ReadTimeout)


def test_connection_error_is_wrapped_as_network_error(
    prepared_client: ConexaClient, fake_session: type
) -> None:
    prepared_client.session = fake_session(requests.exceptions.ConnectionError("refused"))

    with pytest.raises(ConexaNetworkError, match="Network error while calling log"):
        prepared_client._post_json("log")


def test_ssl_error_mentions_pinned_certificate(
    prepared_client: ConexaClient, fake_session: type
) -> None:
    prepared_client.session = fake_session(
        requests.exceptions.SSLError("certificate verify failed")
    )

    with pytest.raises(ConexaNetworkError, match="TLS verification failed") as caught:
        prepared_client._post_json("smgw-info")

    assert "pinned certificate" in str(caught.value)
    assert "<none>" in str(caught.value)  # prepared_client uses plain HTTP


def test_other_requests_errors_are_wrapped(
    prepared_client: ConexaClient, fake_session: type
) -> None:
    prepared_client.session = fake_session(requests.exceptions.TooManyRedirects("loop"))

    with pytest.raises(ConexaNetworkError, match="Network error while calling user-info"):
        prepared_client._post_json("user-info")
