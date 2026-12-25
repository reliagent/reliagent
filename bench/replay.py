#!/usr/bin/env python3
"""Replay bench scenarios through a real Prometheus and check Reliagent's rules.

No cluster and no waiting. For each scenario, the metrics stub renders every
target at each scrape step of the timeline. The samples are backfilled into a
fresh Prometheus TSDB with `promtool`, then Reliagent runs at the moment the
scenario's question is asked and its findings are compared with `reliagent:`
in scenario.yaml.

Needs `prometheus` and `promtool` on PATH, and Reliagent installed.

Usage:
  python bench/replay.py                    # every scenario
  python bench/replay.py 312-queue-growing  # one or more by folder name
  python bench/replay.py --show 316-cpu-throttled  # also print the findings
"""

from __future__ import annotations

import argparse
import contextlib
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import yaml

from reliagent.engine import diagnose
from reliagent.readers.prometheus import PrometheusReader
from reliagent.topology import diagnose_workloads

BENCH = Path(__file__).resolve().parent
STUB = BENCH / "stub" / "metrics_stub.py"
PROFILES = BENCH / "stub" / "profiles"
SCRAPE_STEP = 15  # seconds, as in the scenarios' Prometheus config
SAMPLE = re.compile(r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{(.*)\})?\s+(\S+)$")
LABEL = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)="((?:[^"\\]|\\.)*)"')


def render(target: dict, at: int) -> str:
    """The stub's /metrics output for one target, `at` seconds after start."""
    cmd = [sys.executable, "-I", str(STUB), "--profile", str(PROFILES / target["profile"]), "--render", "--at", str(at)]
    if target.get("model"):
        cmd += ["--served-model-name", target["model"]]
    env = {**os.environ, **{k: str(v) for k, v in target.get("env", {}).items()}}
    return subprocess.run(cmd, env=env, check=True, capture_output=True, text=True).stdout


def attach(exported: dict[str, str], target: dict) -> dict[str, str]:
    """Labels as Prometheus stores them after a scrape with honor_labels off:
    empty labels drop, and a target label wins over an exported one, which is
    kept as exported_<name>."""
    labels = {k: v for k, v in exported.items() if v != ""}
    target_labels = {
        "job": target["job"],
        "instance": f"{target['labels'].get('service', target['job'])}:8000",
        **target["labels"],
    }
    for key, value in target_labels.items():
        if key in labels and labels[key] != value:
            labels[f"exported_{key}"] = labels.pop(key)
        labels[key] = value
    return labels


def openmetrics(scenario: dict, start: int) -> str:
    """Every sample of the timeline, grouped per metric name, as OpenMetrics."""
    duration = scenario["replay"]["duration_seconds"]
    families: dict[str, list[str]] = {}
    for at in range(0, duration + 1, SCRAPE_STEP):
        for target in scenario["replay"]["targets"]:
            for line in render(target, at).splitlines():
                m = SAMPLE.match(line)
                if not m or line.startswith("#"):
                    continue
                name, raw_labels, value = m.groups()
                labels = attach(dict(LABEL.findall(raw_labels or "")), target)
                body = ",".join(f'{k}="{v}"' for k, v in sorted(labels.items()))
                families.setdefault(name, []).append(f"{name}{{{body}}} {value} {start + at}")
    out = []
    for name, samples in families.items():
        out.append(f"# TYPE {name} unknown")
        out.extend(samples)
    out.append("# EOF")
    return "\n".join(out) + "\n"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_prometheus(data: Path, workdir: Path) -> tuple[subprocess.Popen, str]:
    config = workdir / "prometheus.yml"
    config.write_text("global:\n  scrape_interval: 15s\n")
    port = free_port()
    proc = subprocess.Popen(
        [
            "prometheus",
            f"--config.file={config}",
            f"--storage.tsdb.path={data}",
            "--storage.tsdb.retention.time=30d",
            f"--web.listen-address=127.0.0.1:{port}",
        ],
        stdout=subprocess.DEVNULL,
        stderr=(workdir / "prometheus.log").open("w"),
    )
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            with urllib.request.urlopen(f"{url}/-/ready", timeout=1) as r:
                if r.status == 200:
                    return proc, url
        except OSError:
            time.sleep(0.2)
    proc.terminate()
    raise RuntimeError(f"Prometheus did not start; see {workdir / 'prometheus.log'}")


@contextlib.contextmanager
def replayed(folder: Path) -> Iterator[tuple[dict, str, int]]:
    """Backfill one scenario into a temporary Prometheus.

    Yields the scenario, the Prometheus URL and the moment to evaluate at.
    """
    scenario = yaml.safe_load((folder / "scenario.yaml").read_text())
    duration = scenario["replay"]["duration_seconds"]
    # Three hours back keeps every sample clear of the TSDB head block.
    start = int(time.time()) // 60 * 60 - 3 * 3600
    with tempfile.TemporaryDirectory(prefix=f"reliagent-{scenario['id']}-") as tmp:
        work = Path(tmp)
        (work / "samples.om").write_text(openmetrics(scenario, start))
        subprocess.run(
            ["promtool", "tsdb", "create-blocks-from", "openmetrics", str(work / "samples.om"), str(work / "data")],
            check=True,
            capture_output=True,
        )
        proc, url = start_prometheus(work / "data", work)
        try:
            yield scenario, url, start + duration
        finally:
            proc.terminate()
            proc.wait(timeout=10)


def run_scenario(folder: Path, show: bool = False) -> bool:
    ok = True
    with replayed(folder) as (scenario, url, at):
        reader = PrometheusReader(url, at=at)
        for check in scenario["reliagent"]:
            findings = diagnose(reader, check["selector"])["findings"]
            fired = sorted(f["rule"] for f in findings)
            want = sorted(check["fires"])
            passed = fired == want
            ok &= passed
            mark = "PASS" if passed else "FAIL"
            print(f"  {mark}  {check['selector']}")
            print(f"        expected {want or 'no findings'}, got {fired or 'no findings'}")
            if show:
                for f in findings:
                    print(f"        - {f['rule']}: {f['title']}")
                    print(f"          {f['explanation'].strip()}")
                    print(f"          evidence: {f['evidence']}")
        for check in scenario.get("workloads", []):
            ok &= check_workloads(reader, check, show)
    return ok


def serve(folder: Path) -> int:
    """Keep one scenario's Prometheus running, to point an agent at it."""
    with replayed(folder) as (scenario, url, at):
        stamp = datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        print(f"{scenario['id']} is served at {url}")
        print(f"Evaluate at {stamp} (pass it as the tools' time argument). Ctrl-C stops.")
        sys.stdout.flush()
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
    return 0


def check_workloads(reader: PrometheusReader, check: dict, show: bool) -> bool:
    """Per-workload diagnosis: the right pods, their GPUs, and each pod's findings."""
    got = {
        w["pod"]: {"gpus": [g["index"] for g in w["gpus"]], "fires": sorted(f["rule"] for f in w["findings"]), "node": w["node"]}
        for w in diagnose_workloads(reader, check["selector"])["workloads"]
    }
    want = {pod: {"gpus": e["gpus"], "fires": sorted(e["fires"])} for pod, e in check["expect"].items()}
    passed = set(got) == set(want) and all(got[p]["gpus"] == want[p]["gpus"] and got[p]["fires"] == want[p]["fires"] for p in want)
    print(f"  {'PASS' if passed else 'FAIL'}  by workload: {check['selector'] or '(no selector)'}")
    for pod in sorted(set(got) | set(want)):
        g, w = got.get(pod), want.get(pod)
        print(f"        {pod}: expected {w and (w['gpus'], w['fires'])}, got {g and (g['gpus'], g['fires'])}")
        if show and g:
            print(f"          node {g['node']}, GPUs {g['gpus']}")
    return passed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("scenarios", nargs="*", help="scenario folder names; default all")
    parser.add_argument("--show", action="store_true", help="print each finding's explanation and evidence")
    parser.add_argument("--serve", action="store_true", help="keep one scenario's Prometheus running for an agent")
    args = parser.parse_args(argv)
    for tool in ("prometheus", "promtool"):
        if not shutil.which(tool):
            print(f"{tool} not found on PATH", file=sys.stderr)
            return 2
    if args.serve:
        if len(args.scenarios) != 1:
            print("--serve takes exactly one scenario", file=sys.stderr)
            return 2
        return serve(BENCH / "scenarios" / args.scenarios[0])
    names = args.scenarios or sorted(p.name for p in (BENCH / "scenarios").iterdir() if (p / "scenario.yaml").exists())
    results = {}
    for name in names:
        print(name)
        results[name] = run_scenario(BENCH / "scenarios" / name, args.show)
    failed = [n for n, ok in results.items() if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} scenarios pass")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
