"""Shared fixtures for the smgw-theben-conexa test suite."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest
import requests

from smgw_theben_conexa import ConexaClient


class FakeResponse:
    """Small subset of requests.Response used by transport unit tests."""

    def __init__(
        self,
        status_code: int = 200,
        payload: Any = None,
        *,
        text: str | None = None,
        json_error: BaseException | None = None,
        url: str = "https://gateway.example/smgw/m2m/",
    ) -> None:
        self.status_code = status_code
        self.payload = payload
        self.json_error = json_error
        self.url = url
        if text is not None:
            self.text = text
        elif payload is not None:
            self.text = json.dumps(payload)
        else:
            self.text = ""

    def json(self) -> Any:
        if self.json_error is not None:
            raise self.json_error
        return self.payload


class FakeSession:
    """Deterministic stand-in for requests.Session."""

    def __init__(self, *responses: FakeResponse | BaseException) -> None:
        self.responses = list(responses)
        self.calls: list[SimpleNamespace] = []
        self.closed = False
        self.verify: bool | str = True

    def post(self, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append(
            SimpleNamespace(
                url=url,
                json=kwargs.get("json"),
                timeout=kwargs.get("timeout"),
                headers=kwargs.get("headers"),
            )
        )
        if not self.responses:
            raise AssertionError("FakeSession received an unexpected request")
        result = self.responses.pop(0)
        if isinstance(result, BaseException):
            raise result
        return result

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def fake_response() -> type[FakeResponse]:
    return FakeResponse


@pytest.fixture
def fake_session() -> type[FakeSession]:
    return FakeSession


@pytest.fixture
def prepared_client() -> ConexaClient:
    """An HTTP client with the session prepared, but no network traffic yet."""

    client = ConexaClient(
        "gateway.example",
        username="test-user",
        password="test-password",
        scheme="http",
        timeout=5,
    )
    client.connect(check_ping=False, validate=False)
    return client


@pytest.fixture
def network_error() -> type[requests.exceptions.RequestException]:
    return requests.exceptions.RequestException
