"""MCP server tests: tool list, safety hints and each tool by name. No Prometheus needed."""

import json

import anyio
import pytest

pytest.importorskip("mcp")

from reliagent import mcp_server

TOOLS = {"readiness_check", "diagnose_inference", "signal_snapshot"}

# The idle-GPU case from the engine tests: a long queue on a mostly idle GPU.
QUEUE_IDLE_GPU = {
    "vllm:num_requests_waiting": 212,
    "vllm:num_requests_running": 8,
    "DCGM_FI_DEV_GPU_UTIL": 12,
}


class FakeReader:
    def __init__(self, values):
        self.values = values

    def query(self, promql):
        for metric, value in self.values.items():
            if metric in promql:
                return value
        return None


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(mcp_server, "_reader", lambda url: FakeReader(QUEUE_IDLE_GPU))
    return mcp_server.build()


def call(server, name, **arguments):
    result = anyio.run(server.call_tool, name, arguments)
    assert not result.is_error, result.content
    return json.loads(result.content[0].text)


def test_tools_are_declared_read_only_with_all_four_hints(server):
    tools = anyio.run(server.list_tools)
    assert {t.name for t in tools} == TOOLS
    for tool in tools:
        hints = tool.annotations
        assert hints.read_only_hint is True, tool.name
        assert hints.destructive_hint is False, tool.name
        assert hints.idempotent_hint is True, tool.name
        assert hints.open_world_hint is False, tool.name


def test_readiness_check_reports_present_signals(server):
    out = call(server, "readiness_check", selector='namespace="llm"')
    assert "inference.queue_waiting" in json.dumps(out)


def test_diagnose_inference_finds_queue_with_idle_gpu(server):
    out = call(server, "diagnose_inference", selector='namespace="llm"')
    assert "cross.queue_with_idle_gpu" in json.dumps(out)


def test_signal_snapshot_returns_values_and_sources(server):
    out = call(server, "signal_snapshot")
    assert out["inference.queue_waiting"] == {"signal": "inference.queue_waiting", "value": 212, "source": "vllm"}
