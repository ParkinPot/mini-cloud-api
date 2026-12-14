# Mini Cloud API v2

A containerised FastAPI control plane for Proxmox virtual machines: list, start and stop VMs with an API key, keep an audit log of every start and stop in PostgreSQL, and watch request rate, errors and latency in Grafana.

A built-in fake backend runs the whole stack on any machine with Docker, with no Proxmox needed.

## Features

- REST API under `/api/v1`, with an OpenAPI page at `/docs`
- Two backends behind one interface: `proxmox` (API token, TLS verification on by default) and `fake`
- API key authentication with a constant-time comparison
- Audit log written before the VM is touched: if the database is down, nothing is started or stopped
- One JSON error format, with a request ID that also appears in the JSON logs
- `/healthz`, `/readyz` and Prometheus `/metrics`
- Provisioned Grafana dashboard and two Prometheus alert rules
- Command-line client
- Multi-stage image that runs as a non-root user
- GitHub Actions workflow: lint, tests against PostgreSQL, image build and scan, secret scan

## Architecture

```
 cli / curl / k6 ──HTTP + X-API-Key──► FastAPI (uvicorn, one worker)
                                         routes → service
                                           ├── VMBackend ─► ProxmoxBackend ─HTTPS─► Proxmox VE
                                           │               └► FakeBackend (in memory)
                                           └── AuditRepo ─SQL─► PostgreSQL (operations)
                  Prometheus ──scrapes /metrics every 5 s──┘
                      │  alert rules
                      └──► Grafana dashboard
```

### API

| Method and path | Result |
| --- | --- |
| `GET /api/v1/vms` | All VMs |
| `GET /api/v1/vms/{vmid}` | One VM |
| `POST /api/v1/vms/{vmid}/start` | `202` with operation and task ID |
| `POST /api/v1/vms/{vmid}/stop` | `202` with operation and task ID |
| `GET /api/v1/operations?vmid=&limit=` | Audit log, newest first |

| Status | Error code |
| --- | --- |
| 401 | `unauthorized` |
| 404 | `vm_not_found` |
| 409 | `vm_state_conflict` |
| 422 | `invalid_request` |
| 502 | `backend_unreachable` |
| 503 | `database_unavailable` |
| 504 | `backend_timeout` |

## Folder structure

```
app/             API: routes (api/v1), service, backends, database, auth, metrics, logging
cli/             command-line client
migrations/      SQL schema
observability/   Prometheus config, alert rules, Grafana provisioning and dashboard
loadtest/        k6 script
tests/           unit and integration tests
results/         raw output behind every number below
```

## Setup

Requires Docker with Compose. The command-line client and tests also need Python 3.12.

```bash
cp .env.example .env    # then replace every "change-me" value
docker compose up -d --build
curl http://localhost:8000/readyz
```

| Service | Address |
| --- | --- |
| API and OpenAPI page | http://localhost:8000/docs |
| Grafana (read-only without login) | http://localhost:3000 |
| Prometheus | http://localhost:9090 |

All ports are bound to `127.0.0.1`.

## Demonstration

```bash
pip install -r requirements.txt
export MINICLOUD_API_KEY=...        # the value in .env
python cli/minicloud.py list
python cli/minicloud.py start 101   # accepted
python cli/minicloud.py start 101   # 409: already running
python cli/minicloud.py operations --vmid 101
```

In PowerShell, set the key with `$env:MINICLOUD_API_KEY = '...'`.

Then open the Grafana dashboard and run the load test to watch the panels move:

```bash
docker compose --profile load run --rm k6
```

To stop: `docker compose down` (add `-v` to delete the audit log).

### Proxmox mode

Create an API token with only `VM.Audit` and `VM.PowerMgmt` on `/vms`, then set in `.env`:

```
MINICLOUD_BACKEND=proxmox
PROXMOX_HOST=pve.example.lan
PROXMOX_USER=apiuser@pve
PROXMOX_TOKEN_NAME=minicloud
PROXMOX_TOKEN_SECRET=...
```

For a self-signed node certificate, mount the node's CA file into the `api` container (for example with a `compose.override.yaml`) and point `PROXMOX_CA_BUNDLE` at it. The host name must match the certificate.

**This mode has not been run against a real Proxmox node.** It is tested with a stubbed client only.

## Tests

```bash
pip install -r requirements-dev.txt
docker run -d --rm --name testdb -e POSTGRES_PASSWORD=localtest -p 127.0.0.1:55432:5432 postgres:16-alpine
export TEST_DATABASE_URL=postgresql://postgres:localtest@127.0.0.1:55432/postgres
pytest --cov=app --cov=cli
ruff check . && ruff format --check .
```

The integration tests **truncate** the `operations` table of the database you point them at. Without `TEST_DATABASE_URL` they are skipped.

The Proxmox contract test starts and stops a disposable VM: `PROXMOX_TEST_VMID=<id> pytest -m proxmox` with the Proxmox variables set.

## Measured results

Measured on 2026-12-15 on one laptop: Intel Core i5-13500HX, 15.7 GB RAM, Windows 11, Docker Desktop 29.6.1 on WSL2 (20 CPUs, 7.6 GiB for Docker).

### Latency and throughput (fake backend)

k6 in a container on the same Docker network; 50 virtual users with no think time; 30 s ramp and 2 min steady; 80% list, 10% start, 10% stop; one uvicorn worker. Each run started with an empty audit table and a restarted API.

| Run | Requests | Requests/s | p50 (ms) | p95 (ms) | p99 (ms) | Failed |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 127,589 | 850.49 | 52.62 | 86.51 | 104.40 | 0 |
| 2 | 135,411 | 902.55 | 49.32 | 79.19 | 93.71 | 0 |
| 3 | 138,174 | 920.97 | 48.53 | 77.86 | 92.46 | 0 |
| **Median** | 135,411 | **902.55** | **49.32** | **79.19** | **93.71** | **0** |

- The figures cover the whole run, including the ramp.
- About half of the start and stop calls hit a VM already in that state and got `409`, which is correct and not counted as failed. Every start and stop, accepted or refused, wrote to the database.
- They measure the API, the database writes and the framework, **not Proxmox**. The load generator shares the machine, so this is not production capacity.

Raw output: `results/k6-run-{1,2,3}.json`. Dashboard during the three runs:

![Grafana dashboard during the load test](results/grafana-load-test.png)

### Alert check

With the fake backend failing every call (`FAKE_ERROR_RATE=1`) and a single client sending list requests one at a time, `HighErrorRatio` was pending after 21 s and firing after 321 s (the rule has `for: 5m`). See `results/alert-firing.json`.

![Prometheus alert firing](results/prometheus-alert.png)

The latency alert has not been triggered in a test; only its syntax and evaluation were checked.

### Tests

59 passed and 1 skipped (the Proxmox contract test), with 99% line coverage of `app/` and `cli/`. See `results/test-run.txt`.

### Image

| Build | Size (`docker image ls`) |
| --- | --- |
| This Dockerfile (multi-stage, `python:3.12-slim`) | 300 MB |
| Single stage, `python:3.12-slim` | 311 MB |
| Single stage, `python:3.12` | 1.75 GB |

Most of the saving comes from the slim base, not from the second stage.

Trivy 0.77.0 found no critical vulnerabilities. It listed 47 high, 66 medium, 69 low and 14 unknown; none of the high ones had a fixed version available. See `results/image.json`.

### Not measured

- Latency against a real Proxmox node.
- CI duration: not reported yet; it needs the history of several passing runs.

## Limitations

- One instance with one worker; no roles, per-user identity, rate limiting or TLS on the API.
- Start and stop are reported as accepted; the Proxmox task's final result is not tracked.
- In Proxmox mode two simultaneous starts can both pass the state check.
- No alert delivery, and no alert for the API being down.
- The audit table has no retention policy.

## Licence

MIT.
