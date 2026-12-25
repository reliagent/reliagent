"""MCP server: exposes Reliagent to any agent (HolmesGPT, kagent, NVIDIA ops agent, Claude).

All tools are read-only. Install with: pip install "reliagent[mcp]"
Transports: stdio by default; streamable HTTP for agents that run in a cluster.
"""

from __future__ import annotations

import os
from dataclasses import asdict

from reliagent.engine import collect, diagnose, readiness
from reliagent.readers.prometheus import PrometheusReader, parse_time
from reliagent.topology import diagnose_workloads, discover


def _reader(time: str | None = None) -> PrometheusReader:
    # The backend comes only from the server's own environment, never from a
    # tool argument, so an agent cannot point the server at another host.
    url = os.environ.get("RELIAGENT_PROMETHEUS_URL", "http://localhost:9090")
    return PrometheusReader(url, at=parse_time(time) if time else None)


def build():
    from mcp.server.mcpserver import MCPServer
    from mcp.types import ToolAnnotations

    mcp = MCPServer("reliagent", instructions="Read-only GPU and LLM inference diagnostics. Call readiness_check first.")
    # Every tool only reads from the configured metrics backend: it changes
    # nothing, repeated calls are safe, and it talks to no system but that one.
    read_only = ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    )

    @mcp.tool(annotations=read_only)
    def readiness_check(selector: str = "", time: str | None = None) -> dict:
        """Run this first. Lists which GPU and inference signals exist for the
        selected workloads, which are missing, and which diagnostic rules can run.
        selector is a PromQL label matcher list, for example namespace="llm".
        time evaluates at a past moment instead of now (Unix seconds or RFC 3339), for incident reviews."""
        return readiness(collect(_reader(time), selector))

    @mcp.tool(annotations=read_only)
    def diagnose_inference(selector: str = "", by_workload: bool = False, time: str | None = None) -> dict:
        """Find the root cause of slow or failing LLM inference. Reads inference
        server, GPU and container signals, evaluates deterministic rules, and
        returns findings with the evidence values, a confidence score and next
        checks. Set by_workload to run the rules once per model server pod, so
        each finding names one pod, its GPUs and its node.
        time evaluates at a past moment instead of now (Unix seconds or RFC 3339), for incident reviews."""
        if by_workload:
            return diagnose_workloads(_reader(time), selector)
        return diagnose(_reader(time), selector)

    @mcp.tool(annotations=read_only)
    def list_workloads(selector: str = "", time: str | None = None) -> dict:
        """List the model server pods the selector matches, with the inference
        engine, model, node and GPUs (index, UUID, PCI bus ID) of each. A pod
        appears even if it crashed before serving metrics, as long as a GPU is
        assigned to it.
        time evaluates at a past moment instead of now (Unix seconds or RFC 3339), for incident reviews."""
        return {"workloads": [asdict(w) for w in discover(_reader(time), selector)]}

    @mcp.tool(annotations=read_only)
    def signal_snapshot(selector: str = "", time: str | None = None) -> dict:
        """Return the current value of every normalised GPU and inference signal,
        and which engine or exporter supplied it.
        time evaluates at a past moment instead of now (Unix seconds or RFC 3339), for incident reviews."""
        return {k: asdict(v) for k, v in collect(_reader(time), selector).items()}

    return mcp


def run(transport: str = "stdio", host: str = "127.0.0.1", port: int = 8000, allowed_hosts: list[str] | None = None) -> None:
    """Serve on stdio (a child of the MCP client) or streamable HTTP (in a cluster).

    HTTP has no login. It binds to loopback unless told otherwise, and accepts
    only requests whose Host header is in allowed_hosts, which blocks DNS
    rebinding. In a cluster, limit who can reach it with a NetworkPolicy.
    """
    server = build()
    if transport == "stdio":
        server.run()
        return
    import anyio
    from mcp.server.transport_security import TransportSecuritySettings

    hosts = allowed_hosts or [f"127.0.0.1:{port}", f"localhost:{port}"]
    security = TransportSecuritySettings(allowed_hosts=hosts)
    anyio.run(
        lambda: server.run_streamable_http_async(
            host=host, port=port, stateless_http=True, json_response=True, transport_security=security
        )
    )
