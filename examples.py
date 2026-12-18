"""Runnable examples for smgw-theben-conexa.

Configure CONEXA_* in a .env file (or the process environment) and run one of:

    uv run python examples.py basic
    uv run python examples.py readings
    uv run python examples.py log
    uv run python examples.py self-test
"""

from __future__ import annotations

import argparse

from smgw_theben_conexa import DatabaseType, create_client_from_env


def show_basic() -> None:
    """Connect, validate the gateway and show its active tariff usage points."""

    with create_client_from_env() as client:
        client.connect()
        info = client.gateway_info
        if info is None:  # pragma: no cover - connect(validate=True) fills it
            raise RuntimeError("connect() did not return gateway information")

        print(f"Gateway: {info.smgw_id}")
        print(f"Zustand: {info.smgw_state}")
        print(f"Firmware: {info.firmware_info.version}")
        print(f"Gateway-Zeit: {info.smgw_time}")
        print(f"Zertifikat-Fingerprint: {client.certificate_fingerprint()}")
        print()
        for point in client.get_active_usage_points():
            print(
                f"{point.usage_point_id}: TAF {point.taf_number}, "
                f"Status {point.taf_state}, Name {point.usage_point_name}"
            )


def show_readings() -> None:
    """Fetch the latest readings for the preferred active usage point."""

    with create_client_from_env() as client:
        client.connect()
        points = client.get_active_usage_points()
        if not points:
            print("Keine laufenden Tarifanwendungsfälle gefunden.")
            return
        point = points[0]
        print(f"Laufender Tarif: {point.usage_point_id} (TAF {point.taf_number})")
        print()
        for channel in client.get_readings(
            point.usage_point_id,
            DatabaseType.ORIGIN,
            last_reading=True,
        ):
            print(f"Kanal {channel.obis}:")
            for reading in channel.readings:
                print(f"  Wert: {reading.value}")
                print(f"  Erfassung: {reading.capture_time}")
                print(f"  Zielzeit: {reading.target_time}")
                print(f"  Status: {reading.smgw_status}")


def show_log() -> None:
    """Fetch and print the latest 20 logbook entries."""

    with create_client_from_env() as client:
        client.connect()
        for entry in client.get_log(count=20):
            print(f"[{entry.time}] Level {entry.level}: {entry.message}")


def run_self_test() -> None:
    """Trigger the gateway self-test and show the latest log entries afterwards."""

    with create_client_from_env() as client:
        client.connect()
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
