"""JOIST-INT-004 (duplicate foreign key), JOIST-INT-008 (foreign key to a key
that is not unique) and JOIST-TYP-009 (UUID or ULID in a wider varchar).

Ported from the reference's 1.16.0 rules and their test cases, plus what
differs in Joist: SQLite's foreign keys carry positional stand-in names
(``fk_0``), a replay is SQLite whatever the live backend, and TYP-009 also
reads SQLite's declared types.
"""

from __future__ import annotations

import pytest

from django_joist.doctor.enums import Confidence, Severity
from django_joist.doctor.rules import DuplicateForeignKey, InvalidReferencedKey, UuidAsVarchar


def col(name, type_="bigint", nullable=False):
    return {"name": name, "type": type_, "nullable": nullable, "default": None}


def table(name, columns=None, pk=("id",), indexes=(), fks=()):
    return {
        "name": name,
        "columns": columns if columns is not None else [col("id")],
        "primary_key": list(pk),
        "indexes": list(indexes),
        "foreign_keys": list(fks),
    }


def fk(name, columns, ref_table, ref_columns=("id",)):
    return {
        "name": name,
        "columns": list(columns),
        "references_table": ref_table,
        "references_columns": list(ref_columns),
        "on_update": None,
        "on_delete": None,
    }


def idx(name, columns, unique=False, parts=None):
    out = {"name": name, "columns": list(columns), "unique": unique}
    if parts is not None:
        out["parts"] = parts
    return out


def check(rule, tables, driver="postgresql", **extra):
    return list(rule.check({"connection": "default", "driver": driver, "tables": tables, **extra}, "default"))


# -- JOIST-INT-004 ---------------------------------------------------------------
def test_int004_is_a_high_confidence_warning():
    rule = DuplicateForeignKey()
    assert (rule.confidence, rule.default_severity) == (Confidence.HIGH, Severity.WARNING)


def test_int004_flags_a_foreign_key_declared_twice_on_the_same_column():
    copies = [fk("a", ["user_id"], "users"), fk("b", ["user_id"], "users")]
    posts = table("posts", [col("id"), col("user_id")], fks=copies)
    (finding,) = check(DuplicateForeignKey(), [posts])
    assert (finding.code, finding.table, finding.column) == ("JOIST-INT-004", "posts", "b")
    assert finding.message == 'Foreign key "b" duplicates "a"; both constrain (user_id) to "users".'


def test_int004_flags_a_composite_key_listed_in_another_order():
    first = fk("a", ["x", "y"], "pairs", ["px", "py"])
    second = fk("b", ["y", "x"], "pairs", ["py", "px"])
    (finding,) = check(DuplicateForeignKey(), [table("t", fks=[first, second])])
    assert finding.column == "b"


@pytest.mark.parametrize(
    ("first", "second"),
    [
        # Two different referenced tables.
        (fk("a", ["user_id"], "users"), fk("b", ["user_id"], "admins")),
        # The same columns, paired differently.
        (fk("a", ["x", "y"], "pairs", ["px", "py"]), fk("b", ["x", "y"], "pairs", ["py", "px"])),
        # A single key that is part of a composite one.
        (fk("a", ["x"], "pairs", ["px"]), fk("b", ["x", "y"], "pairs", ["px", "py"])),
    ],
)
def test_int004_is_clean_for_keys_that_differ(first, second):
    assert check(DuplicateForeignKey(), [table("t", fks=[first, second])]) == []


def test_int004_reports_every_extra_copy():
    copies = [fk(n, ["user_id"], "users") for n in ("a", "b", "c")]
    assert [f.column for f in check(DuplicateForeignKey(), [table("t", fks=copies)])] == ["b", "c"]


@pytest.mark.parametrize("snapshot", [{"driver": "sqlite"}, {"driver": "postgresql", "fallback": True}])
def test_int004_names_the_columns_once_where_the_names_are_positional(snapshot):
    # SQLite names no constraint: fk_0, fk_1 are positions, not names.
    copies = [fk(n, ["user_id"], "users") for n in ("fk_0", "fk_1", "fk_2")]
    snap = {"connection": "default", "tables": [table("t", fks=copies)], **snapshot}
    (finding,) = list(DuplicateForeignKey().check(snap, "default"))
    assert finding.column == "user_id"
    assert finding.message == 'The foreign key on (user_id) to "users" is declared more than once.'


# -- JOIST-INT-008 ---------------------------------------------------------------
USERS = table("users", [col("id"), col("email", "varchar(255)")], indexes=[idx("users_email", ["email"])])


def test_int008_is_a_high_confidence_error():
    rule = InvalidReferencedKey()
    assert (rule.confidence, rule.default_severity) == (Confidence.HIGH, Severity.ERROR)


def test_int008_flags_a_key_to_a_column_with_only_a_plain_index():
    posts = table("posts", [col("id"), col("author_email")], fks=[fk("f", ["author_email"], "users", ["email"])])
    (finding,) = check(InvalidReferencedKey(), [USERS, posts])
    assert (finding.code, finding.table, finding.column) == ("JOIST-INT-008", "posts", "author_email")
    assert finding.message == (
        'Foreign key "posts.author_email" references "users.email", which is not a primary key or unique.'
    )
    assert "several parent rows" in finding.hint


def test_int008_says_on_sqlite_that_writes_fail():
    posts = table("posts", [col("id"), col("author_email")], fks=[fk("fk_0", ["author_email"], "users", ["email"])])
    (finding,) = check(InvalidReferencedKey(), [USERS, posts], driver="sqlite")
    assert "foreign key mismatch" in finding.hint


def test_int008_flags_a_key_wider_than_a_unique_key_without_claiming_several_parents():
    parents = table("parents", [col("id"), col("code")])
    children = table("children", fks=[fk("f", ["parent_id", "code"], "parents", ["id", "code"])])
    (finding,) = check(InvalidReferencedKey(), [parents, children])
    assert finding.column == "f"
    assert "contain the unique key (id)" in finding.hint
    assert "several parent rows" not in finding.hint


@pytest.mark.parametrize(
    ("parent", "references"),
    [
        (table("users"), ["id"]),
        (table("users", [col("id"), col("email")], indexes=[idx("u", ["email"], unique=True)]), ["email"]),
        # A unique index listed in another order.
        (table("users", [col("id"), col("a"), col("b")], indexes=[idx("u", ["b", "a"], unique=True)]), ["a", "b"]),
        # A composite primary key.
        (table("users", [col("a"), col("b")], pk=("a", "b")), ["b", "a"]),
    ],
)
def test_int008_is_clean_for_a_primary_or_unique_key(parent, references):
    child = table("child", fks=[fk("f", ["x"] * len(references), "users", references)])
    assert check(InvalidReferencedKey(), [parent, child]) == []


@pytest.mark.parametrize(
    ("parent", "references"),
    [
        # One column of a composite primary key.
        (table("users", [col("a"), col("b")], pk=("a", "b")), ["a"]),
        # Columns that are not unique together.
        (table("users", [col("id"), col("a"), col("b")]), ["a", "b"]),
        # A unique index wider than the referenced columns.
        (table("users", [col("id"), col("a"), col("b")], indexes=[idx("u", ["a", "b"], unique=True)]), ["a"]),
        # A unique index on an expression of the column.
        (
            table(
                "users",
                [col("id"), col("email")],
                indexes=[idx("u", [], unique=True, parts=[{"expression": "lower(email)"}])],
            ),
            ["email"],
        ),
    ],
)
def test_int008_flags_a_key_that_is_not_unique(parent, references):
    child = table("child", fks=[fk("f", [f"c{i}" for i in range(len(references))], "users", references)])
    assert [f.code for f in check(InvalidReferencedKey(), [parent, child])] == ["JOIST-INT-008"]


def test_int008_skips_a_referenced_table_outside_the_snapshot():
    posts = table("posts", fks=[fk("f", ["author_email"], "users", ["email"])])
    assert check(InvalidReferencedKey(), [posts]) == []


def test_int008_names_the_columns_of_an_unnamed_composite_key():
    parents = table("parents", [col("a"), col("b")], pk=())
    children = table("children", fks=[fk("fk_0", ["x", "y"], "parents", ["a", "b"])])
    (finding,) = check(InvalidReferencedKey(), [parents, children], driver="sqlite")
    assert finding.column == "x, y"
    assert finding.message.startswith('Foreign key on (x, y) in "children" references "parents.a, b"')


# -- JOIST-TYP-009 ---------------------------------------------------------------
def uuid_table(*columns, fks=()):
    return table("t", [col("id"), *columns], fks=fks)


def test_typ009_is_a_heuristic_warning():
    rule = UuidAsVarchar()
    assert (rule.confidence, rule.default_severity) == (Confidence.HEURISTIC, Severity.WARNING)


@pytest.mark.parametrize(
    ("driver", "type_", "target"),
    [
        ("mysql", "varchar(255)", "char(36)"),
        ("postgresql", "character varying(191)", "the native uuid type"),
        ("sqlite", "varchar(255)", "CharField(max_length=36)"),
    ],
)
def test_typ009_flags_a_uuid_in_a_wider_varchar(driver, type_, target):
    (finding,) = check(UuidAsVarchar(), [uuid_table(col("uuid", type_))], driver=driver)
    assert (finding.code, finding.column) == ("JOIST-TYP-009", "uuid")
    assert finding.message == f'Column "t.uuid" reads as a UUID but is stored as {type_}.'
    assert target in finding.hint


@pytest.mark.parametrize("length", [37, 64, 191, 255])
def test_typ009_flags_any_width_past_the_identifier(length):
    assert len(check(UuidAsVarchar(), [uuid_table(col("UUID", f"varchar({length})"))], driver="mysql")) == 1


@pytest.mark.parametrize(
    ("driver", "type_"),
    [
        ("mysql", "char(36)"),
        ("mysql", "varchar(36)"),
        ("mysql", "char(32)"),  # Django's UUIDField on MySQL
        ("postgresql", "uuid"),
        ("postgresql", "character varying(36)"),
        ("sqlite", "char(32)"),
    ],
)
def test_typ009_is_clean_when_the_column_is_already_sized(driver, type_):
    assert check(UuidAsVarchar(), [uuid_table(col("uuid", type_))], driver=driver) == []


def test_typ009_flags_a_ulid_past_26_and_points_at_char_26():
    (finding,) = check(UuidAsVarchar(), [uuid_table(col("ulid", "character varying(255)"))])
    assert "char(26)" in finding.hint
    assert check(UuidAsVarchar(), [uuid_table(col("ulid", "varchar(26)"))], driver="mysql") == []


def test_typ009_flags_a_uuid_or_ulid_foreign_key_column_even_inside_a_composite_key():
    owner = col("owner_uuid", "varchar(255)")
    batch = col("batch_ulid", "varchar(255)")
    fks = [fk("f", ["owner_uuid", "batch_ulid"], "owners", ["uuid", "ulid"])]
    found = check(UuidAsVarchar(), [uuid_table(owner, batch, fks=fks)], driver="mysql")
    assert [f.column for f in found] == ["owner_uuid", "batch_ulid"]


@pytest.mark.parametrize("name", ["uuid_source", "my_uuid_x", "external_uuid", "user_ulid"])
def test_typ009_leaves_other_names_and_plain_star_uuid_columns_alone(name):
    assert check(UuidAsVarchar(), [uuid_table(col(name, "varchar(255)"))], driver="mysql") == []


def test_typ009_reads_a_replay_as_sqlite():
    # A replay's types are SQLite's declared ones, whatever the live backend,
    # so a PostgreSQL project's replay is read with SQLite's varchar spelling.
    tables = [uuid_table(col("uuid", "varchar(255)"))]
    snap = {"connection": "default", "driver": "postgresql", "fallback": True, "tables": tables}
    (finding,) = list(UuidAsVarchar().check(snap, "default"))
    assert "native uuid type" in finding.hint


def test_typ009_skips_a_backend_it_cannot_read():
    assert check(UuidAsVarchar(), [uuid_table(col("uuid", "varchar(255)"))], driver="oracle") == []
