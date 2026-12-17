"""Indexes with expression key parts.

Django's get_constraints() reports an expression key part as a bare None (or
drops it, or misplaces it), so an index on (tenant_id, lower(email)) read as a
plain index on tenant_id: in every export, the MCP tools and the diff. A unique
one claimed tenant_id was unique, and the doctor could report a duplicate or
redundant index that did not exist. A pure expression index vanished.

The snapshot now reads the key parts from each backend's catalogue and carries
them in ``parts``, only on an index with an expression, so plain indexes keep
their old shape. The structure under test is ``testapp.Member``.
"""

from __future__ import annotations

import os

import pytest

from django_joist.cache import schema_cache
from django_joist.diff.differ import SchemaDiffer
from django_joist.doctor.rules import (
    DuplicateIndex,
    ForeignKeyWithoutIndex,
    IndexDuplicatingPrimaryKey,
    PivotWithoutUniqueKey,
    RedundantPrefixIndex,
)
from django_joist.export.exporter import SchemaExporter
from django_joist.introspection import SnapshotBuilder
from django_joist.introspection.data import Index, IndexPart
from django_joist.introspection.fallback import replay_migrations_on_sqlite
from django_joist.introspection.native import _sqlite_key_list
from django_joist.introspection.serializer import SchemaSerializer

LANE = os.environ.get("JOIST_TEST_ENGINE", "sqlite")

#: lower(email) as each backend prints it back, kept verbatim like a type.
LOWER = {
    "sqlite": {"email": 'LOWER("email")', "code": 'LOWER("code")'},
    "postgres": {"email": "lower(email::text)", "code": "lower(code::text)"},
    "mysql": {"email": "lower(`email`)", "code": "lower(`code`)"},
}


def member_indexes(snapshot):
    (member,) = [t for t in snapshot["tables"] if t["name"] == "testapp_member"]
    return {i["name"]: i for i in member["indexes"]}


# -- each backend's catalogue ---------------------------------------------------
@pytest.mark.django_db
def test_a_mixed_index_carries_its_parts_in_key_order():
    index = member_indexes(schema_cache().rebuild("default"))["member_tenant_email_idx"]
    assert index == {
        "name": "member_tenant_email_idx",
        "columns": ["tenant_id"],
        "parts": [{"column": "tenant_id"}, {"expression": LOWER[LANE]["email"]}],
        "unique": False,
    }


@pytest.mark.django_db
def test_a_unique_index_with_the_expression_first_keeps_that_order():
    # MySQL's get_constraints() lists this one as (tenant_id, None): the
    # catalogue's own key order is what the snapshot carries.
    index = member_indexes(schema_cache().rebuild("default"))["member_email_tenant_uniq"]
    assert index["parts"] == [{"expression": LOWER[LANE]["email"]}, {"column": "tenant_id"}]
    assert index["columns"] == ["tenant_id"]
    assert index["unique"] is True


@pytest.mark.django_db
def test_an_expression_alone_is_an_index_and_drops_its_sort_order():
    # It used to leave the snapshot altogether.
    index = member_indexes(schema_cache().rebuild("default"))["member_code_lower_idx"]
    assert index["columns"] == []
    assert index["parts"] == [{"expression": LOWER[LANE]["code"]}]


@pytest.mark.django_db
def test_a_plain_column_index_keeps_its_old_shape():
    index = member_indexes(schema_cache().rebuild("default"))["member_code_idx"]
    assert index == {"name": "member_code_idx", "columns": ["code"], "unique": False}


def test_the_replay_carries_the_parts(django_db_blocker, settings_overrides):
    # The degraded mode builds the same model on SQLite, whatever the live
    # backend, so the parts come back in SQLite's spelling.
    settings_overrides("fallback.enabled", True)
    with django_db_blocker.unblock():
        snapshot = replay_migrations_on_sqlite("ghost", SnapshotBuilder())
    index = member_indexes(snapshot)["member_tenant_email_idx"]
    assert index["parts"] == [{"column": "tenant_id"}, {"expression": LOWER["sqlite"]["email"]}]


# -- reading SQLite's CREATE INDEX ---------------------------------------------
@pytest.mark.parametrize(
    ("sql", "parts"),
    [
        ('CREATE INDEX "i" ON "t" ("tenant_id", (LOWER("email")))', ['"tenant_id"', 'LOWER("email")']),
        ('CREATE INDEX "i" ON "t" ((LOWER("code")) DESC)', ['LOWER("code")']),
        ("CREATE INDEX i ON t (lower(a) COLLATE NOCASE ASC, b)", ["lower(a)", "b"]),
        # A comma or a parenthesis inside a string or a quoted name is not a split.
        ("CREATE INDEX i ON t (coalesce(a, 'x,)'), \"we(ird\")", ["coalesce(a, 'x,)')", '"we(ird"']),
        ("CREATE UNIQUE INDEX i ON [my table] (substr(a, 1, 3), b) WHERE b IS NOT NULL", ["substr(a, 1, 3)", "b"]),
        # Parentheses that wrap only part of the expression stay.
        ("CREATE INDEX i ON t ((a) + (b))", ["(a) + (b)"]),
        ("not an index", []),
    ],
)
def test_the_sqlite_key_list_is_read_as_written(sql, parts):
    assert _sqlite_key_list(sql) == parts


# -- serialization ------------------------------------------------------------------
def test_the_serializer_writes_parts_only_when_there_are_some():
    serializer = SchemaSerializer()
    plain = serializer.index(Index(name="i", columns=("a",), unique=False))
    mixed = serializer.index(
        Index(name="j", columns=("a",), unique=True, parts=(IndexPart(column="a"), IndexPart(expression="lower(b)")))
    )
    assert list(plain) == ["name", "columns", "unique"]
    assert list(mixed) == ["name", "columns", "parts", "unique"]
    assert mixed["parts"] == [{"column": "a"}, {"expression": "lower(b)"}]


# -- exports --------------------------------------------------------------------------
def member(indexes):
    return {
        "name": "members",
        "columns": [
            {"name": "id", "type": "bigint", "nullable": False, "default": None},
            {"name": "tenant_id", "type": "bigint", "nullable": False, "default": None},
            {"name": "email", "type": "varchar(255)", "nullable": False, "default": None},
        ],
        "primary_key": ["id"],
        "indexes": indexes,
        "foreign_keys": [],
    }


MIXED = {
    "name": "members_tenant_email",
    "columns": ["tenant_id"],
    "parts": [{"column": "tenant_id"}, {"expression": "lower(`email`)"}],
    "unique": True,
}
ALONE = {"name": "members_email_lower", "columns": [], "parts": [{"expression": "lower(email)"}], "unique": False}


def test_dbml_writes_each_expression_in_backticks():
    # A DBML expression cannot hold a backtick, so MySQL's identifier quotes go.
    out = SchemaExporter().generate("dbml", [member([MIXED, ALONE])])
    assert "    (tenant_id, `lower(email)`) [unique]\n" in out
    assert "    `lower(email)`\n" in out


def test_dbml_skips_an_index_with_no_key_at_all():
    out = SchemaExporter().generate("dbml", [member([{"name": "x", "columns": [], "unique": False}])])
    assert "indexes {" not in out


def test_markdown_lists_the_real_key():
    out = SchemaExporter().generate("markdown", [member([MIXED])])
    assert "members_tenant_email (tenant_id, lower(`email`)) UNIQUE" in out


def test_llm_marks_no_column_unique_from_an_index_with_an_expression():
    out = SchemaExporter().generate("llm", [member([MIXED])])
    tenant = next(line for line in out.splitlines() if "tenant_id" in line)
    assert "unique" not in tenant.lower()


# -- the diff -------------------------------------------------------------------------
def test_the_diff_compares_the_parts():
    def snap(index):
        return {"connection": "default", "generated_at": "2026-01-01T00:00:00+00:00", "tables": [member([index])]}

    to_upper = {**MIXED, "parts": [{"column": "tenant_id"}, {"expression": "upper(`email`)"}]}
    diff = SchemaDiffer().diff(snap(MIXED), snap(to_upper))
    (table,) = diff["tables_changed"]
    (changed,) = table["indexes_changed"]
    assert changed["name"] == "members_tenant_email"
    assert set(changed["changes"]) == {"parts"}

    assert SchemaDiffer().diff(snap(MIXED), snap(dict(MIXED)))["tables_changed"] == []


# -- the doctor -----------------------------------------------------------------------
def doctor(rule, tables):
    return list(rule.check({"connection": "default", "driver": "postgresql", "tables": tables}, "default"))


def test_an_expression_index_is_not_a_duplicate_of_its_column_part():
    plain = {"name": "members_tenant", "columns": ["tenant_id"], "unique": False}
    assert doctor(DuplicateIndex(), [member([plain, MIXED])]) == []


def test_two_identical_expression_indexes_are_still_duplicates():
    (finding,) = doctor(DuplicateIndex(), [member([MIXED, {**MIXED, "name": "again"}])])
    assert "(tenant_id, lower(`email`))" in finding.message


def test_an_expression_index_is_not_a_longer_prefix_of_a_column_index():
    # (tenant_id, email) is not made redundant by (tenant_id, lower(email)).
    plain = {"name": "members_tenant_email_plain", "columns": ["tenant_id", "email"], "unique": False}
    non_unique = {**MIXED, "unique": False}
    assert doctor(RedundantPrefixIndex(), [member([plain, non_unique])]) == []
    # But a plain index on tenant_id is a prefix of either.
    lead = {"name": "members_tenant", "columns": ["tenant_id"], "unique": False}
    (finding,) = doctor(RedundantPrefixIndex(), [member([lead, non_unique])])
    assert "(tenant_id, lower(`email`))" in finding.message


def test_an_expression_index_does_not_duplicate_the_primary_key():
    on_id = {"name": "members_id_lower", "columns": ["id"], "parts": [{"column": "id"}, {"expression": "x"}]}
    assert doctor(IndexDuplicatingPrimaryKey(), [member([{**on_id, "unique": False}])]) == []


def test_an_index_led_by_an_expression_does_not_cover_a_foreign_key():
    table = member([{"name": "i", "columns": ["tenant_id"], "parts": [{"expression": "x"}, {"column": "tenant_id"}]}])
    table["foreign_keys"] = [
        {
            "name": "fk",
            "columns": ["tenant_id"],
            "references_table": "tenants",
            "references_columns": ["id"],
            "on_update": None,
            "on_delete": None,
        }
    ]
    assert [f.code for f in doctor(ForeignKeyWithoutIndex(), [table])] == ["JOIST-IDX-001"]


def test_a_unique_index_with_an_expression_does_not_make_a_pivot_pair_unique():
    def pivot(indexes):
        return {
            "name": "member_tag",
            "columns": [
                {"name": "id", "type": "bigint", "nullable": False, "default": None},
                {"name": "member_id", "type": "bigint", "nullable": False, "default": None},
                {"name": "tag_id", "type": "bigint", "nullable": False, "default": None},
            ],
            "primary_key": ["id"],
            "indexes": indexes,
            "foreign_keys": [
                {
                    "name": f"fk_{c}",
                    "columns": [c],
                    "references_table": c[:-3] + "s",
                    "references_columns": ["id"],
                    "on_update": None,
                    "on_delete": None,
                }
                for c in ("member_id", "tag_id")
            ],
        }

    partial = {
        "name": "u",
        "columns": ["member_id"],
        "parts": [{"column": "member_id"}, {"expression": "abs(tag_id)"}],
        "unique": True,
    }
    assert [f.code for f in doctor(PivotWithoutUniqueKey(), [pivot([partial])])] == ["JOIST-INT-007"]
    whole = {"name": "u", "columns": ["member_id", "tag_id"], "unique": True}
    assert doctor(PivotWithoutUniqueKey(), [pivot([whole])]) == []
