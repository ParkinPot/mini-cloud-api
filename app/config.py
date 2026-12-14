"""Settings read from environment variables. Secrets have no defaults."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field


class ConfigError(RuntimeError):
    pass


def _bool(value: str) -> bool:
    lowered = value.strip().lower()
    if lowered in {"1", "true", "yes"}:
        return True
    if lowered in {"0", "false", "no"}:
        return False
    raise ConfigError(f"not a boolean: {value!r}")


@dataclass(frozen=True)
class Settings:
    api_key: str = field(repr=False)
    database_url: str = field(repr=False)
    backend: str = "fake"
    log_level: str = "INFO"
    db_pool_size: int = 10

    fake_latency_ms: int = 0
    fake_error_rate: float = 0.0

    proxmox_host: str = ""
    proxmox_port: int = 8006
    proxmox_node: str = "pve"
    proxmox_user: str = ""
    proxmox_token_name: str = ""
    proxmox_token_secret: str = field(default="", repr=False)
    proxmox_verify_tls: bool = True
    proxmox_ca_bundle: str = ""
    backend_timeout_s: float = 5.0

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env

        def get(name: str, default: str = "") -> str:
            return env.get(name) or default

        missing = [n for n in ("MINICLOUD_API_KEY", "DATABASE_URL") if not get(n)]
        backend = get("MINICLOUD_BACKEND", "fake")
        if backend not in {"fake", "proxmox"}:
            raise ConfigError(f"MINICLOUD_BACKEND must be 'fake' or 'proxmox', not {backend!r}")
        if backend == "proxmox":
            required = (
                "PROXMOX_HOST",
                "PROXMOX_USER",
                "PROXMOX_TOKEN_NAME",
                "PROXMOX_TOKEN_SECRET",
            )
            missing += [n for n in required if not get(n)]
        if missing:
            raise ConfigError("missing environment variables: " + ", ".join(missing))

        return cls(
            api_key=get("MINICLOUD_API_KEY"),
            database_url=get("DATABASE_URL"),
            backend=backend,
            log_level=get("LOG_LEVEL", "INFO").upper(),
            db_pool_size=int(get("DB_POOL_SIZE", "10")),
            fake_latency_ms=int(get("FAKE_LATENCY_MS", "0")),
            fake_error_rate=float(get("FAKE_ERROR_RATE", "0")),
            proxmox_host=get("PROXMOX_HOST"),
            proxmox_port=int(get("PROXMOX_PORT", "8006")),
            proxmox_node=get("PROXMOX_NODE", "pve"),
            proxmox_user=get("PROXMOX_USER"),
            proxmox_token_name=get("PROXMOX_TOKEN_NAME"),
            proxmox_token_secret=get("PROXMOX_TOKEN_SECRET"),
            proxmox_verify_tls=_bool(get("PROXMOX_VERIFY_TLS", "true")),
            proxmox_ca_bundle=get("PROXMOX_CA_BUNDLE"),
            backend_timeout_s=float(get("BACKEND_TIMEOUT_S", "5")),
        )
