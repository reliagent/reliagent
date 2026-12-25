"""Readers fetch signal values from the customer's existing backend.

A reader runs a query and returns a number, or None when the query returns
no data. Topology also needs series(): every result series with its labels.
Add a backend by writing a new reader.
"""

from __future__ import annotations

from typing import Protocol


class Reader(Protocol):
    def query(self, promql: str) -> float | None: ...

    def series(self, promql: str) -> list[tuple[dict[str, str], float]]: ...
