"""Tests for triggering the gateway self-test."""

from __future__ import annotations

import logging

import pytest

from smgw_theben_conexa import ConexaAPIError
from tests.factories import self_test_payload


def test_self_test_success(prepared_client, fake_session, fake_response) -> None:
    prepared_client.session = fake_session(fake_response(payload=self_test_payload()))

    assert prepared_client.trigger_self_test() is True
    assert prepared_client.session.calls[0].json == {"method": "self-test"}


def test_self_test_403_logs_rate_limit_hint_and_reraises(
    prepared_client, fake_session, fake_response, caplog: pytest.LogCaptureFixture
) -> None:
    prepared_client.session = fake_session(fake_response(403, payload=None, text="Forbidden"))

    with (
        caplog.at_level(logging.WARNING, logger="smgw_theben_conexa.client"),
        pytest.raises(ConexaAPIError) as caught,
    ):
        prepared_client.trigger_self_test()

    assert caught.value.status_code == 403
    assert "10 minutes" in caplog.text


def test_self_test_other_error_is_not_logged_as_rate_limit(
    prepared_client, fake_session, fake_response, caplog: pytest.LogCaptureFixture
) -> None:
    prepared_client.session = fake_session(fake_response(500, payload=None, text="boom"))

    with (
        caplog.at_level(logging.WARNING, logger="smgw_theben_conexa.client"),
        pytest.raises(ConexaAPIError),
    ):
        prepared_client.trigger_self_test()

    assert "10 minutes" not in caplog.text
