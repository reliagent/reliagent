"""Command line: reliagent readiness | diagnose | snapshot | workloads | mcp."""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict

from reliagent.engine import collect, diagnose, readiness
from reliagent.readers.prometheus import PrometheusReader, parse_time
from reliagent.topology import diagnose_workloads, discover

DEFAULT_URL = os.environ.get("RELIAGENT_PROMETHEUS_URL", "http://localhost:9090")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="reliagent", description="Root cause for GPU and LLM inference.")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, help_text in [
        ("readiness", "Show which signals exist and which rules can run."),
        ("diagnose", "Evaluate all rules and print findings with evidence."),
        ("snapshot", "Print the raw value of every signal."),
        ("workloads", "List model server pods with their GPUs and node."),
    ]:
        s = sub.add_parser(name, help=help_text)
        s.add_argument("--prometheus", default=DEFAULT_URL, help="Prometheus-compatible base URL.")
        s.add_argument("--selector", default="", help='Label matchers, for example namespace="llm".')
        s.add_argument("--time", type=parse_time, help="Evaluate at this moment instead of now: Unix seconds or RFC 3339.")
        if name == "diagnose":
            s.add_argument("--by-workload", action="store_true", help="Run the rules once per model server pod.")
    m = sub.add_parser("mcp", help="Run the MCP server (stdio by default).")
    m.add_argument("--transport", choices=["stdio", "http"], default="stdio", help="http serves streamable HTTP at /mcp.")
    m.add_argument("--host", default="127.0.0.1", help="HTTP bind address. Default: loopback only.")
    m.add_argument("--port", type=int, default=8000, help="HTTP port.")
    m.add_argument(
        "--allowed-host",
        action="append",
        dest="allowed_hosts",
        help="Host header to accept, such as reliagent-mcp.reliagent:* (repeat). Default: 127.0.0.1 and localhost.",
    )

    args = p.parse_args(argv)
    if args.cmd == "mcp":
        from reliagent.mcp_server import run

        run("stdio" if args.transport == "stdio" else "http", args.host, args.port, args.allowed_hosts)
        return 0

    reader = PrometheusReader(args.prometheus, at=args.time)
    if args.cmd == "readiness":
        out = readiness(collect(reader, args.selector))
    elif args.cmd == "snapshot":
        out = {k: asdict(v) for k, v in collect(reader, args.selector).items()}
    elif args.cmd == "workloads":
        out = [asdict(w) for w in discover(reader, args.selector)]
    elif args.by_workload:
        out = diagnose_workloads(reader, args.selector)
    else:
        out = diagnose(reader, args.selector)
    json.dump(out, sys.stdout, indent=2)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
