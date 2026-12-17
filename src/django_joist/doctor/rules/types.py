"""Type rules (JOIST-TYP-*): columns whose storage type contradicts their
name. All are name-based heuristics and stay quiet on the recommended
preset; types are the native full strings the snapshot carries."""

from __future__ import annotations

import re
from collections.abc import Iterable

from ..enums import Category, Confidence, Severity
from ..finding import Finding
from .base import Rule


class MoneyAsFloat(Rule):
    """JOIST-TYP-001: a money-looking column stored as float/double/real.
    Binary floating point cannot represent decimal money exactly, so totals
    drift. The money-ness is inferred from the name, so a non-money float (a
    ratio, a weight) is not flagged."""

    code = "JOIST-TYP-001"
    category = Category.TYPE
    confidence = Confidence.HEURISTIC
    default_severity = Severity.ERROR
    title = "Money-looking column stored as float"

    MONEY_TERMS = ["price", "cost", "amount", "total", "balance", "salary", "fee", "tax", "discount"]

    def check(self, snapshot: dict, connection: str) -> Iterable[Finding]:
        for table in snapshot.get("tables", []):
            for column in table.get("columns", []):
                if not self._is_floating_point(column.get("type", "")):
                    continue
                if not self._looks_like_money(column.get("name", "")):
                    continue
                yield Finding(
                    code=self.code,
                    severity=self.default_severity,
                    connection=connection,
                    table=table["name"],
                    column=column["name"],
                    message=(
                        f"Column \"{table['name']}.{column['name']}\" holds "
                        f"money-looking values as {column['type']}, which cannot "
                        "represent money exactly."
                    ),
                    hint=(
                        "Store money as DecimalField, or as an integer number of "
                        "cents. FloatField introduces rounding errors that corrupt "
                        "totals. Ignore this if the column is not actually money."
                    ),
                )

    @staticmethod
    def _is_floating_point(type_name: str) -> bool:
        lowered = str(type_name).lower()
        return any(word in lowered for word in ("float", "double", "real"))

    @classmethod
    def _looks_like_money(cls, name: str) -> bool:
        lowered = name.lower()
        return any(term in lowered for term in cls.MONEY_TERMS)


class BooleanAsString(Rule):
    """JOIST-TYP-002: an ``is_*`` or ``has_*`` column, which reads as a yes/no
    flag, stored as a character or text type. A column that genuinely holds
    more than two values can be ignored."""

    code = "JOIST-TYP-002"
    category = Category.TYPE
    confidence = Confidence.HEURISTIC
    default_severity = Severity.WARNING
    title = "Boolean-looking column stored as text"

    def check(self, snapshot: dict, connection: str) -> Iterable[Finding]:
        for table in snapshot.get("tables", []):
            for column in table.get("columns", []):
                name = str(column.get("name", "")).lower()
                if not (name.startswith("is_") or name.startswith("has_")):
                    continue
                ctype = str(column.get("type", "")).lower()
                if "char" not in ctype and "text" not in ctype:
                    continue
                yield Finding(
                    code=self.code,
                    severity=self.default_severity,
                    connection=connection,
                    table=table["name"],
                    column=column["name"],
                    message=(
                        f"Column \"{table['name']}.{column['name']}\" reads as a "
                        f"yes/no flag but is stored as {column['type']}."
                    ),
                    hint=(
                        "A boolean-looking column is clearer and smaller as a "
                        "BooleanField. Ignore this if it genuinely holds more than "
                        "two values."
                    ),
                )


class UuidAsVarchar(Rule):
    """JOIST-TYP-009: a column named ``uuid`` or ``ulid``, or a ``*_uuid`` /
    ``*_ulid`` column that is part of a foreign key, stored as a varchar wider
    than the identifier: more than 36 characters for a UUID, or 26 for a ULID.
    A plain ``*_uuid`` column is left alone: it usually holds somebody else's
    identifier, which is not a UUID and is wide on purpose, while a foreign
    key column holds this schema's own. Heuristic: the extra width costs index
    space on exactly the columns most likely to be indexed.

    Django note: ``models.UUIDField`` is the native uuid type on PostgreSQL and
    MariaDB 10.7+, and char(32) elsewhere, so a Django-made UUID never trips
    this; a ``CharField`` holding one does. Unlike the reference, SQLite is
    checked too: Joist reads its declared type, ``varchar(255)`` included.
    """

    code = "JOIST-TYP-009"
    category = Category.TYPE
    confidence = Confidence.HEURISTIC
    default_severity = Severity.WARNING
    title = "UUID or ULID column stored as a wider varchar"

    #: identifier -> its fixed length
    LENGTHS = {"uuid": 36, "ulid": 26}
    #: backend -> how a varchar reads back, before the length
    VARCHAR = {"postgresql": "character varying", "mysql": "varchar", "mariadb": "varchar", "sqlite": "varchar"}

    def check(self, snapshot: dict, connection: str) -> Iterable[Finding]:
        # A replay's types are SQLite's declared ones, whatever the live backend.
        driver = "sqlite" if snapshot.get("fallback") else str(snapshot.get("driver") or "")
        varchar = self.VARCHAR.get(driver)
        if varchar is None:
            return
        pattern = re.compile(re.escape(varchar) + r"\((\d+)\)")
        live = str(snapshot.get("driver") or "")

        for table in snapshot.get("tables", []):
            fk_columns = {c.lower() for fk in table.get("foreign_keys", []) for c in fk.get("columns") or []}
            for column in table.get("columns", []):
                kind = self._kind(column.get("name", ""), fk_columns)
                match = pattern.fullmatch(str(column.get("type", "")).lower())
                if kind is None or match is None or int(match.group(1)) <= self.LENGTHS[kind]:
                    continue
                label = kind.upper()
                yield Finding(
                    code=self.code,
                    severity=self.default_severity,
                    connection=connection,
                    table=table["name"],
                    column=column["name"],
                    message=(
                        f'Column "{table["name"]}.{column["name"]}" reads as a {label} '
                        f"but is stored as {column['type']}."
                    ),
                    hint=(
                        f"A {label} has a fixed length of {self.LENGTHS[kind]}, and the extra width "
                        "costs index space on a column that is usually indexed. "
                        f"Use {self._target(kind, live)}. Ignore this if the column holds something else."
                    ),
                )

    @classmethod
    def _kind(cls, name: str, fk_columns: set[str]) -> str | None:
        lowered = name.lower()
        for kind in cls.LENGTHS:
            if lowered == kind or (lowered.endswith(f"_{kind}") and lowered in fk_columns):
                return kind
        return None

    @staticmethod
    def _target(kind: str, driver: str) -> str:
        if kind == "ulid":
            return "CharField(max_length=26), which is char(26) or varchar(26)"
        if driver == "postgresql":
            return "models.UUIDField, the native uuid type"
        if driver in ("mysql", "mariadb"):
            return "models.UUIDField (char(32), or the native uuid type on MariaDB 10.7 and later), or char(36)"
        return "models.UUIDField, or CharField(max_length=36)"
