"""Sequential historical readings over the gateway's 31-day request limit."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from time import sleep

from .client import MAX_READING_RANGE, ConexaClient, _parse_iso_time
from .models import ChannelReadings, DatabaseType


@dataclass(frozen=True, slots=True)
class ReadingChunk:
    """One successfully fetched, consecutive time window."""

    fromtime: datetime
    totime: datetime
    channels: list[ChannelReadings]


def iter_time_windows(
    fromtime: str | datetime,
    totime: str | datetime,
    *,
    window: timedelta = MAX_READING_RANGE,
) -> Iterator[tuple[datetime, datetime]]:
    """Yield consecutive UTC windows covering ``(fromtime, totime]``.

    The end of one window is the start of the next. The gateway's documented
    boundary semantics (``t > fromtime`` and ``t <= totime``) therefore avoid
    gaps and overlaps. Each returned window is at most ``window`` long and
    ``window`` may not exceed the protocol maximum of 31 days.
    """

    start = _parse_iso_time(fromtime, "fromtime")
    end = _parse_iso_time(totime, "totime")
    if start >= end:
        raise ValueError("fromtime must be earlier than totime")
    if not isinstance(window, timedelta):
        raise TypeError("window must be a timedelta")
    if window <= timedelta(0):
        raise ValueError("window must be positive")
    if window > MAX_READING_RANGE:
        raise ValueError("window exceeds the protocol maximum of 31 days")

    cursor = start
    while cursor < end:
        boundary = min(cursor + window, end)
        yield cursor, boundary
        cursor = boundary


def iter_readings(
    client: ConexaClient,
    usage_point_id: str,
    database: DatabaseType | str,
    channels: Sequence[str] | None = None,
    *,
    fromtime: str | datetime,
    totime: str | datetime,
    window: timedelta = MAX_READING_RANGE,
    pause_seconds: float = 0.5,
) -> Iterator[ReadingChunk]:
    """Fetch a historical range sequentially in protocol-sized windows.

    Each yielded :class:`ReadingChunk` is a complete window. A caller can use
    ``chunk.totime`` as a checkpoint after processing and storing the chunk.
    The generator itself is stateless: it has no persistent checkpoint, retry
    or automatic gap detection. On retry, the caller should restart at its
    saved boundary and deduplicate readings if necessary.
    """

    if pause_seconds < 0:
        raise ValueError("pause_seconds must not be negative")

    previous_window = False
    for start, end in iter_time_windows(fromtime, totime, window=window):
        if previous_window and pause_seconds:
            sleep(pause_seconds)
        result = client.get_readings(
            usage_point_id,
            database,
            channels=channels,
            last_reading=False,
            fromtime=start,
            totime=end,
        )
        yield ReadingChunk(fromtime=start, totime=end, channels=result)
        previous_window = True


def merge_channel_readings(
    chunks: Iterable[Iterable[ChannelReadings]],
) -> list[ChannelReadings]:
    """Merge consecutive chunk results by OBIS while preserving order."""

    merged: dict[str, ChannelReadings] = {}
    for chunk in chunks:
        for channel in chunk:
            if channel.obis in merged:
                merged[channel.obis].readings.extend(channel.readings)
            else:
                merged[channel.obis] = ChannelReadings(
                    obis=channel.obis,
                    readings=list(channel.readings),
                )
    return list(merged.values())


def collect_readings(
    client: ConexaClient,
    usage_point_id: str,
    database: DatabaseType | str,
    channels: Sequence[str] | None = None,
    *,
    fromtime: str | datetime,
    totime: str | datetime,
    window: timedelta = MAX_READING_RANGE,
    pause_seconds: float = 0.5,
) -> list[ChannelReadings]:
    """Fetch and merge all chunks of a historical readings range."""

    return merge_channel_readings(
        chunk.channels
        for chunk in iter_readings(
            client,
            usage_point_id,
            database,
            channels,
            fromtime=fromtime,
            totime=totime,
            window=window,
            pause_seconds=pause_seconds,
        )
    )


__all__ = [
    "ReadingChunk",
    "collect_readings",
    "iter_readings",
    "iter_time_windows",
    "merge_channel_readings",
]
