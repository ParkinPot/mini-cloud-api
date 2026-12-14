"""Prometheus metrics. Each app instance has its own registry, so tests stay independent."""

from prometheus_client import CollectorRegistry, Counter, Histogram

# Finer than the client's defaults below 100 ms, where this API normally answers.
BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


class Metrics:
    def __init__(self) -> None:
        self.registry = CollectorRegistry()
        self.requests = Counter(
            "minicloud_http_requests_total",
            "HTTP requests",
            ["method", "route", "status"],
            registry=self.registry,
        )
        self.latency = Histogram(
            "minicloud_http_request_duration_seconds",
            "HTTP request latency",
            ["method", "route", "status"],
            buckets=BUCKETS,
            registry=self.registry,
        )
        self.backend_latency = Histogram(
            "minicloud_backend_call_duration_seconds",
            "Time spent in calls to the VM backend",
            ["operation", "outcome"],
            buckets=BUCKETS,
            registry=self.registry,
        )
        self.vm_operations = Counter(
            "minicloud_vm_operations_total",
            "VM start and stop attempts",
            ["action", "result"],
            registry=self.registry,
        )
