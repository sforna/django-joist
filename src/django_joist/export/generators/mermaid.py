"""A Mermaid ``erDiagram`` definition for the given tables.

The server-side counterpart of the dashboard's client-side generator
(``static/joist/js/mermaid-definition.js``, native-label path). Native types
only: the browser's "django" short-label mode is an interactive UI toggle
with no CLI flag, so it is not ported here. Per-column PK/FK badges are
derived from ``primary_key`` and ``foreign_keys[].columns``.

Mermaid has no clean place for annotations or global notes, so both are
omitted here by design; the other formats carry them.

It differs from the dashboard on purpose where there is no render: a column
name Mermaid rejects becomes a readable token with the real name in its
comment, where the dashboard quotes it in backticks. The identifier rules port
the reference's PHP ``MermaidGenerator`` and the dashboard's predicates, and its
output is pinned to the same committed fixtures, which the JS suite parses with
real Mermaid (``tests/fixtures/mermaid/``).
"""

from __future__ import annotations

import re
from typing import Any

_ENUM_SET = re.compile(r"^\s*(enum|set)\b[\s\S]*$", re.IGNORECASE)
_NON_WORD = re.compile(r"[^A-Za-z0-9]+")
_EDGES = re.compile(r"^_+|_+$")

# -- identifiers --------------------------------------------------------------
# Mermaid's ER lexer rejects some legal SQL names (a leading digit, `pk`, `$`,
# whitespace, a table called `style`), and one rejected name fails the whole
# diagram. A name is rewritten only when Mermaid would reject it or record
# something else, so a schema that parses today keeps its exact output.
#
# Python's `re` is not the JavaScript engine the lexer runs on, so its
# defaults are spelled out: _SPACE is JavaScript's \s, _DOT is JavaScript's
# `.`, every whole-string test uses fullmatch (a `$` matches before a final
# \n), and no pattern uses re.IGNORECASE or str.lower() where case matters:
# both fold non-ASCII letters (the Kelvin sign into `k`) that the lexer does
# not. `µ` is listed because the lexer's own `i` folds it into range.
_SPACE = "\t\n\x0b\x0c\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
_DOT = "[^\n\r\u2028\u2029]"
_ATTRIBUTE_CLASS = "A-Za-z0-9\\-_\\[\\]().,*\xb5\xc0-\U0010ffff"
_ATTRIBUTE_START = "*A-Za-z_\xb5\xc0-\U0010ffff"

_LEADING_SPACE = re.compile(f"[{_SPACE}]")
_KEY_KEYWORD = re.compile(r"[PpFfUu][Kk](?![A-Za-z0-9_])")
_ATTRIBUTE_WORD = re.compile(f"[{_ATTRIBUTE_START}][{_ATTRIBUTE_CLASS}]*")
_ATTRIBUTE_START_RE = re.compile(f"[{_ATTRIBUTE_START}]")
_ATTRIBUTE_REJECTED = re.compile(f"[^{_ATTRIBUTE_CLASS}]|[{_SPACE}]")
# The lexer's generic-type rule: two `~`, no whitespace before the first or after the last.
_GENERIC_WORD = re.compile(f"[^{_SPACE}]*~{_DOT}*~[^{_SPACE}]*")

_ENTITY_WORD = re.compile(r"(?:[^\x00-\x7f]|[A-Za-z0-9_\-*.])+")
_ENTITY_REJECTED = re.compile(f"[^A-Za-z0-9_\\-*.\x80-\U0010ffff]|[{_SPACE}]")
_ENTITY_KEYWORD = re.compile(r"(?:(?:erdiagram|classdef|class|style|one|many|to)(?![a-z0-9_])|u[.-]|\.\.|\.-|--|-\.)")
_DIRECTION = re.compile(f"direction[{_SPACE}]+(?:tb|bt|rl|lr)")
# A leading digit lexes as a cardinality or a number; only a whole number is a name.
_ENTITY_NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?")

_LINE_BREAKS = re.compile(r"[\r\n]+")
# `direction TB` on a line is the layout directive; its `i` is entity-coded.
_DIRECTION_I = re.compile(
    f"(?<=[Dd])[Ii](?=[Rr][Ee][Cc][Tt][Ii][Oo][Nn][{_SPACE}]+(?:[Tt][Bb]|[Bb][Tt]|[Rr][Ll]|[Ll][Rr]))"
)
# What a quoted token cannot hold, and `#code;` text Mermaid would decode.
_TEXT_CODED = re.compile(r'["%\\~]|#(?=[A-Za-z0-9_]+;)')
_ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def _entity_code(match: re.Match[str]) -> str:
    return f"#{ord(match.group(0))};"


def is_safe_column(name: str) -> bool:
    """Whether Mermaid records this column name verbatim."""
    if _LEADING_SPACE.match(name) or _KEY_KEYWORD.match(name):
        return False
    return bool(_ATTRIBUTE_WORD.fullmatch(name) or _GENERIC_WORD.fullmatch(name))


def is_safe_table(name: str) -> bool:
    """Whether Mermaid records this table name verbatim, in a block and in an edge.

    A name that starts with non-ASCII whitespace is aliased even though Mermaid
    11.17 keeps it, so the definition also parses on older renderers."""
    lower = name.translate(_ASCII_LOWER)
    if (
        not _ENTITY_WORD.fullmatch(name)
        or _LEADING_SPACE.match(name)
        or _ENTITY_KEYWORD.match(lower)
        or _DIRECTION.search(lower)
    ):
        return False
    return not ("0" <= name[:1] <= "9") or bool(_ENTITY_NUMBER.fullmatch(name))


class MermaidGenerator:
    def generate(self, tables: list[dict[str, Any]], notes: list[str] | None = None) -> str:
        ids = self._table_ids([t["name"] for t in tables])
        entities = [self._entity_block(t, ids[t["name"]]) for t in tables]

        # An edge is emitted only when BOTH endpoints are in the subset, so a
        # filtered/focused export never conjures a phantom entity.
        relationships: list[str] = []
        for table in tables:
            for fk in table.get("foreign_keys") or []:
                if fk["references_table"] not in ids:
                    continue
                if fk["references_table"] == table["name"]:
                    # Self-reference: shown as a "self-ref" column note (see
                    # _entity_block), not a self-loop edge.
                    continue
                label = self._label(fk.get("name") or "_".join(fk["columns"]))
                relationships.append(f"  {ids[fk['references_table']]} ||--o{{ {ids[table['name']]} : \"{label}\"")

        return "\n".join(["erDiagram", *entities, *relationships])

    # -- internals ---------------------------------------------------------
    def _entity_block(self, table: dict[str, Any], id_: str) -> str:
        primary_key = table.get("primary_key") or []
        foreign_keys = table.get("foreign_keys") or []
        fk_columns = [c for fk in foreign_keys for c in fk["columns"]]
        self_ref_columns = [
            c for fk in foreign_keys if fk["references_table"] == table["name"] for c in fk["columns"]
        ]

        lines = []
        for column in table.get("columns") or []:
            type_ = self._mermaid_type(column["type"])
            badge = self._key_badge(column["name"], primary_key, fk_columns)
            name = self._column_name(column["name"])
            # There is no render to write a rewritten name back into, so the
            # real name goes in the comment, beside the self-ref note.
            comments = [
                *([self._text(column["name"])] if name != column["name"] else []),
                *(["self-ref"] if column["name"] in self_ref_columns else []),
            ]
            note = f' "{", ".join(comments)}"' if comments else ""
            lines.append((f"    {type_} {name}" + (f" {badge}" if badge else "") + note).rstrip(" \t\n\r\0\x0b"))
        head = id_ if id_ == table["name"] else f'{id_}["{self._text(table["name"])}"]'
        return "\n".join([f"  {head} {{", *lines, "  }"])

    @staticmethod
    def _column_name(name: str) -> str:
        """The attribute token for a column: the name when Mermaid accepts it,
        otherwise a readable token (whitespace and each rejected character as
        ``_``, and ``_`` in front of a bad first character or a key keyword).
        The same as mermaidReadableName() in mermaid-definition.js."""
        if is_safe_column(name):
            return name
        token = _ATTRIBUTE_REJECTED.sub("_", name)
        if not _ATTRIBUTE_START_RE.match(token):
            token = f"_{token}"
        if _KEY_KEYWORD.match(token):
            token = f"_{token}"
        return token

    @staticmethod
    def _table_ids(names: list[str]) -> dict[str, str]:
        """The entity id for every table: the name itself when Mermaid accepts
        it, otherwise ``t_<name>`` shown under its real name through an alias.
        Ids that collide get ``_2``, ``_3`` in table order; a real name is never
        taken over."""
        ids: dict[str, str] = {}
        taken = {name for name in names if is_safe_table(name)}
        for name in names:
            if name in taken:
                ids[name] = name
                continue
            base = "t_" + _ENTITY_REJECTED.sub("_", name)
            id_, n = base, 2
            while id_ in taken:
                id_, n = f"{base}_{n}", n + 1
            taken.add(id_)
            ids[name] = id_
        return ids

    @staticmethod
    def _label(text: str) -> str:
        """Text for a quoted relationship label: one line, no bare quote, and no
        ``direction TB`` for the lexer to mistake for the layout directive."""
        text = _LINE_BREAKS.sub(" ", text).replace('"', "#34;")
        return _DIRECTION_I.sub(_entity_code, text)

    @classmethod
    def _text(cls, text: str) -> str:
        """Text for an alias label or a column comment: on top of _label(), what
        the quoted token cannot hold, and ``#code;`` text, are entity-coded."""
        return cls._label(_TEXT_CODED.sub(_entity_code, text))

    @staticmethod
    def _mermaid_type(native_type: str | None) -> str:
        """Collapse a native type into a single Mermaid-safe token: Mermaid
        splits attributes on whitespace, so ``bigint unsigned`` and
        ``varchar(255)`` must become one word. enum/set value lists collapse
        to the keyword so a long list does not blow out the column width."""
        label = _ENUM_SET.sub(r"\1", str(native_type or ""))
        label = _EDGES.sub("", _NON_WORD.sub("_", label.strip()))
        return label or "unknown"

    @staticmethod
    def _key_badge(name: str, primary_key: list[str], fk_columns: list[str]) -> str:
        return ", ".join(
            badge
            for badge in (
                "PK" if name in primary_key else None,
                "FK" if name in fk_columns else None,
            )
            if badge
        )
