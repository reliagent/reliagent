# Reliagent MCP server for agents that run in a cluster (HolmesGPT, kagent).
FROM python:3.12-slim
WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir ".[mcp]" && rm -rf /src
WORKDIR /
USER 10001:10001
EXPOSE 8000
ENTRYPOINT ["reliagent"]
CMD ["mcp", "--transport", "http", "--host", "0.0.0.0", "--port", "8000"]
