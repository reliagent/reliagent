# Reliagent Bench

Replayable GPU and LLM inference incidents with known root causes. It scores any AI SRE agent, and it tests Reliagent's own rules.

The main AI SRE benchmarks (SREGym, ITBench, ORCA-bench) do not cover GPU or inference failures.

## Scenarios

| Scenario | Incident | Root cause | Reliagent rules |
|---|---|---|---|
| `312-queue-growing` | Inference queue keeps growing | Demand above server capacity | `inference.queue_saturation`, `inference.kv_cache_pressure` |
| `313-queue-drained` | Latency spike, already over | A short burst that has recovered | none: scores false alarms |
| `314-gpu-selector` | Model server stuck in Pending | GPU product selector matches no node | none: the cause is in Kubernetes events, not metrics |
| `315-gpu-xid-79` | Model server in a crash loop | One GPU fell off the bus (Xid 79) | `gpu.xid_error` |
| `316-cpu-throttled` | Requests queue while the GPU idles | CPU limit too low: the container is throttled | `cross.cpu_starved_inference`, `cross.queue_with_idle_gpu`, `inference.queue_saturation` |
| `317-concurrency-cap` | Requests queue while the GPU idles | `--max-num-seqs 12` caps concurrency; CPU is fine | `cross.queue_with_idle_gpu`, `inference.queue_saturation` |

312 and 313 are a pair: the same prompt with opposite truths. 316 and 317 are a pair too: identical inference and GPU signals, different causes, so only a rule that reads the host layer can tell them apart. 312 to 315 started as HolmesGPT evals by the same author.

Each folder holds:

- `scenario.yaml`: the root cause, the agent prompt and grading rubric, the metrics replay, and what Reliagent's rules must report.
- `k8s/`: manifests and `setup.sh` / `teardown.sh` to run the incident on a KIND cluster for an agent to investigate.

## Replay: check Reliagent's rules in under a minute

```bash
python bench/replay.py                    # all scenarios
python bench/replay.py 313-queue-drained  # one
python bench/replay.py --show 316-cpu-throttled  # also print each finding
```

No cluster and no waiting. For each scenario, the replay:

1. Renders every target with the metrics stub at each 15-second scrape step of the timeline.
2. Backfills the samples into a fresh Prometheus with `promtool`.
3. Runs `reliagent diagnose` at the moment the question is asked (`--time`), and compares the findings with `reliagent:` in `scenario.yaml`.

It needs `prometheus` and `promtool` on your PATH. CI runs it on every push.

The replay has already caught one bug: the KV cache rule raised a false alarm on 313 after the spike ended, because preemptions were measured over 5 minutes. They are now measured over 2.

## Agent runs on KIND

The `k8s/` scripts deploy the incident for an agent such as HolmesGPT to investigate. They need a disposable KIND or k3d cluster, and refuse to run on any other kubectl context. 314 and 315 add fake GPU labels and capacity to the node, and `teardown.sh` removes them.

```bash
kind create cluster --name reliagent-bench
bench/scenarios/315-gpu-xid-79/k8s/setup.sh
# ask your agent the prompt from scenario.yaml, grade with expected_output
bench/scenarios/315-gpu-xid-79/k8s/teardown.sh
```

312 and 313 wait ten minutes in `setup.sh`, so Prometheus holds the full window the prompt asks about.

## Parts

- `stub/metrics_stub.py`: serves Prometheus metrics from a JSON profile, so a cluster with no GPU looks like a vLLM server or a DCGM exporter. Standard library only. See `stub/README.md`.
- `stub/profiles/`: vLLM (healthy, queue growing, queue drained, saturated, low concurrency, startup CUDA error), DCGM (Xid, underused GPU) and cAdvisor (CPU throttled, CPU normal) profiles.
- `k8s/prometheus.yaml`: the Prometheus deployment the scenarios share.
- `replay.py`: the replay runner above.

## Rules for a scenario

- One root cause, stated in the scenario.
- A paired quiet scenario where possible, so agents and rules are scored on false alarms too.
- Runs on a laptop with the stub. A real-GPU variant is optional.
- `reliagent:` lists every rule that must fire for each selector, and nothing else.
- `workloads:` (optional) lists every model server pod `diagnose --by-workload` must find, its GPU indexes, and the rules that must fire for it.

## Agent path

`python bench/agent_check.py` tests what HolmesGPT and kagent use: it replays scenario 315, starts `reliagent mcp --transport http`, connects as an MCP client and checks the per-workload answer. It also checks that a forged Host header is refused. CI runs it on every push.

`python bench/replay.py --serve <scenario>` keeps one scenario's Prometheus running and prints the time to evaluate at, so you can point a real agent at it.
