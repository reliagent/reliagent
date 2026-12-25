"""Read-only reader for any Prometheus-compatible HTTP API.

Works with Prometheus, Thanos, Mimir, VictoriaMetrics and OpenObserve's
PromQL endpoint. Uses the standard library only, so it runs air-gapped
with no extra packages.
"""

from __future__ import annotations

import json
import math
import urllib.parse
import urllib.request
from datetime import datetime


class PrometheusReader:
    def __init__(
        self,
        base_url: str,
        timeout: float = 10.0,
        headers: dict[str, str] | None = None,
        at: float | None = None,
    ):
        """at: Unix time to evaluate every query at. None means now.
        Use it to diagnose an incident after it happened."""
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.headers = headers or {}
        self.at = at

    def query(self, promql: str) -> float | None:
        """Run an instant query. Return the first value, or None if empty."""
        result = self._instant(promql)
        if not result:
            return None
        # An aggregated query returns one series: [timestamp, "value"].
        value = float(result[0]["value"][1])
        # histogram_quantile returns NaN when there were no observations.
        return None if math.isnan(value) else value

    def series(self, promql: str) -> list[tuple[dict[str, str], float]]:
        """Run an instant query. Return every series as (labels, value)."""
        out = []
        for r in self._instant(promql):
            value = float(r["value"][1])
            if not math.isnan(value):
                out.append((r.get("metric", {}), value))
        return out

    def _instant(self, promql: str) -> list[dict]:
        params = {"query": promql}
        if self.at is not None:
            params["time"] = f"{self.at:.3f}"
        url = f"{self.base_url}/api/v1/query?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers=self.headers)
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            body = json.load(resp)
        if body.get("status") != "success":
            raise RuntimeError(f"Prometheus error: {body.get('error', body)}")
        return body["data"]["result"]


def parse_time(value: str | float) -> float:
    """Unix seconds or RFC 3339, such as 2026-12-20T10:00:00Z, to Unix seconds."""
    try:
        return float(value)
    except ValueError:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
