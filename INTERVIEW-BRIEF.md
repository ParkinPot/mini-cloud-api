# Interview brief: Mini Cloud API v2

Two hours, to understand and defend this project. Read the code with this open; do not memorise answers.

## One-sentence description

A FastAPI service that lets a user list, start and stop Proxmox VMs with an API key, records every start and stop in PostgreSQL, and exposes metrics that Prometheus scrapes and Grafana draws.

## Schedule

| Time | Do this |
| --- | --- |
| 0:00 to 0:30 | Concepts below: REST status codes, the Prometheus model, percentiles |
| 0:30 to 1:00 | Architecture: trace one `POST /api/v1/vms/101/start` from the socket to the database row |
| 1:00 to 1:30 | Code: `app/service.py`, `app/backends/`, `app/db/audit_repo.py`, `app/middleware.py`, `Dockerfile`, `.github/workflows/ci.yml` |
| 1:30 to 2:00 | Answer the questions below aloud, without reading |

## Request path (learn this first)

1. `middleware.py` gives the request an ID and starts a timer.
2. FastAPI matches the route in `api/v1/vms.py`; `auth.require_api_key` compares the key.
3. `service.VMService.operate` inserts a `pending` row in `operations`.
4. It calls `backend.start(vmid)`: the fake backend changes memory; the Proxmox backend checks the VM's state, then POSTs to Proxmox and gets a task ID (UPID).
5. It updates the row to `accepted` or `failed`, with duration and error code.
6. The route answers `202 Accepted`. The middleware records the metrics and writes one JSON log line.

## Concepts

- **REST and status codes.** 401: no valid credentials. 403 would mean "known caller, not allowed"; there are no roles here, so it is unused. 404: no such VM. 409: the VM is already in that state. 422: malformed input. 502: the hypervisor behind us failed. 503: our own database is unavailable. 504: the hypervisor was too slow.
- **202, not 200.** Proxmox runs start and stop as background tasks. The API can only say the request was accepted, so it returns the task ID.
- **Idempotency.** Starting a running VM does not start it twice; it returns 409. The state is the same after one call or five, but the response differs.
- **Dependency injection.** `create_app(settings, backend, repo)` receives its collaborators, so tests swap in a fake backend or an in-memory audit log.
- **Docker.** Images are layers; copying `requirements.txt` before the code keeps the dependency layer cached. Multi-stage builds leave build tools behind. The container runs as UID 10001 and has a healthcheck.
- **CI.** Lint, then tests with a real PostgreSQL service container, then image build and vulnerability scan; a secret scan runs beside them. Cheap checks fail first.
- **Prometheus.** It pulls `/metrics` every 5 s. Counters only go up, so you graph `rate()`. A histogram counts observations per latency bucket, and `histogram_quantile` estimates a percentile from those counts.
- **Percentiles.** p95 = 95% of requests were at least this fast. An average hides a slow tail.
- **Label cardinality.** Metrics are labelled with the route template (`/api/v1/vms/{vmid}`), not the URL. Otherwise every VM ID or scanner path would create a new time series.
- **SQL.** The index `(vmid, requested_at DESC)` answers "history of one VM, newest first" without sorting. Values go in as parameters (`%s`), never by string formatting, which is what stops SQL injection.

## Why these choices

| Choice | Reason | What you give up |
| --- | --- | --- |
| FastAPI | Typed request and response models, OpenAPI page for free | Ties the code to Pydantic |
| psycopg with hand-written SQL, no ORM | Two queries and one table; the SQL is visible | Migrations are plain idempotent scripts, with no version tracking |
| A fake backend | Tests, CI, demo and load test need no hypervisor | It can drift from how Proxmox really behaves |
| Synchronous endpoints | proxmoxer is synchronous; FastAPI runs these in a thread pool | Concurrency is limited by threads |
| One uvicorn worker | Metrics live in process memory; more workers need Prometheus multiprocess mode | Uses about one CPU core for Python code |
| Plain ASGI middleware | Less overhead than `BaseHTTPMiddleware` | Slightly more code |
| Static API key | Simple for a single-team lab | No per-user identity, expiry or roles |

## Likely questions

**What happens to a request if PostgreSQL is down?**
Start and stop return 503 and the VM is not touched: the row is written before the backend call, so nothing happens unrecorded. Listing VMs still works. `/readyz` returns 503; `/healthz` stays 200, because restarting the API would not fix the database.

**What if the database fails after the VM was started?**
The caller still gets 202, because the action happened. The row stays `pending` and an error is logged. A `pending` row means "outcome unknown, check Proxmox". A reconciliation job reading the task status would close this gap.

**How is the API key stored and compared?**
It comes from an environment variable. At startup only its SHA-256 digest is kept by the auth code, and requests are compared with `hmac.compare_digest`, which takes the same time wherever the strings differ. The audit log stores 8 characters of the digest, never the key. In production I would use OIDC or mTLS, with per-user identity and rotation.

**Why is that SHA-256 and not bcrypt?**
Slow hashes protect low-entropy passwords from offline guessing. This is a long random key held in memory, not a stored password table.

**What does your p95 include, and exclude?**
Includes: the Docker network, uvicorn, FastAPI, authentication, logging, the fake backend and, for start and stop, two database writes. Excludes: Proxmox, real network distance and TLS. It was measured with 50 users and no think time on one laptop, where the load generator shares the CPU, so it describes a saturated single process, not normal traffic.

**Why are p95 and throughput what they are? What would you change first?**
With no think time, the single worker is the queue: latency is roughly users divided by throughput (Little's law). Test this before claiming a cause: run with fewer users and see latency fall; profile; then try several workers with multiprocess metrics.

**How would you make start and stop truly asynchronous?**
Keep returning 202 with the operation ID, add `GET /operations/{id}`, and have a worker poll the Proxmox task status for the UPID and mark it succeeded or failed.

**Two users start the same VM at once. What happens?**
Fake backend: the check and change happen under one lock, so exactly one succeeds (there is a test). Proxmox backend: the check and the POST are separate calls, so both can pass the check; Proxmox's own VM lock rejects or fails the second task. The API may record both as `accepted`. That is a real limitation.

**What do you alert on, and why not CPU?**
Error ratio above 5% and p95 above 500 ms, each for 5 minutes: symptoms users feel. High CPU with healthy latency is not a problem to wake someone for.

**Would your alerts fire if the API were down completely?**
No. With no requests the ratio has no value. You need an `up == 0` rule; this is a known gap.

**Does `for: 5m` mean the alert fires after 5 minutes?**
Longer. The expression averages the last 5 minutes and must then stay true for 5 more, so the delay depends on how fast errors grow.

**Why verify TLS by default when Proxmox uses a self-signed certificate?**
Turning verification off allows a man in the middle to read the token. The right fix is to give the client the node's CA (`PROXMOX_CA_BUNDLE`). Turning it off needs an explicit setting.

**Is your image secure?**
The CI gate fails on critical findings, and there were none at build time. The scan still lists high-severity findings in Debian packages that had no fixed version yet. Passing a scan is not the same as being secure.

**Did multi-stage make the image much smaller?**
Not much. The saving comes from `python:3.12-slim` instead of the full image. All dependencies ship as prebuilt wheels, so there are no compilers to leave behind; the second stage mainly drops pip.

## Troubleshooting scenarios

| Symptom | Check, in order |
| --- | --- |
| Grafana panels are empty | Prometheus `/targets`: is the API up? Right port and compose service name? Any traffic in the time range? |
| API container restarts in a loop | `docker compose logs api`: a missing variable stops startup with its name; an unreachable database fails the migration |
| Every Proxmox call returns 502 | Host and port reachable from the container? Certificate trusted? Token ID and secret right? Token has permission on the VM? |
| Latency climbs under load | One worker saturated (CPU), connection pool exhausted (503s), or slow backend (compare the backend histogram with the request histogram) |
| `/operations` gets slow | `EXPLAIN ANALYZE`; confirm the index is used; the table has no retention policy |

## Limitations to say openly

- The Proxmox backend is tested against a stubbed client only. It has **not** been run against a real node.
- Single instance, single worker, no roles, no rate limiting, no TLS on the API itself.
- No alert delivery (no Alertmanager) and no alert for the API being down.
- The audit table grows without limit.
- Load numbers are from a laptop in fake mode.

## Reading

- FastAPI: https://fastapi.tiangolo.com
- Proxmox VE API viewer: https://pve.proxmox.com/pve-docs/api-viewer/
- Docker multi-stage builds: https://docs.docker.com/build/building/multi-stage/
- GitHub Actions service containers: https://docs.github.com/actions
- Prometheus histograms and alerting rules: https://prometheus.io/docs/practices/histograms/
- Google SRE book, "Monitoring Distributed Systems": https://sre.google/sre-book/monitoring-distributed-systems/
- PostgreSQL indexes and ordering: https://www.postgresql.org/docs/16/indexes-ordering.html
