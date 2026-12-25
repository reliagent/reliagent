#!/usr/bin/env python3
"""End-to-end check of the path agents use: MCP over streamable HTTP.

Replays one scenario into a temporary Prometheus, starts `reliagent mcp
--transport http` against it, connects as an MCP client the way HolmesGPT
(streamable-http) and kagent (RemoteMCPServer) do, and checks the answer
against the scenario's `workloads:` expectations.

Usage: python bench/agent_check.py [scenario]   (default 315-gpu-xid-79)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

import anyio
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from replay import BENCH, free_port, replayed

TOOLS = {"readiness_check", "diagnose_inference", "list_workloads", "signal_snapshot"}


def start_server(prometheus: str) -> tuple[subprocess.Popen, str]:
    port = free_port()
    env = {**os.environ, "RELIAGENT_PROMETHEUS_URL": prometheus}
    cmd = [sys.executable, "-m", "reliagent.cli", "mcp", "--transport", "http", "--port", str(port)]
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    url = f"http://127.0.0.1:{port}/mcp"
    for _ in range(100):
        try:
            urllib.request.urlopen(url, timeout=1)
        except urllib.error.HTTPError:
            return proc, url  # it answers: a bare GET is refused, which is fine
        except OSError:
            time.sleep(0.1)
    proc.terminate()
    raise RuntimeError(proc.stderr.read().decode())


def forged_host_refused(url: str) -> bool:
    """A request whose Host header is not allowed (DNS rebinding) must be refused."""
    req = urllib.request.Request(url, data=b"{}", method="POST", headers={"Host": "attacker.example", "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=5)
    except urllib.error.HTTPError as e:
        return e.code == 421
    return False


async def check(url: str, scenario: dict, at: int) -> bool:
    stamp = datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ok = forged_host_refused(url)
    print(f"  {'PASS' if ok else 'FAIL'}  forged Host header refused")
    async with streamable_http_client(url) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = {t.name: t for t in (await session.list_tools()).tools}
        hints_ok = set(tools) == TOOLS and all(
            t.annotations.read_only_hint and not t.annotations.destructive_hint for t in tools.values()
        )
        ok &= hints_ok
        print(f"  {'PASS' if hints_ok else 'FAIL'}  tools over HTTP: {sorted(tools)}")
        for want in scenario.get("workloads", []):
            args = {"selector": want["selector"], "by_workload": True, "time": stamp}
            result = await session.call_tool("diagnose_inference", args)
            out = json.loads(result.content[0].text)
            got = {
                w["pod"]: {"gpus": [g["index"] for g in w["gpus"]], "fires": sorted(f["rule"] for f in w["findings"])}
                for w in out["workloads"]
            }
            expect = {p: {"gpus": e["gpus"], "fires": sorted(e["fires"])} for p, e in want["expect"].items()}
            passed = got == expect
            ok &= passed
            print(f"  {'PASS' if passed else 'FAIL'}  diagnose_inference by workload, {want['selector'] or '(no selector)'}")
            for pod in sorted(set(got) | set(expect)):
                print(f"        {pod}: expected {expect.get(pod)}, got {got.get(pod)}")
    return ok


def main(argv: list[str]) -> int:
    name = argv[0] if argv else "315-gpu-xid-79"
    print(name)
    with replayed(BENCH / "scenarios" / name) as (scenario, prometheus, at):
        proc, url = start_server(prometheus)
        try:
            ok = anyio.run(check, url, scenario, at)
        finally:
            proc.terminate()
            proc.wait(timeout=10)
    print("agent path passes" if ok else "agent path FAILS")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
