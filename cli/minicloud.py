#!/usr/bin/env python3
"""Command-line client. Reads MINICLOUD_API_URL and MINICLOUD_API_KEY."""

import argparse
import os
import sys

import requests

DEFAULT_URL = "http://127.0.0.1:8000"


class CLIError(Exception):
    pass


def call(method: str, path: str, **kwargs) -> dict:
    key = os.environ.get("MINICLOUD_API_KEY")
    if not key:
        raise CLIError("set MINICLOUD_API_KEY")
    url = os.environ.get("MINICLOUD_API_URL", DEFAULT_URL).rstrip("/") + path
    try:
        response = requests.request(method, url, headers={"X-API-Key": key}, timeout=15, **kwargs)
        body = response.json()
    except requests.RequestException as exc:
        raise CLIError(f"cannot reach the API at {url}: {exc.__class__.__name__}") from exc
    if not response.ok:
        error = body.get("error", {})
        raise CLIError(
            f"{response.status_code} {error.get('code')}: {error.get('message')} "
            f"(request {error.get('request_id')})"
        )
    return body


def show_vms(args) -> None:
    print(f"{'ID':<8}{'NAME':<20}{'STATUS':<10}{'CPUS':<6}MEMORY_MB")
    for vm in call("GET", "/api/v1/vms")["vms"]:
        print(f"{vm['vmid']:<8}{vm['name']:<20}{vm['status']:<10}{vm['cpus']:<6}{vm['memory_mb']}")


def operate(args) -> None:
    result = call("POST", f"/api/v1/vms/{args.vmid}/{args.command}")
    print(f"{args.command} accepted for VM {args.vmid} (operation {result['operation_id']})")


def history(args) -> None:
    params = {"limit": args.limit}
    if args.vmid is not None:
        params["vmid"] = args.vmid
    for op in call("GET", "/api/v1/operations", params=params)["operations"]:
        print(
            f"{op['id']:<8}{op['requested_at']:<34}{op['vmid']:<8}{op['action']:<7}"
            f"{op['status']:<10}{op['error'] or ''}"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="minicloud", description="Mini Cloud client")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="list VMs").set_defaults(run=show_vms)
    for name in ("start", "stop"):
        sub = commands.add_parser(name, help=f"{name} a VM")
        sub.add_argument("vmid", type=int)
        sub.set_defaults(run=operate)
    sub = commands.add_parser("operations", help="show the audit log")
    sub.add_argument("--vmid", type=int)
    sub.add_argument("--limit", type=int, default=20)
    sub.set_defaults(run=history)

    args = parser.parse_args(argv)
    try:
        args.run(args)
    except CLIError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
