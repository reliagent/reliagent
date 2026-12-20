"""Readers fetch signal values from the customer's existing backend.

A reader only needs one method: run a query and return a number, or None
when the query returns no data. Add a backend by writing a new reader.
"""

from __future__ import annotations

from typing import Protocol


class Reader(Protocol):
    def query(self, promql: str) -> float | None: ...
