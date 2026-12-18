"""Typed timing records for CONEXA client requests."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RequestTiming:
    """Duration of one logical API call and its HTTP round trips.

    ``gateway_seconds`` is the summed wall time of all underlying HTTP attempts
    (including TLS, redirects and Digest retries), measured in the transport
    adapter. ``client_seconds`` is the remaining time spent in request
    preparation, redirect/Digest handling and JSON parsing.
    """

    method: str
    total_seconds: float
    gateway_seconds: float
    client_seconds: float
    http_roundtrips: int
    status: int | None = None

    @property
    def gateway_percent(self) -> float:
        return 0.0 if self.total_seconds <= 0 else 100.0 * self.gateway_seconds / self.total_seconds

    @property
    def client_percent(self) -> float:
        return 0.0 if self.total_seconds <= 0 else 100.0 * self.client_seconds / self.total_seconds


@dataclass(frozen=True, slots=True)
class TimingSummary:
    """Aggregated timing across one or more logical API calls."""

    calls: int
    http_roundtrips: int
    total_seconds: float
    gateway_seconds: float
    client_seconds: float

    @property
    def gateway_percent(self) -> float:
        return 0.0 if self.total_seconds <= 0 else 100.0 * self.gateway_seconds / self.total_seconds

    @property
    def client_percent(self) -> float:
        return 0.0 if self.total_seconds <= 0 else 100.0 * self.client_seconds / self.total_seconds


def summarize_timings(timings: Iterable[RequestTiming]) -> TimingSummary:
    """Aggregate request timings without losing the gateway/client split."""

    entries = list(timings)
    return TimingSummary(
        calls=len(entries),
        http_roundtrips=sum(entry.http_roundtrips for entry in entries),
        total_seconds=sum(entry.total_seconds for entry in entries),
        gateway_seconds=sum(entry.gateway_seconds for entry in entries),
        client_seconds=sum(entry.client_seconds for entry in entries),
    )


__all__ = ["RequestTiming", "TimingSummary", "summarize_timings"]
