# Reliagent Bench

Replayable GPU and LLM inference incidents with known root causes. It scores any AI SRE agent, and it tests Reliagent's own rules.

No public AI SRE benchmark (SREGym, ITBench, ORCA-bench) covers GPU or inference failures today.

## Parts

- `stub/metrics_stub.py`: serves Prometheus metrics from a JSON profile, so a KIND cluster with no GPU looks like a vLLM server or a DCGM exporter. Standard library only. See `stub/README.md`.
- `stub/profiles/`: healthy, queue growing, queue drained, saturated, startup CUDA error, and GPU Xid profiles.
- `scenarios/`: one folder per incident. Planned port of HolmesGPT evals 312 to 315:

| ID | Incident | Root cause |
|---|---|---|
| 312 | Inference queue still growing | Demand above server capacity |
| 313 | Latency spike already drained | Transient burst, now recovered |
| 314 | Model server Pending | GPU product selector matches no node |
| 315 | Model server crash loop | GPU Xid 79 on one GPU |

## Rules for a scenario

- One root cause, stated in the scenario.
- A paired quiet scenario where possible, so agents are scored on false alarms too.
- Runs on a laptop cluster with the stub. A real-GPU variant is optional.
- Format to stay compatible with SREGym and ORCA-bench scoring.
