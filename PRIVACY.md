# Privacy policy

Last updated: 26 December 2026

Reliagent is open-source software that you run yourself. This policy covers the Reliagent CLI and MCP server, and the website reliagent.io.

## The software collects nothing

- Reliagent sends no telemetry, analytics, crash reports or usage data to anyone.
- It makes one kind of network call: read-only PromQL queries to the Prometheus-compatible API you configure (`RELIAGENT_PROMETHEUS_URL`, default `http://localhost:9090`).
- It stores nothing. Query results stay in memory for the length of one request and go back to you or your agent.
- It uses no LLM and calls no external AI service.

When you connect Reliagent to an AI agent over MCP, the agent and its provider receive the tool results, under that agent's own privacy terms.

## The website

reliagent.io is a static page with no cookies, analytics or tracking scripts. The hosting provider keeps standard web server logs, such as IP address, time and requested page, for security and operations.

## Contact

Questions about this policy: hello@reliagent.io
