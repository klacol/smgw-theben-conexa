"""Tests for the typed gateway/client timing records."""

from __future__ import annotations

import pytest

from smgw_theben_conexa import RequestTiming, TimingSummary, summarize_timings


def _timing(method: str, *seconds: float) -> RequestTiming:
    total, gateway, client = seconds
    return RequestTiming(
        method=method,
        total_seconds=total,
        gateway_seconds=gateway,
        client_seconds=client,
        http_roundtrips=2,
        status=200,
    )


def test_request_timing_reports_gateway_and_client_percentages() -> None:
    timing = _timing("user-info", 1.0, 0.8, 0.2)

    assert timing.gateway_percent == pytest.approx(80.0)
    assert timing.client_percent == pytest.approx(20.0)


def test_zero_duration_does_not_divide_by_zero() -> None:
    timing = RequestTiming("empty", 0.0, 0.0, 0.0, 0)
    summary = summarize_timings([timing])

    assert timing.gateway_percent == 0.0
    assert timing.client_percent == 0.0
    assert summary.gateway_percent == 0.0
    assert summary.client_percent == 0.0


def test_summarize_timings_adds_calls_roundtrips_and_durations() -> None:
    summary = summarize_timings(
        [
            _timing("smgw-info", 2.0, 1.8, 0.2),
            _timing("user-info", 1.0, 0.7, 0.3),
        ]
    )

    assert summary == TimingSummary(
        calls=2,
        http_roundtrips=4,
        total_seconds=3.0,
        gateway_seconds=2.5,
        client_seconds=0.5,
    )
    assert summary.gateway_percent == pytest.approx(100.0 * 2.5 / 3.0)
    assert summary.client_percent == pytest.approx(100.0 * 0.5 / 3.0)


def test_empty_summary_is_zero() -> None:
    summary = summarize_timings([])

    assert summary == TimingSummary(0, 0, 0.0, 0.0, 0.0)


def test_request_timing_is_immutable() -> None:
    timing = _timing("readings", 0.5, 0.4, 0.1)

    with pytest.raises(AttributeError):
        timing.method = "changed"  # type: ignore[misc]
