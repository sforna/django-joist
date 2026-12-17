"""Typed value objects for the schema snapshot.

Pure data: no database, no framework, no serialization knowledge. The
serialization boundary lives in :mod:`django_joist.introspection.serializer`.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Column:
    name: str
    type: str  # native full type exactly as the database reports it
    nullable: bool
    default: str | None = None
    comment: str | None = None


@dataclass(frozen=True)
class IndexPart:
    """One key part of an index that contains an expression: a column name, or
    the expression text exactly as the database prints it back
    (``lower((email)::text)`` on PostgreSQL, ``lower(`email`)`` on MySQL,
    ``LOWER("email")`` on SQLite). Exactly one of the two is set."""

    column: str | None = None
    expression: str | None = None


@dataclass(frozen=True)
class Index:
    """A non-primary index. ``columns`` holds column names only. An index with
    an expression key part also carries ``parts``, every key part in order,
    because the column list alone cannot tell an index on
    ``(tenant_id, lower(email))`` from one on ``tenant_id``. A plain column
    index has no parts."""

    name: str
    columns: tuple[str, ...]
    unique: bool
    parts: tuple[IndexPart, ...] = ()


@dataclass(frozen=True)
class ForeignKey:
    name: str
    columns: tuple[str, ...]
    references_table: str
    references_columns: tuple[str, ...]
    on_update: str | None = None
    on_delete: str | None = None


@dataclass(frozen=True)
class Table:
    name: str
    columns: list[Column] = field(default_factory=list)
    primary_key: tuple[str, ...] = ()
    indexes: list[Index] = field(default_factory=list)
    foreign_keys: list[ForeignKey] = field(default_factory=list)
    comment: str | None = None
