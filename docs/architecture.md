# Architecture

## Position

Reliagent is the root-cause layer for GPU and LLM inference. It sits between the telemetry a customer already collects and the agent or engineer who investigates.

It does not build:

- an AI SRE agent (HolmesGPT, NVIDIA AI Factory Ops Agent, OpenSRE exist),
- an observability backend (Prometheus, Grafana, OpenObserve exist),
- GPU node health checks (GPUd, NVSentinel, HolmesGPT remediation MCP exist),
- eBPF or CUDA probes (OBI, OpenLIT exist).

It builds the part none of them have: per-request correlation across kernel, GPU, inference engine and agent, with a public benchmark to prove it.

## Layers

```
Sources (existing tools, not ours)
  DCGM / AMD exporters, GPUd / NVSentinel (Xid), OBI (eBPF, CUDA),
  vLLM / SGLang / Triton / KServe / Ray Serve / Dynamo / llm-d metrics,
  OTel GenAI traces, Kubernetes events
        |
1. Readers         query the customer's backend. Prometheus first.
        |          Optional collection kit (OTel Collector chart) for gaps.
2. Signal catalog  one normalised name per signal, candidate queries per engine.
        |
3. Topology        pod -> engine -> GPU UUID -> node (built); request -> pod via traces (planned)
        |
4. Rule engine     rules as data, deterministic, evidence and confidence.
        |          Readiness check before every diagnosis.
5. Interfaces      MCP server, CLI, HolmesGPT toolset, kagent ToolServer   (MCP and CLI today)
        |
6. Benchmark       replayable incidents, metrics stub, fault injection, scoring
```

## Design rules

1. **Deterministic first, LLM optional.** Rules produce findings. An LLM may explain them. This keeps results repeatable, works with small local models, and runs air-gapped.
2. **Read-only.** No tool changes anything. Remediation, when added, sits behind policy and human approval in the enterprise edition.
3. **Engine-neutral.** Rules never name a raw metric. The catalog absorbs version drift.
4. **Every rule has a test.** A benchmark scenario where it fires and one where it stays quiet.

## Open core

| Open source | Enterprise (later) |
|---|---|
| Readers, catalog, rules, readiness, MCP server, agent toolsets, benchmark, air-gapped mode | Signed offline bundle, SSO and RBAC, audit log, approval-gated remediation, multi-tenant GPU cloud views, private benchmark packs, support |

## Roadmap

| When | Deliverable |
|---|---|
| Jan 2027 | Port HolmesGPT evals 312 to 315 into `bench/`. vLLM and Dynamo signals. Readiness. MCP v0.1 |
| Feb to Mar 2027 | Topology and per-request correlation. About ten rules. Cross-layer scenario: CPU contention on the vLLM driver thread. Validate on real GPUs. HolmesGPT, kagent and NVIDIA ops-agent integrations |
| Apr 2027 | Version 1.0. Stable rule format. Benchmark scores across models. Scenarios contributed to SREGym |
