import importlib.util
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests

spec = importlib.util.spec_from_file_location(
    "minicloud_cli", Path(__file__).parents[2] / "cli" / "minicloud.py"
)
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)


@pytest.fixture(autouse=True)
def api(client, monkeypatch):
    """Send the CLI's HTTP calls to the in-process app."""
    monkeypatch.setenv("MINICLOUD_API_KEY", "test-key")
    monkeypatch.setenv("MINICLOUD_API_URL", "http://testserver")

    def request(method, url, headers, timeout, **kwargs):
        response = client.request(method, url, headers=headers, **kwargs)
        return MagicMock(
            ok=response.status_code < 400, status_code=response.status_code, json=response.json
        )

    monkeypatch.setattr(cli.requests, "request", request)


def test_list_start_stop_and_history(capsys):
    assert cli.main(["list"]) == 0
    assert cli.main(["start", "101"]) == 0
    assert cli.main(["stop", "101"]) == 0
    assert cli.main(["operations", "--vmid", "101"]) == 0
    out = capsys.readouterr().out
    assert "sandbox-100" in out and "start accepted for VM 101" in out


def test_api_errors_are_printed(capsys):
    assert cli.main(["start", "100"]) == 1
    assert "409 vm_state_conflict" in capsys.readouterr().err


def test_missing_key(monkeypatch, capsys):
    monkeypatch.delenv("MINICLOUD_API_KEY")
    assert cli.main(["list"]) == 1
    assert "set MINICLOUD_API_KEY" in capsys.readouterr().err


def test_unreachable_api(monkeypatch, capsys):
    def refuse(*args, **kwargs):
        raise requests.ConnectionError()

    monkeypatch.setattr(cli.requests, "request", refuse)
    assert cli.main(["list"]) == 1
    assert "cannot reach the API" in capsys.readouterr().err
