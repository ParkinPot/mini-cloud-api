from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock

import pytest
import requests
from proxmoxer import ResourceException

from app.backends import FakeBackend, ProxmoxBackend, build_backend
from app.backends.proxmox import connect
from app.config import ConfigError, Settings
from app.errors import BackendTimeout, BackendUnreachable, VMNotFound, VMStateConflict

PROXMOX_ENV = {
    "MINICLOUD_API_KEY": "k",
    "DATABASE_URL": "postgresql://x",
    "MINICLOUD_BACKEND": "proxmox",
    "PROXMOX_HOST": "pve.example",
    "PROXMOX_USER": "api@pve",
    "PROXMOX_TOKEN_NAME": "t",
    "PROXMOX_TOKEN_SECRET": "not-a-real-secret",
}


def proxmox_with(vms):
    client = MagicMock()
    client.nodes.return_value.qemu.get.return_value = vms
    return client, ProxmoxBackend(client, "pve")


def test_concurrent_starts_only_succeed_once():
    backend = FakeBackend()

    def attempt(_):
        try:
            backend.start(101)
            return 1
        except VMStateConflict:
            return 0

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(attempt, range(50))) == 1


def test_proxmox_list_maps_fields():
    _, backend = proxmox_with(
        [{"vmid": "200", "status": "running", "cpus": 2, "maxmem": 2147483648}]
    )
    [vm] = backend.list_vms()
    assert (vm.vmid, vm.name, vm.cpus, vm.memory_mb) == (200, "", 2, 2048)


def test_proxmox_start_returns_the_task_id():
    client, backend = proxmox_with([{"vmid": 200, "status": "stopped"}])
    post = client.nodes.return_value.qemu.return_value.status.start.post
    post.return_value = "UPID:pve:1"
    assert backend.start(200) == "UPID:pve:1"
    post.assert_called_once_with()


def test_proxmox_stop_returns_the_task_id():
    client, backend = proxmox_with([{"vmid": 200, "status": "running"}])
    client.nodes.return_value.qemu.return_value.status.stop.post.return_value = "UPID:pve:2"
    assert backend.stop(200) == "UPID:pve:2"


@pytest.mark.parametrize(("status", "action"), [("running", "start"), ("stopped", "stop")])
def test_proxmox_refuses_a_no_op(status, action):
    _, backend = proxmox_with([{"vmid": 200, "status": status}])
    with pytest.raises(VMStateConflict):
        getattr(backend, action)(200)


def test_proxmox_unknown_vm():
    _, backend = proxmox_with([])
    with pytest.raises(VMNotFound):
        backend.get_vm(5)


@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        (requests.exceptions.ReadTimeout(), BackendTimeout),
        (requests.exceptions.ConnectTimeout(), BackendUnreachable),
        (requests.exceptions.ConnectionError(), BackendUnreachable),
        (requests.exceptions.SSLError(), BackendUnreachable),
        (ResourceException(500, "error", "boom"), BackendUnreachable),
    ],
)
def test_proxmox_error_mapping(raised, expected):
    client, backend = proxmox_with([])
    client.nodes.return_value.qemu.get.side_effect = raised
    client.version.get.side_effect = raised
    with pytest.raises(expected):
        backend.list_vms()
    with pytest.raises(expected):
        backend.ping()


def test_tls_is_verified_by_default():
    # proxmoxer hands the auth object's value to every request it sends.
    def verify(extra):
        client = connect(Settings.from_env({**PROXMOX_ENV, **extra}))
        return client._store["session"].auth.verify_ssl

    assert verify({}) is True
    assert verify({"PROXMOX_CA_BUNDLE": "/ca.pem"}) == "/ca.pem"
    assert verify({"PROXMOX_VERIFY_TLS": "false", "PROXMOX_CA_BUNDLE": "/ca.pem"}) is False
    settings = Settings.from_env(PROXMOX_ENV)
    assert isinstance(build_backend(settings), ProxmoxBackend)


def test_secrets_are_not_in_the_settings_repr():
    text = repr(Settings.from_env(PROXMOX_ENV))
    assert "not-a-real-secret" not in text and "postgresql" not in text


@pytest.mark.parametrize(
    "env",
    [
        {},
        {"MINICLOUD_API_KEY": "k"},
        {**PROXMOX_ENV, "PROXMOX_TOKEN_SECRET": ""},
        {**PROXMOX_ENV, "MINICLOUD_BACKEND": "vmware"},
        {**PROXMOX_ENV, "PROXMOX_VERIFY_TLS": "maybe"},
    ],
)
def test_bad_configuration_fails_at_startup(env):
    with pytest.raises(ConfigError):
        Settings.from_env(env)
