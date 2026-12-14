// Mixed workload: 80% list VMs, 10% start, 10% stop, with no think time.
import http from "k6/http";
import { check } from "k6";

const BASE = __ENV.BASE_URL || "http://127.0.0.1:8000";
const VUS = Number(__ENV.VUS || 50);
const params = { headers: { "X-API-Key": __ENV.API_KEY } };

// 409 is the correct answer to starting a running VM, so it is not a failure.
http.setResponseCallback(http.expectedStatuses(200, 202, 409));

export const options = {
  stages: [
    { duration: __ENV.RAMP || "30s", target: VUS },
    { duration: __ENV.STEADY || "2m", target: VUS },
  ],
  summaryTrendStats: ["avg", "med", "p(95)", "p(99)", "max"],
};

export default function () {
  const dice = Math.random();
  const vmid = 100 + Math.floor(Math.random() * 10);
  if (dice < 0.8) {
    const res = http.get(`${BASE}/api/v1/vms`, { ...params, tags: { name: "list" } });
    check(res, { "list is 200": (r) => r.status === 200 });
  } else {
    const action = dice < 0.9 ? "start" : "stop";
    const res = http.post(`${BASE}/api/v1/vms/${vmid}/${action}`, null, {
      ...params,
      tags: { name: action },
    });
    check(res, {
      "operation is 202 or 409": (r) => r.status === 202 || r.status === 409,
    });
  }
}

export function handleSummary(data) {
  const m = data.metrics;
  const round = (v) => Math.round(v * 100) / 100;
  const result = {
    virtual_users: VUS,
    duration_s: round(data.state.testRunDurationMs / 1000),
    requests: m.http_reqs.values.count,
    requests_per_s: round(m.http_reqs.values.rate),
    latency_ms_p50: round(m.http_req_duration.values.med),
    latency_ms_p95: round(m.http_req_duration.values["p(95)"]),
    latency_ms_p99: round(m.http_req_duration.values["p(99)"]),
    latency_ms_max: round(m.http_req_duration.values.max),
    failed_request_ratio: m.http_req_failed.values.rate,
    checks_passed: m.checks.values.passes,
    checks_failed: m.checks.values.fails,
  };
  const text = JSON.stringify(result, null, 2) + "\n";
  return { [`/results/k6-run-${__ENV.RUN || 1}.json`]: text, stdout: text };
}
