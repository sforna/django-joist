"""An index's key as the doctor rules compare it.

For a plain index that is its column list. For an index with an expression it
is every key part in order, with each expression as a token no column name can
equal, so an index on (tenant_id, lower(email)) is never taken for one on
tenant_id: not a duplicate of it, not a prefix of (tenant_id, email), and not a
unique key on tenant_id.
"""

from __future__ import annotations

_EXPRESSION = "\0"


def index_key(index: dict) -> list[str]:
    parts = index.get("parts") or []
    if not parts:
        return list(index.get("columns") or [])
    return [str(p["column"]) if p.get("column") is not None else _EXPRESSION + str(p.get("expression")) for p in parts]


def describe_key(index: dict) -> str:
    """The key for a message: column names and expressions, comma-separated."""
    return ", ".join(part.lstrip(_EXPRESSION) for part in index_key(index))
