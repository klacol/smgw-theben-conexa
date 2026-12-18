"""Runnable examples for smgw-theben-conexa.

Configure CONEXA_* in a .env file (or the process environment) and run one of:

    uv run python examples.py basic
    uv run python examples.py readings
    uv run python examples.py log
    uv run python examples.py self-test

Multiple numbered credential pairs (CONEXA_USERNAME1/CONEXA_PASSWORD1, ...) are
supported and may expose different subsets of the channels of the same meter.
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack

from smgw_theben_conexa import (
    ConexaClient,
    DatabaseType,
    create_clients_from_env,
    group_usage_points_by_meter,
)


def _connect_all(stack: ExitStack) -> list[ConexaClient]:
    clients = create_clients_from_env()
    for client in clients:
        stack.enter_context(client)
        client.connect()
    return clients


def show_basic() -> None:
    """Connect and show gateway, meters and tariff usage points per credential."""

    with ExitStack() as stack:
        for index, client in enumerate(_connect_all(stack), 1):
            info = client.gateway_info
            if info is None:  # pragma: no cover - connect(validate=True) fills it
                raise RuntimeError("connect() did not return gateway information")

            print(f"=== Zugangsdatensatz {index} ===")
            print(f"Gateway: {info.smgw_id}")
            print(f"Zustand: {info.smgw_state}")
            print(f"Firmware: {info.firmware_info.version}")
            print(f"Gateway-Zeit: {info.smgw_time}")
            print(f"Zertifikat-Fingerprint: {client.certificate_fingerprint()}")

            by_meter = group_usage_points_by_meter(client.get_active_usage_points())
            print(f"Zähler: {len(by_meter)}")
            for meter_id, points in by_meter.items():
                print(f"  Zähler {meter_id}:")
                for point in points:
                    print(
                        f"    {point.usage_point_id}: TAF {point.taf_number}, "
                        f"Status {point.taf_state}, Name {point.usage_point_name}"
                    )
            print()


def show_readings() -> None:
    """Discover channels dynamically and fetch the preferred latest readings.

    TAF 1 and TAF 7 may expose the same reading for one meter. The preferred
    selection avoids counting that value twice.
    """

    with ExitStack() as stack:
        for index, client in enumerate(_connect_all(stack), 1):
            print(f"=== Zugangsdatensatz {index} ===")
            for point in client.get_preferred_usage_points():
                details = client.get_usage_point_info(point.usage_point_id, DatabaseType.ORIGIN)
                discovered = details.channels(DatabaseType.ORIGIN)
                if not discovered:
                    print("  Keine Kanäle über usage-point-info gemeldet.")
                    continue
                channels = client.get_readings(
                    point.usage_point_id,
                    DatabaseType.ORIGIN,
                    channels=[channel.obis for channel in discovered],
                    last_reading=True,
                )
                print(
                    f"TAF {point.taf_number} ({point.usage_point_id}), "
                    f"Zähler: {[meter.meter_id for meter in point.meter]}"
                )
                for channel in channels:
                    print(f"  Kanal {channel.obis} (Rohwert):")
                    for reading in channel.readings:
                        print(f"    Wert: {reading.value}")
                        print(f"    Erfassung: {reading.capture_time}")
                        print(f"    Zielzeit: {reading.target_time}")
                        print(f"    Status: {reading.smgw_status}")
            print()


def show_log() -> None:
    """Fetch and print the latest 20 logbook entries for each credential."""

    with ExitStack() as stack:
        for index, client in enumerate(_connect_all(stack), 1):
            print(f"=== Zugangsdatensatz {index} ===")
            for entry in client.get_log(count=20):
                print(f"[{entry.time}] Level {entry.level}: {entry.message}")


def run_self_test() -> None:
    """Trigger the gateway self-test once and show the latest log entries."""

    with ExitStack() as stack:
        clients = _connect_all(stack)
        client = clients[0]  # the self-test is gateway-wide; do not trigger it per credential
        print(f"Selbsttest ausgelöst: {client.trigger_self_test()}")
        print("Die Ausführung wird im Logbuch dokumentiert.")
        for entry in client.get_log(count=5):
            print(f"[{entry.time}] {entry.message}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "example",
        choices=("basic", "readings", "log", "self-test"),
        nargs="?",
        default="basic",
    )
    arguments = parser.parse_args()
    examples = {
        "basic": show_basic,
        "readings": show_readings,
        "log": show_log,
        "self-test": run_self_test,
    }
    examples[arguments.example]()


if __name__ == "__main__":
    main()
