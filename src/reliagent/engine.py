"""Collect a snapshot of signals, check readiness, and evaluate rules.

Everything here is deterministic. No LLM is involved, so results are
repeatable, testable and safe to run air-gapped. An agent or a person
reads the findings and decides what to do.
"""

from __future__ import annotations

import operator
from dataclasses import asdict, dataclass

from reliagent.catalog import Rule, Signal, load_rules, load_signals
from reliagent.readers import Reader

OPS = {
    "gt": operator.gt,
    "gte": operator.ge,
    "lt": operator.lt,
    "lte": operator.le,
    "eq": operator.eq,
    "ne": operator.ne,
}


@dataclass
class Reading:
    signal: str
    value: float | None  # None means no candidate returned data
    source: str | None  # which candidate answered, for example "vllm"


@dataclass
class Finding:
    rule: str
    layer: str
    title: str
    explanation: str
    evidence: dict[str, float | None]
    next_checks: list[str]
    confidence: float  # share of evidence signals that had data, 0 to 1


def collect(reader: Reader, selector: str = "", signals: dict[str, Signal] | None = None) -> dict[str, Reading]:
    """Read every signal once. Try candidates in order; the first with data wins."""
    signals = signals or load_signals()
    snapshot: dict[str, Reading] = {}
    for sid, sig in signals.items():
        reading = Reading(signal=sid, value=None, source=None)
        for cand in sig.candidates:
            value = reader.query(cand.query.replace("$SEL", selector))
            if value is not None:
                reading = Reading(signal=sid, value=value, source=cand.source)
                break
        snapshot[sid] = reading
    return snapshot


def readiness(snapshot: dict[str, Reading], rules: list[Rule] | None = None) -> dict:
    """Report which signals exist, and which rules can run on them."""
    rules = rules if rules is not None else load_rules()
    found = sorted(s for s, r in snapshot.items() if r.value is not None)
    missing = sorted(s for s, r in snapshot.items() if r.value is None)
    runnable, blocked = [], []
    for rule in rules:
        gaps = sorted(c.signal for c in rule.when if snapshot.get(c.signal, Reading(c.signal, None, None)).value is None)
        (blocked if gaps else runnable).append({"rule": rule.id, "missing": gaps} if gaps else rule.id)
    return {
        "signals_found": {s: snapshot[s].source for s in found},
        "signals_missing": missing,
        "rules_runnable": runnable,
        "rules_blocked": blocked,
    }


def evaluate(snapshot: dict[str, Reading], rules: list[Rule] | None = None) -> list[Finding]:
    """Return a finding for every rule whose conditions all hold."""
    rules = rules if rules is not None else load_rules()
    values = {s: r.value for s, r in snapshot.items()}
    findings = []
    for rule in rules:
        if not all(_holds(values.get(c.signal), c.op, c.value) for c in rule.when):
            continue
        evidence = {s: values.get(s) for s in rule.evidence}
        have = sum(v is not None for v in evidence.values())
        findings.append(
            Finding(
                rule=rule.id,
                layer=rule.layer,
                title=rule.title,
                explanation=_fill(rule.explanation, values),
                evidence=evidence,
                next_checks=list(rule.next_checks),
                confidence=round(have / len(evidence), 2) if evidence else 1.0,
            )
        )
    return findings


def diagnose(reader: Reader, selector: str = "") -> dict:
    """One call for agents: snapshot, readiness and findings together."""
    snapshot = collect(reader, selector)
    rules = load_rules()
    return {
        "selector": selector,
        "readiness": readiness(snapshot, rules),
        "findings": [asdict(f) for f in evaluate(snapshot, rules)],
    }


def _holds(value: float | None, op: str, threshold: float) -> bool:
    # A missing signal never satisfies a condition. Readiness reports it.
    return value is not None and OPS[op](value, threshold)


def _fill(text: str, values: dict[str, float | None]) -> str:
    """Replace {signal.id} in an explanation with its value, or {signal.id:%}
    with the value as a whole percentage (0.666 becomes 67%)."""
    for sid, v in values.items():
        if v is not None:
            text = text.replace("{" + sid + ":%}", f"{v:.0%}")
            text = text.replace("{" + sid + "}", f"{v:g}")
    return text
