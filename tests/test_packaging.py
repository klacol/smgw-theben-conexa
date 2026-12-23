"""Checks for package metadata, installation and public import surface."""

from __future__ import annotations

import importlib.metadata
import tomllib
from pathlib import Path

import smgw_theben_conexa

ROOT = Path(__file__).resolve().parent.parent


def _pyproject() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_distribution_metadata_is_installed() -> None:
    metadata = importlib.metadata.metadata("smgw-theben-conexa")

    assert metadata["Name"] == "smgw-theben-conexa"
    assert metadata["Version"] == smgw_theben_conexa.__version__
    assert metadata["Requires-Python"] == ">=3.13"


def test_runtime_dependencies_are_declared_in_metadata() -> None:
    requirements = importlib.metadata.requires("smgw-theben-conexa") or []
    lowered = [requirement.lower() for requirement in requirements]

    assert any(item.startswith("requests") for item in lowered)
    assert any(item.startswith("python-dotenv") for item in lowered)
    assert not any("pytest" in item for item in lowered)


def test_httpx_is_an_optional_extra() -> None:
    metadata = importlib.metadata.metadata("smgw-theben-conexa")
    extras = metadata.get_all("Provides-Extra") or []
    requirements = importlib.metadata.requires("smgw-theben-conexa") or []

    assert "httpx" in extras
    assert any("httpx" in item and 'extra == "httpx"' in item for item in requirements)


def test_pyproject_uses_uv_compatible_layout() -> None:
    project = _pyproject()["project"]

    assert project["name"] == "smgw-theben-conexa"
    assert project["license"] == "MIT"
    assert project["readme"] == "README.md"
    assert (ROOT / ".python-version").read_text(encoding="utf-8").strip() == "3.14"
    assert (ROOT / "uv.lock").exists()


def test_readme_and_license_exist() -> None:
    assert (ROOT / "README.md").is_file()
    assert (ROOT / "LICENSE").is_file()
    assert "MIT License" in (ROOT / "LICENSE").read_text(encoding="utf-8")


def test_py_typed_marker_is_shipped_in_package() -> None:
    package_dir = Path(smgw_theben_conexa.__file__).resolve().parent

    assert (package_dir / "py.typed").is_file()


def test_public_api_contains_expected_symbols() -> None:
    expected = {
        "ConexaClient",
        "create_client",
        "create_client_from_env",
        "create_clients",
        "create_clients_from_env",
        "DatabaseType",
        "discover_gateway",
        "TAF_NAMES",
        "SmgwInfo",
        "UsagePoint",
        "UsagePointInfo",
        "Reading",
        "ChannelReadings",
        "LogEntry",
        "ConexaClientError",
        "ConexaAuthenticationError",
        "ConexaNetworkError",
        "ConexaAPIError",
        "ConexaProtocolError",
        "select_active_usage_points",
    }

    assert expected <= set(smgw_theben_conexa.__all__)


def test_dev_group_declares_test_and_build_tools() -> None:
    groups = _pyproject()["dependency-groups"]["dev"]
    names = {item.split(">=")[0].split("==")[0] for item in groups}

    assert {"pytest", "pytest-cov", "build", "twine", "ruff"} <= names


def test_version_is_valid_pep440_number() -> None:
    parts = smgw_theben_conexa.__version__.split(".")

    assert len(parts) == 3
    assert all(part.isdigit() for part in parts)
