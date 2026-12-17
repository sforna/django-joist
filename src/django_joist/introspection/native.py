"""Per-vendor *native* schema detail providers.

Django's portable ``get_table_description`` reports column types inconsistently
across backends (an OID on postgres, a bare type word on mysql) and carries no
comments or referential actions. The snapshot promises the *native full type
exactly as the database reports it* plus comments and FK actions, so each
mainstream vendor gets batched, structure-only catalog queries here. Anything a
vendor does not supply simply stays ``None`` and the builder falls back to its
best-effort composition — unknown vendors degrade, they never crash.

Every query here reads catalog/information_schema data only. Row contents are
never touched: this is the package's core promise.
"""

from __future__ import annotations

import logging
import re

from .data import IndexPart

logger = logging.getLogger("joist")


# -- public helpers (each returns sparse dicts; missing key == not supplied) --
def native_column_types(connection, table_names: list[str], descriptions: dict) -> dict[tuple[str, str], str]:
    """(table, column) -> native full type, e.g. 'varchar(255)', 'bigint unsigned'."""
    try:
        if connection.vendor == "postgresql":
            return _pg_column_types(connection, table_names)
        if connection.vendor in ("mysql", "mariadb"):
            return _mysql_column_types(connection, table_names)
        if connection.vendor == "sqlite":
            return _sqlite_column_types(connection, table_names)
    except Exception as exc:  # noqa: BLE001 - enrichment only, never fatal
        logger.debug("joist: native column types unavailable for %s: %s", connection.alias, exc)
    return {}


def native_column_comments(connection, table_names: list[str]) -> dict[tuple[str, str], str]:
    try:
        if connection.vendor == "postgresql":
            return _pg_column_comments(connection, table_names)
        if connection.vendor in ("mysql", "mariadb"):
            return _mysql_column_comments(connection, table_names)
    except Exception as exc:  # noqa: BLE001
        logger.debug("joist: native column comments unavailable: %s", exc)
    return {}


def native_table_comments(connection, table_names: list[str]) -> dict[str, str]:
    try:
        if connection.vendor == "postgresql":
            return _pg_table_comments(connection, table_names)
        if connection.vendor in ("mysql", "mariadb"):
            return _mysql_table_comments(connection, table_names)
    except Exception as exc:  # noqa: BLE001
        logger.debug("joist: native table comments unavailable: %s", exc)
    return {}


def native_fk_actions(connection, table_names: list[str]) -> dict[tuple[str, str], dict[str, str]]:
    """(table, constraint-name) -> {'on_update': ..., 'on_delete': ...}.

    SQLite names nothing and is keyed by FK id, so its actions are matched by
    (table, column) instead; the builder looks both up.
    """
    try:
        if connection.vendor == "postgresql":
            return _pg_fk_actions(connection, table_names)
        if connection.vendor in ("mysql", "mariadb"):
            return _mysql_fk_actions(connection, table_names)
        if connection.vendor == "sqlite":
            return _sqlite_fk_actions(connection, table_names)
    except Exception as exc:  # noqa: BLE001
        logger.debug("joist: native fk actions unavailable: %s", exc)
    return {}


def native_index_parts(connection, table_names: list[str]) -> dict[tuple[str, str], tuple[IndexPart, ...]]:
    """(table, index-name) -> every key part in order, for indexes with an expression.

    Django's get_constraints() reports an expression key part as a bare
    ``None`` (or leaves it out, or puts it in the wrong place), so an index on
    ``(tenant_id, lower(email))`` cannot be told from one on ``tenant_id``.
    This reads the key parts from each vendor's catalogue instead. Sort order
    and operator classes are left out, as they are for column parts. Plain
    column indexes are not listed.
    """
    try:
        if connection.vendor == "postgresql":
            return _pg_index_parts(connection, table_names)
        if connection.vendor in ("mysql", "mariadb"):
            return _mysql_index_parts(connection, table_names)
        if connection.vendor == "sqlite":
            return _sqlite_index_parts(connection, table_names)
    except Exception as exc:  # noqa: BLE001 - enrichment only, never fatal
        logger.debug("joist: index key parts unavailable for %s: %s", connection.alias, exc)
    return {}


def _grouped_parts(rows) -> dict[tuple[str, str], tuple[IndexPart, ...]]:
    """(table, index, column, expression) rows, one per key part, in key order."""
    out: dict[tuple[str, str], list[IndexPart]] = {}
    for table, index, column, expression in rows:
        part = IndexPart(column=column) if column is not None else IndexPart(expression=str(expression))
        out.setdefault((table, index), []).append(part)
    return {key: tuple(parts) for key, parts in out.items()}


# -- SQLite: PRAGMA is exact and cheap; declared type is the native type -----
def _in(conn, names: list[str]) -> str:
    return ", ".join(["%s"] * len(names))


def _sqlite_column_types(connection, table_names) -> dict[tuple[str, str], str]:
    out: dict[tuple[str, str], str] = {}
    with connection.cursor() as cur:
        for table in table_names:
            cur.execute(f"PRAGMA table_info({connection.ops.quote_name(table)})")
            for row in cur.fetchall():
                # cid, name, type, notnull, dflt_value, pk
                out[(table, row[1])] = str(row[2] or "").strip()
    return out


def _sqlite_fk_actions(connection, table_names) -> dict[tuple[str, str], dict[str, str]]:
    """Keyed by (table, column): SQLite foreign keys are unnamed."""
    out: dict[tuple[str, str], dict[str, str]] = {}
    with connection.cursor() as cur:
        for table in table_names:
            cur.execute(f"PRAGMA foreign_key_list({connection.ops.quote_name(table)})")
            for row in cur.fetchall():
                # id, seq, table, from, to, on_update, on_delete, match
                actions = {"on_update": row[5], "on_delete": row[6]}
                out[(table, row[3])] = actions
                out.setdefault((table, f"fk_{row[0]}"), actions)
    return out


# -- PostgreSQL: pg_catalog + format_type ------------------------------------
def _pg_columns_query(connection, table_names):
    """Rows for all requested tables in one round-trip, scoped to the
    connection's visible search path (same namespace the table list came from)."""
    rows = []
    with connection.cursor() as cur:
        cur.execute(
            f"""
            SELECT c.relname, a.attname,
                   pg_catalog.format_type(a.atttypid, a.atttypmod),
                   col_description(a.attrelid, a.attnum)
            FROM pg_catalog.pg_attribute a
            JOIN pg_catalog.pg_class c ON c.oid = a.attrelid
            JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
            WHERE c.relname IN ({_in(connection, table_names)})
              AND a.attnum > 0 AND NOT a.attisdropped
              AND pg_catalog.pg_table_is_visible(c.oid)
            """,
            table_names,
        )
        rows = cur.fetchall()
    return rows


def _pg_column_types(connection, table_names) -> dict[tuple[str, str], str]:
    return {(t, c): ty for t, c, ty, _ in _pg_columns_query(connection, table_names) if ty}


def _pg_column_comments(connection, table_names) -> dict[tuple[str, str], str]:
    return {(t, c): cm for t, c, _, cm in _pg_columns_query(connection, table_names) if cm}


def _pg_table_comments(connection, table_names) -> dict[str, str]:
    out: dict[str, str] = {}
    with connection.cursor() as cur:
        cur.execute(
            f"""
            SELECT c.relname, obj_description(c.oid)
            FROM pg_catalog.pg_class c
            JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
            WHERE c.relname IN ({_in(connection, table_names)})
              AND pg_catalog.pg_table_is_visible(c.oid)
            """,
            table_names,
        )
        out = {t: cm for t, cm in cur.fetchall() if cm}
    return out


_PG_ACTION = {"a": "no action", "r": "restrict", "c": "cascade", "n": "set null", "d": "set default"}


def _pg_fk_actions(connection, table_names) -> dict[tuple[str, str], dict[str, str]]:
    out: dict[tuple[str, str], dict[str, str]] = {}
    with connection.cursor() as cur:
        cur.execute(
            f"""
            SELECT con.conname, cls.relname, con.confupdtype, con.confdeltype,
                   a.attname
            FROM pg_catalog.pg_constraint con
            JOIN pg_catalog.pg_class cls ON cls.oid = con.conrelid
            JOIN pg_catalog.pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = con.conkey[1]
            WHERE con.contype = 'f' AND cls.relname IN ({_in(connection, table_names)})
            """,
            table_names,
        )
        for name, table, upd, dele, col in cur.fetchall():
            actions = {
                "on_update": _PG_ACTION.get(upd, upd),
                "on_delete": _PG_ACTION.get(dele, dele),
            }
            out[(table, name)] = actions
            out.setdefault((table, col), actions)
    return out


# -- MySQL / MariaDB: information_schema -------------------------------------
def _mysql_schema(connection) -> str:
    with connection.cursor() as cur:
        cur.execute("SELECT DATABASE()")
        return cur.fetchone()[0]


def _mysql_columns_rows(connection, table_names):
    schema = _mysql_schema(connection)
    with connection.cursor() as cur:
        cur.execute(
            f"""
            SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, COLUMN_COMMENT
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = %s AND TABLE_NAME IN ({_in(connection, table_names)})
            """,
            [schema, *table_names],
        )
        return cur.fetchall()


def _mysql_column_types(connection, table_names) -> dict[tuple[str, str], str]:
    return {(t, c): ty for t, c, ty, _ in _mysql_columns_rows(connection, table_names) if ty}


def _mysql_column_comments(connection, table_names) -> dict[tuple[str, str], str]:
    return {(t, c): cm for t, c, _, cm in _mysql_columns_rows(connection, table_names) if cm}


def _mysql_table_comments(connection, table_names) -> dict[str, str]:
    schema = _mysql_schema(connection)
    out: dict[str, str] = {}
    with connection.cursor() as cur:
        cur.execute(
            f"""
            SELECT TABLE_NAME, TABLE_COMMENT
            FROM information_schema.TABLES
            WHERE TABLE_SCHEMA = %s AND TABLE_NAME IN ({_in(connection, table_names)})
            """,
            [schema, *table_names],
        )
        out = {t: cm for t, cm in cur.fetchall() if cm}
    return out


def _mysql_fk_actions(connection, table_names) -> dict[tuple[str, str], dict[str, str]]:
    schema = _mysql_schema(connection)
    out: dict[tuple[str, str], dict[str, str]] = {}
    with connection.cursor() as cur:
        cur.execute(
            f"""
            SELECT CONSTRAINT_NAME, TABLE_NAME, UPDATE_RULE, DELETE_RULE
            FROM information_schema.REFERENTIAL_CONSTRAINTS
            WHERE CONSTRAINT_SCHEMA = %s AND TABLE_NAME IN ({_in(connection, table_names)})
            """,
            [schema, *table_names],
        )
        out = {
            (table, name): {
                "on_update": UPDATE.lower(),
                "on_delete": DELETE.lower(),
            }
            for name, table, UPDATE, DELETE in cur.fetchall()
        }
    return out


# -- index key parts -----------------------------------------------------------
def _pg_index_parts(connection, table_names) -> dict[tuple[str, str], tuple[IndexPart, ...]]:
    # A key part with attnum 0 is an expression, and the per-column form of
    # pg_get_indexdef prints just that part. INCLUDE columns sit past
    # indnkeyatts and are not key parts. Only tables on the search path, as
    # get_table_list() reads them.
    with connection.cursor() as cur:
        cur.execute(
            f"""
            SELECT tc.relname, ic.relname, a.attname,
                   pg_get_indexdef(i.indexrelid, k.ord::int, true)
            FROM pg_catalog.pg_index i
            JOIN pg_catalog.pg_class tc ON tc.oid = i.indrelid
            JOIN pg_catalog.pg_class ic ON ic.oid = i.indexrelid
            CROSS JOIN LATERAL unnest(i.indkey) WITH ORDINALITY AS k(num, ord)
            LEFT JOIN pg_catalog.pg_attribute a
                   ON a.attrelid = i.indrelid AND a.attnum = k.num AND k.num > 0
            WHERE tc.relname IN ({_in(connection, table_names)})
              AND pg_catalog.pg_table_is_visible(tc.oid)
              AND 0 = ANY(i.indkey::int2[]) AND k.ord <= i.indnkeyatts
            ORDER BY tc.relname, ic.relname, k.ord
            """,
            table_names,
        )
        return _grouped_parts(cur.fetchall())


def _mysql_index_parts(connection, table_names) -> dict[tuple[str, str], tuple[IndexPart, ...]]:
    # MariaDB has no functional key parts, and MySQL before 8.0.13 has no
    # EXPRESSION column to read them from.
    if getattr(connection, "mysql_is_mariadb", False):
        return {}
    schema = _mysql_schema(connection)
    with connection.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = 'information_schema' "
            "AND TABLE_NAME = 'STATISTICS' AND COLUMN_NAME = 'EXPRESSION'"
        )
        if not cur.fetchone()[0]:
            return {}
        cur.execute(
            f"""
            SELECT s.TABLE_NAME, s.INDEX_NAME, s.COLUMN_NAME, s.EXPRESSION
            FROM information_schema.STATISTICS s
            WHERE s.TABLE_SCHEMA = %s AND s.TABLE_NAME IN ({_in(connection, table_names)})
              AND EXISTS (
                SELECT 1 FROM information_schema.STATISTICS e
                WHERE e.TABLE_SCHEMA = s.TABLE_SCHEMA AND e.TABLE_NAME = s.TABLE_NAME
                  AND e.INDEX_NAME = s.INDEX_NAME AND e.EXPRESSION IS NOT NULL
              )
            ORDER BY s.TABLE_NAME, s.INDEX_NAME, s.SEQ_IN_INDEX
            """,
            [schema, *table_names],
        )
        return _grouped_parts(cur.fetchall())


def _sqlite_index_parts(connection, table_names) -> dict[tuple[str, str], tuple[IndexPart, ...]]:
    # SQLite keeps no expression text in its catalogue, only the CREATE INDEX
    # statement, so the key list is read from that. pragma_index_xinfo says
    # which key parts are expressions (cid -2) and names the columns.
    out: dict[tuple[str, str], tuple[IndexPart, ...]] = {}
    with connection.cursor() as cur:
        cur.execute(
            f"SELECT tbl_name, name, sql FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL "
            f"AND tbl_name IN ({_in(connection, table_names)})",
            table_names,
        )
        for table, index, sql in cur.fetchall():
            cur.execute("SELECT cid, name FROM pragma_index_xinfo(%s) WHERE key = 1 ORDER BY seqno", [index])
            keys = cur.fetchall()
            if not any(cid == -2 for cid, _ in keys):
                continue
            written = _sqlite_key_list(sql)
            # A statement this cannot split is left to get_constraints() alone.
            if len(written) != len(keys):
                continue
            out[(table, index)] = tuple(
                IndexPart(expression=text) if cid == -2 else IndexPart(column=name)
                for (cid, name), text in zip(keys, written, strict=True)
            )
    return out


_SQLITE_ON = re.compile(r"\bON\s+(?:\"(?:[^\"]|\"\")*\"|`[^`]*`|\[[^\]]*\]|[^\s(]+)\s*\(", re.IGNORECASE)
_SQLITE_ORDER = re.compile(r"\s+(?:COLLATE\s+\S+\s*)?(?:ASC|DESC)?\s*$", re.IGNORECASE)
_SQLITE_COLLATE = re.compile(r"\s+COLLATE\s+\S+$", re.IGNORECASE)


def _sqlite_key_list(sql: str) -> list[str]:
    """The key parts of a CREATE INDEX statement as written, split on the
    top-level commas of its column list, with sort order, collation and
    redundant wrapping parentheses removed."""
    match = _SQLITE_ON.search(sql)
    if not match:
        return []
    parts: list[str] = []
    current = ""
    depth = 0
    quote: str | None = None
    for char in sql[match.end() :]:
        if quote is not None:
            current += char
            if char == quote:
                quote = None
            continue
        if char in "'\"`[":
            quote = "]" if char == "[" else char
        elif char == "(":
            depth += 1
        elif char == ")":
            if depth == 0:
                parts.append(current)
                break
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(current)
            current = ""
            continue
        current += char
    return [_bare_key_part(part) for part in parts]


def _bare_key_part(part: str) -> str:
    part = _SQLITE_ORDER.sub("", " " + part.strip()).strip()
    part = _SQLITE_COLLATE.sub("", part).strip()
    while part.startswith("(") and part.endswith(")") and _wraps_whole(part):
        part = part[1:-1].strip()
    return part


def _wraps_whole(part: str) -> bool:
    """Whether the opening parenthesis closes only at the very end."""
    depth = 0
    for i, char in enumerate(part):
        depth += 1 if char == "(" else -1 if char == ")" else 0
        if depth == 0:
            return i == len(part) - 1
    return False
