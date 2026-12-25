# kagent

Give a kagent agent Reliagent's tools. Written for kagent 1.1 (`api.kagent.dev/v1alpha3`), where MCP servers are `RemoteMCPServer` resources. Older kagent releases used a `ToolServer` kind, which is gone.

## 1. Deploy the server

Set `RELIAGENT_PROMETHEUS_URL` and the agent namespaces in the file first:

```bash
kubectl apply -f https://raw.githubusercontent.com/reliagent/reliagent/main/deploy/kubernetes/reliagent-mcp.yaml
```

The server has no login. The manifest's NetworkPolicy lets only the `holmes` and `kagent` namespaces reach it.

## 2. Register it and add an agent

```yaml
apiVersion: api.kagent.dev/v1alpha3
kind: RemoteMCPServer
metadata:
  name: reliagent
  namespace: kagent
spec:
  description: Root cause for GPU and LLM inference. Read-only.
  url: http://reliagent-mcp.reliagent.svc.cluster.local:8000/mcp
  protocol: STREAMABLE_HTTP
---
apiVersion: api.kagent.dev/v1alpha3
kind: AgentTemplate
metadata:
  name: inference-sre
  namespace: kagent
spec:
  description: Finds the root cause of slow, failing or crashing LLM inference.
  modelConfig:
    name: default-model-config
  systemPrompt: |
    You investigate GPU and LLM inference incidents in Kubernetes.
    Call diagnose_inference first, with by_workload true and a selector such
    as namespace="llm". Report each finding with its evidence and next checks.
    If it returns no findings, call readiness_check to see which signals are
    missing before you guess. Use time (RFC 3339) for a past incident.
  tools:
    - mcp:
        server:
          kind: RemoteMCPServer
          name: reliagent
        tools: [readiness_check, diagnose_inference, list_workloads, signal_snapshot]
---
apiVersion: api.kagent.dev/v1alpha3
kind: Agent
metadata:
  name: inference-sre
  namespace: kagent
spec:
  harnessRef:
    name: kagent-default
  template:
    ref:
      name: inference-sre
```

`default-model-config` and `kagent-default` are the names the kagent Helm chart creates. Use yours if you renamed them.

Check that kagent found the tools:

```bash
kubectl get remotemcpserver reliagent -n kagent -o jsonpath='{.status.discoveredTools[*].name}'
```

## Test it

These manifests validate against the kagent 1.1.1 CRD schemas. kagent connects with streamable HTTP, the same path `bench/agent_check.py` tests on every commit: it starts the server, connects as an MCP client and checks the answer on scenario 315.

To try it in a cluster, apply scenario 315 with `bench/scenarios/315-gpu-xid-79/k8s/setup.sh` on a KIND or k3d cluster, point `RELIAGENT_PROMETHEUS_URL` at that scenario's Prometheus, then ask the agent: "The fraud scorer in namespace app-315 keeps crashing. What is the root cause?" The rubric is in `bench/scenarios/315-gpu-xid-79/scenario.yaml`.
