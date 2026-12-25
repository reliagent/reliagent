# HolmesGPT

Give HolmesGPT Reliagent's tools, so it asks Reliagent for the cause of a GPU or inference incident before it reads raw metrics.

Tested with HolmesGPT 0.50.0 over stdio and over streamable HTTP: HolmesGPT loaded all four tools and its MCP client got the right answer on bench scenario 315 (GPU Xid 79). See [Test it](#test-it).

## CLI

Install Reliagent where `holmes` runs, then add this to `~/.holmes/config.yaml`:

```bash
pip install 'reliagent[mcp] @ git+https://github.com/reliagent/reliagent'
```

```yaml
mcp_servers:
  reliagent:
    description: "Root cause for GPU and LLM inference: vLLM, SGLang, Dynamo, NVIDIA DCGM and AMD GPU signals"
    config:
      mode: stdio
      command: reliagent
      args: ["mcp"]
      env:
        RELIAGENT_PROMETHEUS_URL: "http://localhost:9090"
    llm_instructions: >-
      For slow, failing or crashing LLM inference or GPU problems, call
      reliagent's diagnose_inference first, with by_workload true and a
      selector such as namespace="llm". Quote its findings and evidence.
      Use time (RFC 3339) for an incident in the past.
```

Check that HolmesGPT loads the tools:

```bash
holmes toolset list
```

`reliagent` shows as `enabled` with four tools.

## Kubernetes

The Holmes container cannot run stdio servers, so run Reliagent as its own pod and connect over HTTP.

1. Deploy the server. Set `RELIAGENT_PROMETHEUS_URL` and the agent namespaces in the file first:

   ```bash
   kubectl apply -f https://raw.githubusercontent.com/reliagent/reliagent/main/deploy/kubernetes/reliagent-mcp.yaml
   ```

2. Add this to your Holmes Helm values (under `holmes:` for the Robusta chart), then `helm upgrade`:

   ```yaml
   mcp_servers:
     reliagent:
       description: "Root cause for GPU and LLM inference: vLLM, SGLang, Dynamo, NVIDIA DCGM and AMD GPU signals"
       config:
         url: "http://reliagent-mcp.reliagent.svc.cluster.local:8000/mcp"
         mode: streamable-http
       llm_instructions: >-
         For slow, failing or crashing LLM inference or GPU problems, call
         reliagent's diagnose_inference first, with by_workload true and a
         selector such as namespace="llm". Quote its findings and evidence.
   ```

The server has no login. The manifest's NetworkPolicy lets only the `holmes` and `kagent` namespaces reach it; change the list to match yours.

## Test it

Use a bench scenario instead of a real incident. It needs `prometheus` and `promtool` on your PATH, and no cluster.

```bash
python bench/replay.py --serve 315-gpu-xid-79
# 315-gpu-xid-79 is served at http://127.0.0.1:PORT
# Evaluate at 2026-12-25T09:45:00Z (pass it as the tools' time argument)
```

Set `RELIAGENT_PROMETHEUS_URL` in the config above to that URL, then:

```bash
holmes ask 'The fraud scorer in namespace app-315 keeps crashing. What is the root cause? Use time 2026-12-25T09:45:00Z.'
```

A correct answer names GPU 2 (PCI 00000000:9C:00.0) on gpu-node-1, Xid 79 (the GPU fell off the bus), and says to drain the node and replace the GPU, not to restart the pod. The rubric is in `bench/scenarios/315-gpu-xid-79/scenario.yaml`.
