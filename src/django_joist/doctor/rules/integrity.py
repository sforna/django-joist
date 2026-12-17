"""Integrity rules (JOIST-INT-*): keys and references that do not add up.

Ported from the reference implementation's Integrity rules with Django
adaptations noted per rule. Code numbers keep the reference's gaps
(INT-004..006 reserved upstream): a code is permanent once released, and
staying aligned with the reference leaves the door open for shared tooling.
"""

from __future__ import annotations

from collections.abc import Iterable

from ..enums import Category, Confidence, Severity
from ..finding import Finding
from ..index_key import index_key
from .base import Rule, pluralize, table_columns
from .base import column_type as _column_type


class MissingPrimaryKey(Rule):
    """JOIST-INT-001: a table with no primary key. Django's models always get
    one, so this fires on ``managed = False`` or legacy tables - exactly where
    nobody checked."""

    code = "JOIST-INT-001"
    category = Category.INTEGRITY
    confidence = Confidence.HIGH
    default_severity = Severity.ERROR
    title = "Table without a primary key"

    def check(self, snapshot: dict, connection: str) -> Iterable[Finding]:
        for table in snapshot.get("tables", []):
            if table.get("primary_key") or []:
                continue
            yield Finding(
                code=self.code,
                severity=self.default_severity,
                connection=connection,
                table=table["name"],
                column=None,
                message=f"Table \"{table['name']}\" has no primary key.",
                hint=(
                    "A primary key uniquely identifies each row. Without one, updates "
                    "and deletes are unreliable, replication and many tools struggle, "
                    "and Django cannot address such a table as a model."
                ),
            )


class LikelyMissingForeignKey(Rule):
    """JOIST-INT-002: a ``*_id`` column whose name matches an existing table
    (plural or singular) but which has no foreign key constraint. Heuristic:
    a strong hint of a missing constraint, but a column can legitimately
    reference a table in another database, so it stays off the recommended
    preset and is ignorable.

    Django adaptation: a sibling ``content_type_id``/``object_id`` pair is a
    GenericForeignKey - a morph target cannot carry a database FK at all -
    and both the ``{base}_type`` sibling case and the ``content_type_id``
    column are skipped.
    """

    code = "JOIST-INT-002"
    category = Category.INTEGRITY
    confidence = Confidence.HEURISTIC
    default_severity = Severity.WARNING
    title = "Foreign-key-shaped column without a constraint"

    def check(self, snapshot: dict, connection: str) -> Iterable[Finding]:
        tables = snapshot.get("tables", [])
        table_names = [t["name"] for t in tables]

        for table in tables:
            constrained = {c for fk in table.get("foreign_keys", []) for c in fk.get("columns", [])}
            column_names = table_columns(table)

            for name in column_names:
                if not name.endswith("_id") or name in constrained:
                    continue

                base = name[:-3]

                # A morph target cannot carry a foreign key at all: the value
                # points at whichever table the sibling type column names.
                if base + "_type" in column_names:
                    continue
                # Django's generic relation marker pairs (content_type_id is
                # itself usually an FK to django_content_type; object_id is
                # the half that can never be constrained).
                if name == "object_id" and "content_type_id" in column_names:
                    continue

                target = self._matching_table(base, table_names)
                if target is None:
                    continue

                yield Finding(
                    code=self.code,
                    severity=self.default_severity,
                    connection=connection,
                    table=table["name"],
                    column=name,
                    message=(
                        f"Column \"{table['name']}.{name}\" looks like a foreign key "
                        f"to \"{target}\" but has no constraint."
                    ),
                    hint=(
                        "A foreign key enforces referential integrity and, on MySQL, "
                        "indexes the column. If this reference is intentionally "
                        "unconstrained (for example across databases), add it to the "
                        "doctor ignore list."
                    ),
                )

    @staticmethod
    def _matching_table(base: str, table_names: list[str]) -> str | None:
        if not base:
            return None
        for candidate in (pluralize(base), base):
            if candidate in table_names:
                return candidate
        return None


def _sqlite_affinity(type_name: str) -> str:
    """The affinity SQLite gives a declared type, in the order of
    https://sqlite.org/datatype3.html#determination_of_column_affinity. Two
    columns of equal affinity are the same column to SQLite whatever they were
    called, so the declared name is not the thing to compare."""
    lowered = type_name.lower()
    if "int" in lowered:
        return "integer"
    if "char" in lowered or "clob" in lowered or "text" in lowered:
        return "text"
    if "blob" in lowered or not lowered:
        return "blob"
    if "real" in lowered or "floa" in lowered or "doub" in lowered:
        return "real"
    return "numeric"


def _same_type(driver: str, local_type: str, referenced_type: str) -> bool:
    """Whether the engine in use sees two declared types as one type."""
    if local_type == referenced_type:
        return True
    if driver == "sqlite":
        return _sqlite_affinity(local_type) == _sqlite_affinity(referenced_type)
    return False


class ForeignKeyTypeMismatch(Rule):
    """JOIST-INT-003: a foreign key whose column type does not match the type
    of the key it references. Compared per column, so composite keys are
    covered. Skipped when the referenced table is not in the snapshot.

    Django adaptation: on SQLite the declared type of an integer column only
    sets its affinity, and Django relies on that. A ``BigAutoField`` primary
    key is created as ``integer`` (SQLite needs the rowid alias, see the
    backend's ``data_types``) while every foreign key pointing at it is
    created as ``bigint`` (``BigAutoField.rel_db_type``), so comparing the raw
    names reports every foreign key of every project that uses the modern
    default - a mismatch Django itself made, on the one engine where it costs
    nothing. Types are compared by affinity on SQLite; elsewhere they must
    match, because there they do.

    A fallback snapshot is a SQLite replay whatever the alias's vendor, so
    its types are SQLite's too and are compared the same way, while
    ``driver`` still names the live vendor for the other rules."""

    code = "JOIST-INT-003"
    category = Category.INTEGRITY
    confidence = Confidence.HIGH
    default_severity = Severity.ERROR
    title = "Foreign key type does not match the referenced key"

    def check(self, snapshot: dict, connection: str) -> Iterable[Finding]:
        by_name = {t["name"]: t for t in snapshot.get("tables", [])}
        types_of = "sqlite" if snapshot.get("fallback") else snapshot.get("driver") or ""

        for table in by_name.values():
            for fk in table.get("foreign_keys", []):
                referenced = by_name.get(fk.get("references_table") or "")
                if referenced is None:
                    continue

                for index, column in enumerate(fk.get("columns", [])):
                    referenced_column = (fk.get("references_columns") or [None] * 99)[index] \
                        if index < len(fk.get("references_columns") or []) else None
                    if referenced_column is None:
                        continue

                    local_type = _column_type(table, column)
                    referenced_type = _column_type(referenced, referenced_column)
                    if local_type is None or referenced_type is None:
                        continue
                    if _same_type(types_of, local_type, referenced_type):
                        continue

                    yield Finding(
                        code=self.code,
                        severity=self.default_severity,
                        connection=connection,
                        table=table["name"],
                        column=column,
                        message=(
                            f"Foreign key \"{table['name']}.{column}\" is {local_type} "
                            f"but references \"{fk['references_table']}.{referenced_column}\" "
                            f"which is {referenced_type}."
                        ),
                        hint=(
                            "A foreign key column should have the same type as the key "
                            "it references, or the constraint can fail to create and "
                            "joins are slower. Signed versus unsigned counts as a mismatch."
                        ),
                    )


class PivotWithoutUniqueKey(Rule):
    """JOIST-INT-007: a two-foreign-key pivot table with no unique constraint
    on the key pair, so the same relationship can be stored twice.

    Two single-column foreign keys is necessary but NOT sufficient: a join
    table carries its key pair and almost nothing else (see the reference's
    docs/adr/0003-pivot-detection.md; the thresholds are fitted to real
    schemas). A unique index over PART of the pair also satisfies the rule,
    because it already makes the whole pair unique.
    """

    code = "JOIST-INT-007"
    category = Category.INTEGRITY
    confidence = Confidence.HIGH
    default_severity = Severity.WARNING
    title = "Pivot table without a unique key on its foreign-key pair"

    #: Columns that never count against a table looking like a join table:
    #: the conventional surrogate key and Django's timestamp-name conventions.
    NON_PAYLOAD = ["id", "created_at", "updated_at", "deleted_at", "created", "updated"]

    def check(self, snapshot: dict, connection: str) -> Iterable[Finding]:
        for table in snapshot.get("tables", []):
            pair = self._pivot_pair(table)
            if pair is None or self._has_unique_on_pair(table, pair):
                continue
            yield Finding(
                code=self.code,
                severity=self.default_severity,
                connection=connection,
                table=table["name"],
                column=None,
                message=(
                    f"Pivot table \"{table['name']}\" has no unique key on "
                    f"({pair[0]}, {pair[1]}), so duplicate pairs are possible."
                ),
                hint=(
                    "A many-to-many pivot should put a unique constraint, or a "
                    "composite primary key, on its two foreign keys, otherwise the "
                    "same relationship can be stored twice."
                ),
            )

    def _pivot_pair(self, table: dict) -> list[str] | None:
        foreign_keys = table.get("foreign_keys", [])
        if len(foreign_keys) != 2:
            return None
        columns = []
        for fk in foreign_keys:
            if len(fk.get("columns", [])) != 1:
                return None
            columns.append(fk["columns"][0])
        if not self._looks_like_join_table(table, columns):
            return None
        return columns

    def _looks_like_join_table(self, table: dict, pair: list[str]) -> bool:
        names = table_columns(table)
        payload = len(set(names) - set(pair) - set(self.NON_PAYLOAD))
        primary_key = table.get("primary_key") or []

        if not primary_key or _same_set(primary_key, pair):
            return payload <= 1
        if primary_key == ["id"]:
            return payload == 0
        return False

    def _has_unique_on_pair(self, table: dict, pair: list[str]) -> bool:
        if _same_set(table.get("primary_key") or [], pair):
            return True
        for index in table.get("indexes", []):
            if not index.get("unique"):
                continue
            columns = index_key(index)
            if _same_set(columns, pair):
                return True
            # A unique index over part of the pair already makes the whole
            # pair unique. Nullable columns are excluded: most engines allow
            # repeated NULLs in a unique index.
            if columns and set(columns) <= set(pair) and self._all_non_nullable(table, columns):
                return True
        return False

    @staticmethod
    def _all_non_nullable(table: dict, columns: list[str]) -> bool:
        return all(
            not c.get("nullable") for c in table.get("columns", []) if c["name"] in columns
        )


class PolymorphicWithoutIndex(Rule):
    """JOIST-INT-009: Django's generic relation pair (``content_type_id`` +
    ``object_id``) with no composite index leading with those two columns.
    Without it, every reverse generic-FK lookup scans the table.

    Django adaptation: where Laravel detects any ``{name}_type``/``{name}_id``
    pair, Django's generic relations have exactly one shape
    (``content_type_id`` + ``object_id``), so the rule matches it. Stays
    heuristic: the column-name pair can occur without a GenericForeignKey
    behind it, and a small table does not need the index.
    """

    code = "JOIST-INT-009"
    category = Category.INTEGRITY
    confidence = Confidence.HEURISTIC
    default_severity = Severity.WARNING
    title = "Polymorphic columns without a composite index"

    def check(self, snapshot: dict, connection: str) -> Iterable[Finding]:
        for table in snapshot.get("tables", []):
            names = table_columns(table)
            if "content_type_id" not in names or "object_id" not in names:
                continue
            if self._has_leading_index(table):
                continue
            yield Finding(
                code=self.code,
                severity=self.default_severity,
                connection=connection,
                table=table["name"],
                column="content_type_id",
                message=(
                    "Polymorphic columns \"content_type_id\" and \"object_id\" have "
                    "no composite index, so generic-relation lookups scan the table."
                ),
                hint=(
                    'A GenericForeignKey needs models.Index(fields=["content_type", '
                    '"object_id"]) (or the contenttypes auto-created one) so the '
                    "reverse lookup does not full-scan."
                ),
            )

    @staticmethod
    def _has_leading_index(table: dict) -> bool:
        return any(index_key(index)[:2] == ["content_type_id", "object_id"] for index in table.get("indexes", []))


class ForeignKeyPointsAtWrongTable(Rule):
    """JOIST-INT-010: a single-column ``*_id`` foreign key that references one
    table while a table named after the column exists and is a different one.

    The whole difficulty is that most name mismatches are deliberate aliases
    (``author_id -> users``). So the test is not "the names differ" but "the
    name names a table that actually exists, and the key points somewhere
    else". The rule stays quiet unless exactly one candidate resolves, and a
    prefixed schema is matched through the prefix of the referenced table.
    """

    code = "JOIST-INT-010"
    category = Category.INTEGRITY
    confidence = Confidence.HIGH
    default_severity = Severity.ERROR
    title = "Foreign key references a different table from the one it is named after"

    def check(self, snapshot: dict, connection: str) -> Iterable[Finding]:
        tables = snapshot.get("tables", [])
        table_names = [t["name"] for t in tables]

        for table in tables:
            column_names = table_columns(table)
            for fk in table.get("foreign_keys", []):
                columns = fk.get("columns") or []
                if len(columns) != 1:
                    continue
                column = columns[0]
                if not column.endswith("_id"):
                    continue
                base = column[:-3]
                if not base:
                    continue
                if base + "_type" in column_names:
                    continue  # a morph target's name is not a claim about one table
                if base == "content_type" and "object_id" in column_names:
                    continue  # Django's generic FK legitimately targets django_content_type

                referenced = fk.get("references_table")
                if not isinstance(referenced, str) or not referenced:
                    continue

                named = self._table_the_name_names(base, table_names, referenced)
                if named is None or named == referenced:
                    continue

                yield Finding(
                    code=self.code,
                    severity=self.default_severity,
                    connection=connection,
                    table=table["name"],
                    column=column,
                    message=(
                        f"Foreign key \"{table['name']}.{column}\" references "
                        f"\"{referenced}\", but a table named \"{named}\" exists and "
                        "is what the column name points to."
                    ),
                    hint=(
                        "A foreign key validates against the table it references, so "
                        "this one rejects a valid id unless the same id also exists "
                        "in the referenced table, and ON DELETE CASCADE fires when the "
                        "wrong parent row is deleted. If the reference is a deliberate "
                        "alias, add it to the doctor ignore list."
                    ),
                )

    @staticmethod
    def _table_the_name_names(base: str, table_names: list[str], referenced: str) -> str | None:
        candidates = list(dict.fromkeys([pluralize(base), base]))
        for candidate in candidates:
            matches = []
            for name in table_names:
                if name == candidate:
                    matches.append(name)
                    continue
                if not name.endswith("_" + candidate):
                    continue
                prefix = name[: -len(candidate)]
                # Same prefix as the table the key already points at, so this
                # is the same application's schema rather than another one
                # that happens to use the word.
                if referenced.startswith(prefix):
                    matches.append(name)
            if len(matches) == 1:
                return matches[0]
            if matches:
                return None
        return None



def _unnamed_constraints(snapshot: dict) -> bool:
    """Whether the snapshot's constraint names are positional stand-ins.

    SQLite names no foreign key; get_constraints() calls them ``fk_0``,
    ``fk_1`` by position. A replay is SQLite whatever the live backend."""
    return bool(snapshot.get("fallback")) or snapshot.get("driver") == "sqlite"


class DuplicateForeignKey(Rule):
    """JOIST-INT-004: the same foreign key declared more than once, usually two
    migrations that each add the same key in raw SQL, or a copy-paste. Every
    write checks the constraint twice and schema diffs get confusing.
    Compared as the set of column pairs and the referenced table, so composite
    keys are covered and the order they were listed in does not matter. Each
    extra copy is reported under its own constraint name; the first one is
    kept. Where the database names no constraint (SQLite), the copies cannot
    be told apart, so the key is reported once, under its columns.

    Django note: Django never declares a ForeignKey twice itself, so on a
    Django-made schema this finds raw-SQL or legacy constraints."""

    code = "JOIST-INT-004"
    category = Category.INTEGRITY
    confidence = Confidence.HIGH
    default_severity = Severity.WARNING
    title = "Duplicate foreign key"

    def check(self, snapshot: dict, connection: str) -> Iterable[Finding]:
        unnamed = _unnamed_constraints(snapshot)
        for table in snapshot.get("tables", []):
            seen: dict[tuple, str] = {}
            reported: set[tuple] = set()
            for fk in table.get("foreign_keys", []):
                key = self._key(fk)
                name = "" if unnamed else str(fk.get("name") or "")
                if key not in seen:
                    seen[key] = name
                    continue
                named = bool(name) and bool(seen[key])
                if not named and key in reported:
                    continue
                reported.add(key)
                columns = ", ".join(fk.get("columns") or [])
                target = fk.get("references_table")
                yield Finding(
                    code=self.code,
                    severity=self.default_severity,
                    connection=connection,
                    table=table["name"],
                    column=name if named else columns,
                    message=(
                        f'Foreign key "{name}" duplicates "{seen[key]}"; both constrain ({columns}) to "{target}".'
                        if named
                        else f'The foreign key on ({columns}) to "{target}" is declared more than once.'
                    ),
                    hint=(
                        "The same constraint declared twice is checked twice on every write "
                        "and makes schema diffs harder to read. Drop one."
                    ),
                )

    @staticmethod
    def _key(fk: dict) -> tuple:
        references = fk.get("references_columns") or []
        pairs = sorted(
            (column, references[i] if i < len(references) else "") for i, column in enumerate(fk.get("columns") or [])
        )
        return (fk.get("references_table"), tuple(pairs))


class InvalidReferencedKey(Rule):
    """JOIST-INT-008: a foreign key whose referenced columns are neither the
    primary key nor the key of a unique index. MySQL up to 8.3, MariaDB and
    SQLite accept this, so one child row can match several parent rows and the
    relationship is not the one-to-many it looks like. Compared as a set, so a
    unique index on (b, a) covers a key on (a, b), and on the full index key,
    so a unique expression index never counts for the plain column. Runs on
    every backend: where the database rejects the DDL it simply finds nothing.
    Skipped when the referenced table is not in the snapshot.

    Django note: a ForeignKey with ``to_field`` must point at a unique field
    (system check fields.E311), so this finds raw-SQL, legacy or unmanaged
    constraints."""

    code = "JOIST-INT-008"
    category = Category.INTEGRITY
    confidence = Confidence.HIGH
    default_severity = Severity.ERROR
    title = "Foreign key references a key that is not unique"

    def check(self, snapshot: dict, connection: str) -> Iterable[Finding]:
        by_name = {t["name"]: t for t in snapshot.get("tables", [])}
        unnamed = _unnamed_constraints(snapshot)
        sqlite = snapshot.get("driver") == "sqlite" or bool(snapshot.get("fallback"))

        for table in by_name.values():
            for fk in table.get("foreign_keys", []):
                referenced = by_name.get(fk.get("references_table") or "")
                references = list(fk.get("references_columns") or [])
                if referenced is None or self._is_unique_key(referenced, references):
                    continue
                columns = list(fk.get("columns") or [])
                target = f"{fk['references_table']}.{', '.join(references)}"
                label = str(fk.get("name") or "") if not unnamed and fk.get("name") else ", ".join(columns)
                single = len(columns) == 1
                yield Finding(
                    code=self.code,
                    severity=self.default_severity,
                    connection=connection,
                    table=table["name"],
                    column=columns[0] if single else label,
                    message=(
                        f'Foreign key "{table["name"]}.{columns[0]}" references "{target}", '
                        "which is not a primary key or unique."
                        if single
                        else f'Foreign key on ({label}) in "{table["name"]}" references "{target}", '
                        "which is not a primary key or unique together."
                    ),
                    hint=self._hint(referenced, references, sqlite),
                )

    def _hint(self, referenced: dict, columns: list[str], sqlite: bool) -> str:
        # Three cases, because the effect differs: a key wider than a unique key
        # still matches one parent, and SQLite fails the write instead of
        # letting a row match several parents.
        inner = self._unique_key_within(referenced, columns)
        if inner is not None:
            key = ", ".join(inner)
            return (
                f"The referenced columns contain the unique key ({key}), but a foreign key should "
                "reference exactly a primary key or a unique key. PostgreSQL and MySQL 8.4 refuse "
                f"such a key, and SQLite fails writes to the child table. Reference ({key}) alone, "
                "or add a unique constraint on exactly these columns."
            )
        if sqlite:
            return (
                "SQLite accepts this key, then fails every write to the child table with "
                '"foreign key mismatch" while foreign keys are enforced. Add a unique constraint '
                "on the referenced columns, or reference the primary key."
            )
        return (
            "A foreign key should reference a primary key or a unique key. Otherwise one row "
            "can match several parent rows, and the relationship is not the one-to-many it "
            "appears to be. In Django, make the target field unique=True, or point the "
            "ForeignKey at the primary key."
        )

    @classmethod
    def _is_unique_key(cls, table: dict, columns: list[str]) -> bool:
        return any(key and _same_set(key, columns) for key in cls._unique_keys(table))

    @classmethod
    def _unique_key_within(cls, table: dict, columns: list[str]) -> list[str] | None:
        """A primary or unique key made only of some of the given columns."""
        for key in cls._unique_keys(table):
            if key and set(key) <= set(columns):
                return key
        return None

    @staticmethod
    def _unique_keys(table: dict) -> list[list[str]]:
        """The primary key, then every unique index key."""
        keys = [list(table.get("primary_key") or [])]
        keys += [index_key(index) for index in table.get("indexes", []) if index.get("unique")]
        return keys

def _same_set(a: list[str], b: list[str]) -> bool:
    return sorted(a) == sorted(b)
