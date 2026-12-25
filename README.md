# Reliagent

Root cause for GPU and LLM inference. Open source. Runs air-gapped.

Reliagent reads the telemetry you already collect and explains why an inference service is slow or failing. It joins inference-server signals (queue, time to first token, KV cache, preemptions) with GPU signals (utilisation, memory, Xid faults) and names the layer where the cause sits.

It is not an agent and not an observability backend. It gives agents and engineers the GPU and inference knowledge they lack:

- **Deterministic rules.** Every finding comes with its evidence values and a confidence score. No LLM is needed, so results repeat and run offline.
- **Engine-neutral signals.** Rules use normalised names such as `inference.queue_waiting`. The catalog maps them to vLLM, SGLang, Dynamo, DCGM and AMD metrics.
- **Readiness check.** Before any diagnosis, Reliagent reports which signals exist and which rules can run.
- **Works with your agent.** An MCP server exposes the tools to HolmesGPT, kagent, NVIDIA's ops agent, Claude and others.
- **Benchmark.** Replayable GPU and inference incidents with known root causes, to score any AI SRE agent.

Status: early development. The interfaces will change.

## Quick start

```bash
pip install -e ".[mcp]"

# Which GPU and inference signals does my Prometheus have?
reliagent readiness --prometheus http://prometheus:9090 --selector 'namespace="llm"'

# Why is inference slow?
reliagent diagnose --prometheus http://prometheus:9090 --selector 'namespace="llm"'

# Which model servers run here, on which GPUs and nodes?
reliagent workloads --prometheus http://prometheus:9090 --selector 'namespace="llm"'

# Run the rules once per model server, so each finding names one pod and its GPUs
reliagent diagnose --prometheus http://prometheus:9090 --selector 'namespace="llm"' --by-workload

# Why was it slow at 10:00 UTC?
reliagent diagnose --prometheus http://prometheus:9090 --selector 'namespace="llm"' --time 2026-12-20T10:00:00Z

# Serve the tools to an agent over MCP (stdio)
RELIAGENT_PROMETHEUS_URL=http://prometheus:9090 reliagent mcp
```

## MCP server

Four tools, all read-only: `readiness_check`, `diagnose_inference` (with `by_workload` to scope findings per model server), `list_workloads` and `signal_snapshot`. Each declares `readOnlyHint: true`, `destructiveHint: false`, `idempotentHint: true` and `openWorldHint: false`. They only send PromQL queries to your metrics backend.

| Environment variable | Default | Purpose |
|---|---|---|
| `RELIAGENT_PROMETHEUS_URL` | `http://localhost:9090` | Prometheus-compatible API to query |

Tools take no backend address: the server queries only `RELIAGENT_PROMETHEUS_URL`, so an agent cannot point it at another host. By default the transport is stdio: the server runs on your machine as a child of your MCP client, so it has no network listener, login or rate limit of its own. Access control is your Prometheus endpoint's. It sends no telemetry; see [PRIVACY.md](PRIVACY.md).

The server reads no other environment variables. `PORT`, `SERVED_MODEL_NAME`, `PROFILE_PATH` and `NODE_NAME` belong to the benchmark stub in `bench/stub/`, not the server.

For agents that run in a cluster, serve streamable HTTP instead: `reliagent mcp --transport http`. It binds to loopback unless you pass `--host`, and refuses requests whose Host header is not in `--allowed-host`, which blocks DNS rebinding. HTTP has no login: limit who can reach it with a NetworkPolicy, as [`deploy/kubernetes/reliagent-mcp.yaml`](deploy/kubernetes/reliagent-mcp.yaml) does.

Every tool also takes an optional `time` (Unix seconds or RFC 3339) to evaluate a past moment, for incident reviews.

Agent setup guides: [HolmesGPT](docs/integrations/holmesgpt.md) and [kagent](docs/integrations/kagent.md).

Client configuration:

```json
{
  "mcpServers": {
    "reliagent": {
      "command": "reliagent",
      "args": ["mcp"],
      "env": {"RELIAGENT_PROMETHEUS_URL": "http://prometheus:9090"}
    }
  }
}
```

## Layout

| Path | What it holds |
|---|---|
| `src/reliagent/catalog/signals.yaml` | Normalised signals and the PromQL to read each one, per engine |
| `src/reliagent/rulepacks/*.yaml` | Diagnostic rules as data: inference, GPU and cross-layer |
| `src/reliagent/engine.py` | Collect, readiness and rule evaluation |
| `src/reliagent/readers/` | Backends. Prometheus-compatible today |
| `src/reliagent/mcp_server.py` | Read-only MCP tools for agents |
| `bench/` | Incident benchmark: metrics stub, profiles and scenarios |
| `docs/architecture.md` | Design and roadmap |

## Add a rule

Rules are YAML. A rule fires when all its conditions hold:

```yaml
- id: inference.queue_saturation
  layer: inference
  title: Requests are queuing in the inference server
  when:
    - {signal: inference.queue_waiting, op: gt, value: 10}
    - {signal: inference.ttft_p95_seconds, op: gt, value: 2}
  evidence: [inference.queue_waiting, inference.ttft_p95_seconds]
  explanation: More requests arrive than the server can start.
```

Every rule needs a benchmark scenario that proves it fires, and one that proves it stays quiet.

[![M8ven Score](https://m8ven.ai/badge/mcp/reliagent-reliagent-dmehfy?v=b2a399b4392c00c1f5c2a7fbec43115d)](https://m8ven.ai/mcp/reliagent-reliagent-dmehfy?s=readme)

## Licence

Apache License 2.0. See [LICENSE](LICENSE).
