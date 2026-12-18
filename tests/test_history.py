"""Tests for chunked historical readings retrieval."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

import smgw_theben_conexa.history as history_module
from smgw_theben_conexa.history import (
    ReadingChunk,
    collect_readings,
    iter_readings,
    iter_time_windows,
    merge_channel_readings,
)
from smgw_theben_conexa.models import ChannelReadings, Reading


class FakeReadingsClient:
    def __init__(self, responses: list[list[ChannelReadings]]) -> None:
        self.responses = responses
        self.calls: list[dict[str, Any]] = []

    def get_readings(
        self,
        usage_point_id: str,
        database: Any,
        channels: Any = None,
        last_reading: bool = False,
        fromtime: Any = None,
        totime: Any = None,
    ) -> list[ChannelReadings]:
        self.calls.append(
            {
                "usage_point_id": usage_point_id,
                "database": database,
                "channels": channels,
                "last_reading": last_reading,
                "fromtime": fromtime,
                "totime": totime,
            }
        )
        return self.responses[len(self.calls) - 1]


def _channel(obis: str, value: str = "1") -> ChannelReadings:
    return ChannelReadings(
        obis=obis,
        readings=[
            Reading(
                capture_time="2026-01-15T10:00:00Z",
                target_time="2026-01-15T10:15:00Z",
                value=value,
                cosem_status="",
                meter_status="",
                smgw_status="",
                owner_number="",
            )
        ],
    )


def test_iter_time_windows_splits_into_contiguous_maximal_windows() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    end = start + timedelta(days=70)

    windows = list(iter_time_windows(start, end))

    assert [(left, right) for left, right in windows] == [
        (start, start + timedelta(days=31)),
        (start + timedelta(days=31), start + timedelta(days=62)),
        (start + timedelta(days=62), end),
    ]
    for (_, boundary), (next_start, _) in zip(windows, windows[1:], strict=False):
        assert boundary == next_start
    assert all((right - left) <= timedelta(days=31) for left, right in windows)


def test_iter_time_windows_accepts_custom_window_and_normalizes_to_utc() -> None:
    start = datetime(2026, 1, 1, 1, tzinfo=UTC)
    end = "2026-01-01T05:00:00+02:00"

    windows = list(iter_time_windows(start, end, window=timedelta(days=1)))

    assert len(windows) == 1
    assert windows[0] == (start, datetime(2026, 1, 1, 3, tzinfo=UTC))


@pytest.mark.parametrize(
    "window",
    [timedelta(0), timedelta(seconds=-1), timedelta(days=31, seconds=1)],
)
def test_iter_time_windows_rejects_invalid_windows(window: timedelta) -> None:
    with pytest.raises(ValueError):
        list(
            iter_time_windows(
                "2026-01-01T00:00:00Z",
                "2026-02-01T00:00:00Z",
                window=window,
            )
        )


def test_iter_time_windows_rejects_non_timedelta_and_empty_range() -> None:
    with pytest.raises(TypeError, match="window"):
        list(iter_time_windows("2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z", window=31))
    with pytest.raises(ValueError, match="fromtime"):
        list(iter_time_windows("2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z"))


def test_iter_readings_fetches_sequential_windows_and_yields_chunks() -> None:
    start = "2026-01-01T00:00:00Z"
    end = "2026-04-01T00:00:00Z"
    first = [_channel("0100010800ff", "1")]
    second = [_channel("0100010800ff", "2")]
    third = [_channel("0100010800ff", "3")]
    client = FakeReadingsClient([first, second, third])

    chunks = list(
        iter_readings(
            client,
            "TEST.taf7.sm",
            "origin",
            ["0100010800ff"],
            fromtime=start,
            totime=end,
            pause_seconds=0,
        )
    )

    assert all(isinstance(item, ReadingChunk) for item in chunks)
    assert len(chunks) == 3
    assert client.responses[0] is chunks[0].channels
    assert [call["last_reading"] for call in client.calls] == [False, False, False]
    assert all(call["channels"] == ["0100010800ff"] for call in client.calls)
    assert all(call["database"] == "origin" for call in client.calls)
    assert chunks[0].fromtime == datetime(2026, 1, 1, tzinfo=UTC)
    assert chunks[-1].totime == datetime(2026, 4, 1, tzinfo=UTC)
    assert chunks[0].totime == chunks[1].fromtime
    assert chunks[1].totime == chunks[2].fromtime
    assert chunks[0].totime - chunks[0].fromtime <= timedelta(days=31)


def test_iter_readings_pauses_only_between_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(history_module, "sleep", sleeps.append)
    client = FakeReadingsClient([[_channel("0100010800ff")]] * 3)

    list(
        iter_readings(
            client,
            "TEST.taf7.sm",
            "origin",
            fromtime="2026-01-01T00:00:00Z",
            totime="2026-04-01T00:00:00Z",
            pause_seconds=0.5,
        )
    )

    assert sleeps == [0.5, 0.5]


def test_iter_readings_rejects_negative_pause() -> None:
    client = FakeReadingsClient([])
    with pytest.raises(ValueError, match="pause_seconds"):
        list(
            iter_readings(
                client,
                "TEST.taf7.sm",
                "origin",
                fromtime="2026-01-01T00:00:00Z",
                totime="2026-01-02T00:00:00Z",
                pause_seconds=-1,
            )
        )


def test_merge_channel_readings_groups_by_obis_and_keeps_order() -> None:
    first = _channel("0100010800ff", "1")
    second = _channel("0100020800ff", "2")
    third = _channel("0100010800ff", "3")
    fourth = _channel("0100030800ff", "4")

    merged = merge_channel_readings([[first, second], [third, fourth]])

    assert [item.obis for item in merged] == [
        "0100010800ff",
        "0100020800ff",
        "0100030800ff",
    ]
    assert [reading.value for reading in merged[0].readings] == ["1", "3"]
    assert [reading.value for reading in merged[1].readings] == ["2"]
    assert first.readings[0] is merged[0].readings[0]
    assert len(first.readings) == 1


def test_collect_readings_returns_merged_result_from_all_chunks() -> None:
    client = FakeReadingsClient(
        [
            [_channel("0100010800ff", "1")],
            [_channel("0100010800ff", "2")],
        ]
    )
    result = collect_readings(
        client,
        "TEST.taf7.sm",
        "origin",
        fromtime="2026-01-01T00:00:00Z",
        totime="2026-02-10T00:00:00Z",
        pause_seconds=0,
    )

    assert len(result) == 1
    assert [reading.value for reading in result[0].readings] == ["1", "2"]
    assert len(client.calls) == 2
