# Metric sources

Where each metric name in `src/reliagent/catalog/signals.yaml` is defined upstream.
Checked on 2026-12-20 against the default branch of each project.
Recheck when an engine or exporter ships a major release.

## vLLM

Source: [`vllm/v1/metrics/loggers.py`](https://github.com/vllm-project/vllm/blob/210f14df57/vllm/v1/metrics/loggers.py) at `210f14df57`.

| Catalog signal | Metric | Type | Unit |
|---|---|---|---|
| inference.queue_waiting | `vllm:num_requests_waiting` | gauge | requests |
| inference.requests_running | `vllm:num_requests_running` | gauge | requests |
| inference.ttft_p95_seconds | `vllm:time_to_first_token_seconds` | histogram | seconds |
| inference.queue_time_p95_seconds | `vllm:request_queue_time_seconds` | histogram | seconds |
| inference.kv_cache_usage | `vllm:kv_cache_usage_perc` | gauge | 0 to 1 ("1 means 100 percent") |
| inference.preemptions_per_second | `vllm:num_preemptions` | counter, exposed as `_total` | requests |
| inference.success_per_second | `vllm:request_success` | counter, exposed as `_total` | requests |

`vllm:gpu_cache_usage_perc` is no longer defined in vLLM v1. The catalog keeps it as the `vllm-legacy` candidate for older deployments.

## SGLang

Source: [`python/sglang/srt/observability/metrics_collector.py`](https://github.com/sgl-project/sglang/blob/a0867fb934/python/sglang/srt/observability/metrics_collector.py) at `a0867fb934`.

| Catalog signal | Metric | Type | Unit |
|---|---|---|---|
| inference.queue_waiting | `sglang:num_queue_reqs` | gauge | requests |
| inference.requests_running | `sglang:num_running_reqs` | gauge | requests |
| inference.ttft_p95_seconds | `sglang:time_to_first_token_seconds` | histogram | seconds |
| inference.kv_cache_usage | `sglang:token_usage` | gauge | 0 to 1 |

- `token_usage` is used tokens divided by pool capacity, rounded to two places (`scheduler_components/pool_stats_observer.py`).
- The TTFT histogram has an extra `is_streaming` label. `sum by (le)` aggregates across it.

## NVIDIA Dynamo

Source: [`lib/metrics/src/prometheus_names.rs`](https://github.com/ai-dynamo/dynamo/blob/3cbb38faa2/lib/metrics/src/prometheus_names.rs) at `3cbb38faa2`.

| Catalog signal | Metric | Type | Unit |
|---|---|---|---|
| inference.ttft_p95_seconds | `dynamo_frontend_time_to_first_token_seconds` | histogram | seconds |
| inference.kv_cache_usage | `dynamo_component_gpu_cache_usage_percent` | gauge | 0 to 1 |

- Despite `_percent` in the name, the value is 0 to 1. The definition in `lib/backends/common/src/metrics.rs` and the metrics reference both say "(0.0-1.0)". The Grafana dashboard doc calls it 0 to 100; that describes the panel display, not the metric.
- The older `dynamo_component_kvstats_gpu_cache_usage_percent` was removed (dynamo PR #5704).
- Only decode workers expose the cache metric in disaggregated mode.

## AMD Device Metrics Exporter

Source: [`pkg/amdgpu/gpuagent/gpuagent_gpu_metrics.go`](https://github.com/ROCm/device-metrics-exporter/blob/591280724f/pkg/amdgpu/gpuagent/gpuagent_gpu_metrics.go) at `591280724f`.

| Catalog signal | Metric | Type | Unit |
|---|---|---|---|
| gpu.utilisation_percent | `gpu_gfx_activity` | gauge | 0 to 100 |

- Supported on MI2xx, MI3xx and Radeon. In partitioned mode only the primary partition (`partition_id=0`) reports it.

## cAdvisor (kubelet)

Source: [`docs/storage/prometheus.md`](https://github.com/google/cadvisor/blob/e7ac1ef01e/docs/storage/prometheus.md) at `e7ac1ef01e`.

| Catalog signal | Metric | Type | Unit |
|---|---|---|---|
| host.cpu_throttled_ratio | `container_cpu_cfs_throttled_periods_total` / `container_cpu_cfs_periods_total` | counters | 0 to 1 |

- Only containers with a CPU limit report CFS periods, so the signal is missing, not zero, for containers without one.
- The query drops the pod-level series (`container=""`) and the pause container (`container="POD"`).

## NVIDIA DCGM exporter

`DCGM_FI_DEV_GPU_UTIL`, `DCGM_FI_DEV_FB_USED`, `DCGM_FI_DEV_FB_FREE`, `DCGM_FI_DEV_XID_ERRORS` and `DCGM_FI_DEV_GPU_TEMP` are standard DCGM field names in the exporter's default counters. They were not rechecked in this pass.
