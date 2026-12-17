"""Table and column names Mermaid's ER grammar rejects, in the Mermaid export.

One such name (a leading digit, `pk`, a `$`, a space, a table called `style`)
used to reach the definition verbatim and fail the whole diagram. Names are now
rewritten only when Mermaid would reject them or record something else.

The rules are a port of the reference's PHP generator, and this generator
renders its committed fixtures byte for byte (tests/fixtures/mermaid/*.mmd). The JS
suite parses those files with real Mermaid (tests/js/mermaid-identifiers.test.js),
so the output here is checked against the Mermaid the dashboard ships.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from django_joist.export.generators.mermaid import MermaidGenerator

FIXTURES = Path(__file__).parent / "fixtures" / "mermaid"
CASES = json.loads((FIXTURES / "mermaid-name-cases.json").read_text(encoding="utf-8"))
FUZZ = json.loads((FIXTURES / "mermaid-name-fuzz.json").read_text(encoding="utf-8"))


def mermaid(tables):
    return MermaidGenerator().generate(tables)


def fixture(name):
    # newline="" keeps a \r inside a name as it is in the file.
    with open(FIXTURES / name, encoding="utf-8", newline="") as handle:
        return handle.read()


def table(name, columns, fks=(), pk=()):
    return {
        "name": name,
        "columns": [
            {"name": c[0], "type": c[1] if len(c) > 1 else "int", "nullable": False, "default": None} for c in columns
        ],
        "primary_key": list(pk),
        "indexes": [],
        "foreign_keys": list(fks),
    }


def fk(name, columns, references_table):
    return {
        "name": name,
        "columns": list(columns),
        "references_table": references_table,
        "references_columns": ["id"],
        "on_update": None,
        "on_delete": None,
    }


# -- the committed fixtures, which the JS suite parses with real Mermaid -------
def test_awkward_schema_matches_the_fixture():
    tables = [
        table("users", [["id"], ["429_error_date", "date"], ["pk"], ["full name"], ["a ~b"]], pk=["id"]),
        table("429_logs", [["id"], ["user_id"]], [fk('fk "quoted"', ["user_id"], "users")]),
        table("a$b", [["id"], ["a$b"], ["a_b"]]),
        table(
            "style",
            [["id"], ["parent_id"], ["fk"]],
            [
                fk("style_parent", ["parent_id"], "style"),
                fk("style_fk", ["fk"], "style"),
                fk("style_ab", ["id"], "a$b"),
            ],
        ),
        table('50% "off"', [["id"]]),
    ]
    assert mermaid(tables) == fixture("awkward-names.mmd")


def test_every_name_case_matches_the_fixture():
    # Every case as one schema: the rejected columns of one table, the accepted
    # ones of another, and each table name as its own table with an edge (a
    # leading digit only fails once an edge references it).
    tables = [
        table("users", [["id"]], pk=["id"]),
        table("columns_rejected", [[n] for n in CASES["columns"]["rejected"]]),
        table("columns_accepted", [[n] for n in CASES["columns"]["accepted"]]),
        *(
            table(name, [["user_id"]], [fk(f"{name}_user", ["user_id"], "users")])
            for name in [*CASES["tables"]["rejected"], *CASES["tables"]["accepted"]]
        ),
    ]
    assert mermaid(tables) == fixture("mermaid-name-cases.mmd")


def test_every_fuzz_name_matches_the_fixture():
    tables = [
        table("users", [["id"]], pk=["id"]),
        table("columns", [[n] for n in FUZZ["names"]]),
        *(table(name, [["user_id"]], [fk("fk", ["user_id"], "users")]) for name in FUZZ["names"]),
    ]
    assert mermaid(tables) == fixture("mermaid-name-fuzz.mmd")


# Except a table name that starts with non-ASCII whitespace: Mermaid 11.17
# records it verbatim, 11.16 did not, and the export keeps aliasing it so the
# file still parses on the older renderers it may land in.
_STRICTER = re.compile("[\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]")


def test_a_fuzz_name_passes_through_exactly_when_mermaid_records_it_verbatim():
    for i, name in enumerate(FUZZ["names"]):
        column = f"\n    int {name}\n" in mermaid([table("t", [[name]])])
        table_kept = f"\n  {name} {{\n" in mermaid([table(name, [["id"]])])
        expected = [FUZZ["columns"][i], FUZZ["tables"][i] and not _STRICTER.match(name)]
        assert [column, table_kept] == expected, json.dumps(name)


def test_the_shared_readable_tokens():
    rewrites = {k: v for k, v in CASES["rewrites"].items() if k != "_comment"}
    for name, token in rewrites.items():
        assert f'\n    int {token} "' in mermaid([table("t", [[name]])]), name


# -- the rules, case by case ---------------------------------------------------
@pytest.mark.parametrize(
    ("name", "line"),
    [
        ("429_error_date", '    int _429_error_date "429_error_date"'),
        ("full name", '    int full_name "full name"'),
        ("pk", '    int _pk "pk"'),
        ("UK", '    int _UK "UK"'),
        ("pk-x", '    int _pk-x "pk-x"'),
        ("-lead", '    int _-lead "-lead"'),
        ("`tick`", '    int _tick_ "`tick`"'),
        ("a~b", '    int a_b "a#126;b"'),
        ('a"b', '    int a_b "a#34;b"'),
        ("0", '    int _0 "0"'),
        # A carriage return, read as the JavaScript lexer's `.` does.
        ("a~\r~b", '    int a___b "a#126; #126;b"'),
    ],
)
def test_a_rejected_column_becomes_a_readable_token_with_its_real_name(name, line):
    assert f"\n{line}\n" in mermaid([table("t", [[name]])]) + "\n"


@pytest.mark.parametrize(
    "name",
    # \u017f is the long s, \u212a the Kelvin sign: the lexer does not fold
    # either into ASCII, so neither is a key keyword.
    [
        *("città", "prezzo_€", "größe", "名前", "col😀", "µs", "\u017f", "\u212a", "p\u212a", "_429_error_date"),
        *("my-col", "x-pk", "PK_id", "pk_x", "a.b", "a,b", "a(b)", "a~b~c", "x~ ~", "*star"),
    ],
)
def test_an_accepted_column_passes_through(name):
    assert f"\n    int {name}\n" in mermaid([table("t", [[name]])])


@pytest.mark.parametrize("name", ["\xa0x", "\u3000", "\ufeffid", "id\n"])
def test_leading_unicode_whitespace_or_a_trailing_newline_is_never_passed_through(name):
    assert f"\n    int {name}" not in mermaid([table("t", [[name]])])
    assert f"\n  {name} {{" not in mermaid([table(name, [["id"]])])


@pytest.mark.parametrize(
    ("name", "head"),
    [
        ("429_logs", 't_429_logs["429_logs"]'),
        ("a b", 't_a_b["a b"]'),
        ("style", 't_style["style"]'),
        ("ONE", 't_ONE["ONE"]'),
        ("one-x", 't_one-x["one-x"]'),
        ("u-x", 't_u-x["u-x"]'),
        ('50% "off"', 't_50___off_["50#37; #34;off#34;"]'),
        ("a\\b", 't_a_b["a#92;b"]'),
    ],
)
def test_a_table_name_is_aliased_only_when_mermaid_rejects_it(name, head):
    assert f"\n  {head} {{\n" in mermaid([table(name, [["id"]])])


@pytest.mark.parametrize(
    "name", ["429", "12.5", "my.table", "my--table", "名前", "città", "only", "u", "pk", "oneself"]
)
def test_an_accepted_table_name_passes_through(name):
    assert f"\n  {name} {{\n" in mermaid([table(name, [["id"]])])


def test_colliding_table_ids_are_deduplicated_without_taking_a_real_name():
    out = mermaid([table("a$b", [["id"]]), table("t_a_b", [["id"]]), table("a b", [["id"]])])
    assert '\n  t_a_b_2["a$b"] {\n' in out
    assert "\n  t_a_b {\n" in out
    assert '\n  t_a_b_3["a b"] {\n' in out


def test_the_direction_directive_is_kept_out_of_an_alias_and_a_label():
    out = mermaid(
        [
            table("users", [["id"]]),
            table("sort direction LR", [["user_id"]], [fk("by direction tb", ["user_id"], "users")]),
        ]
    )
    assert 't_sort_direction_LR["sort d#105;rection LR"] {' in out
    assert ': "by d#105;rection tb"' in out


def test_a_schema_of_ordinary_names_is_unchanged():
    out = mermaid(
        [
            table("users", [["id", "bigint"], ["email", "varchar(255)"]], pk=["id"]),
            table("posts", [["id", "bigint"], ["user_id", "bigint"]], [fk("posts_user_id_fk", ["user_id"], "users")]),
        ]
    )
    assert out == (
        "erDiagram\n"
        "  users {\n"
        "    bigint id PK\n"
        "    varchar_255 email\n"
        "  }\n"
        "  posts {\n"
        "    bigint id\n"
        "    bigint user_id FK\n"
        "  }\n"
        '  users ||--o{ posts : "posts_user_id_fk"'
    )
