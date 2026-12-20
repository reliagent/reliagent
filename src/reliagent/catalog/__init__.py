"""Load the signal catalog and rule packs shipped with the package."""

from __future__ import annotations

from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Candidate:
    source: str  # engine or exporter, for example "vllm" or "dcgm"
    query: str  # PromQL with a $SEL placeholder


@dataclass(frozen=True)
class Signal:
    id: str
    layer: str
    unit: str
    description: str
    candidates: tuple[Candidate, ...]


@dataclass(frozen=True)
class Condition:
    signal: str
    op: str
    value: float


@dataclass(frozen=True)
class Rule:
    id: str
    layer: str
    title: str
    when: tuple[Condition, ...]
    evidence: tuple[str, ...]
    explanation: str
    next_checks: tuple[str, ...] = field(default_factory=tuple)

    @property
    def signals(self) -> set[str]:
        """Every signal the rule reads, for conditions or evidence."""
        return {c.signal for c in self.when} | set(self.evidence)


def _read_yaml(package: str, name: str) -> dict:
    return yaml.safe_load(resources.files(package).joinpath(name).read_text())


def load_signals() -> dict[str, Signal]:
    data = _read_yaml("reliagent.catalog", "signals.yaml")
    return {
        sid: Signal(
            id=sid,
            layer=s["layer"],
            unit=s["unit"],
            description=s["description"],
            candidates=tuple(Candidate(**c) for c in s["candidates"]),
        )
        for sid, s in data["signals"].items()
    }


def load_rules(extra_dirs: list[Path] | None = None) -> list[Rule]:
    """Load built-in rule packs, plus any YAML files in extra_dirs."""
    texts = [
        f.read_text()
        for f in resources.files("reliagent.rulepacks").iterdir()
        if f.name.endswith(".yaml")
    ]
    for d in extra_dirs or []:
        texts += [p.read_text() for p in sorted(Path(d).glob("*.yaml"))]

    rules: list[Rule] = []
    for text in texts:
        for r in yaml.safe_load(text)["rules"]:
            rules.append(
                Rule(
                    id=r["id"],
                    layer=r["layer"],
                    title=r["title"],
                    when=tuple(Condition(**c) for c in r["when"]),
                    evidence=tuple(r.get("evidence", [])),
                    explanation=" ".join(r["explanation"].split()),
                    next_checks=tuple(r.get("next_checks", [])),
                )
            )
    return rules
