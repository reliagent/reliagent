"""MCP server: exposes Reliagent to any agent (HolmesGPT, kagent, NVIDIA ops agent, Claude).

All tools are read-only. Install with: pip install "reliagent[mcp]"
"""

from __future__ import annotations

import os
from dataclasses import asdict

from reliagent.engine import collect, diagnose, readiness
from reliagent.readers.prometheus import PrometheusReader


def _reader(prometheus_url: str | None) -> PrometheusReader:
    return PrometheusReader(prometheus_url or os.environ.get("RELIAGENT_PROMETHEUS_URL", "http://localhost:9090"))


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
    def readiness_check(selector: str = "", prometheus_url: str | None = None) -> dict:
        """Run this first. Lists which GPU and inference signals exist for the
        selected workloads, which are missing, and which diagnostic rules can run.
        selector is a PromQL label matcher list, for example namespace="llm"."""
        return readiness(collect(_reader(prometheus_url), selector))

    @mcp.tool(annotations=read_only)
    def diagnose_inference(selector: str = "", prometheus_url: str | None = None) -> dict:
        """Find the root cause of slow or failing LLM inference. Reads inference
        server and GPU signals, evaluates deterministic rules, and returns findings
        with the evidence values, a confidence score and next checks."""
        return diagnose(_reader(prometheus_url), selector)

    @mcp.tool(annotations=read_only)
    def signal_snapshot(selector: str = "", prometheus_url: str | None = None) -> dict:
        """Return the current value of every normalised GPU and inference signal,
        and which engine or exporter supplied it."""
        return {k: asdict(v) for k, v in collect(_reader(prometheus_url), selector).items()}

    return mcp


def run() -> None:
    build().run()
