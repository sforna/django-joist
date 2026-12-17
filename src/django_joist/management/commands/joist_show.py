"""Print the database structure as a terminal table: the text counterpart to
the visual dashboard. Structure only (table, column count, foreign-key
count), never row data; reads the same cached, exclusion-filtered snapshot
the diagram does."""

from __future__ import annotations

from django_joist.cache import schema_cache
from django_joist.cli import JoistCommand
from django_joist.selection import without_excluded_tables


class Command(JoistCommand):
    help = "Print the database structure as a table (structure only)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--database",
            default=None,
            help="Show this database alias instead of the first managed alias.",
        )

    def handle(self, *args, **options):
        cache = schema_cache()
        try:
            snapshot = cache.get(options["database"])
        except ValueError as exc:
            self.stderr.write(str(exc))
            return 2
        if cache.last_error:
            self.stdout.write(
                self.style.WARNING(f"Cache unavailable ({cache.last_error}); snapshot built live.")
            )
        connection = snapshot["connection"]
        known = snapshot.get("tables", [])
        tables = without_excluded_tables(known, connection)

        if not tables:
            # Two different answers: an empty database, and one whose every
            # table the exclusions removed. The second is a configuration
            # question, not a schema one.
            self.stdout.write(
                self.style.WARNING(
                    f"No tables found for database [{connection}]."
                    if not known
                    else f"Every table on database [{connection}] is excluded by config."
                )
            )
            return 0

        rows = [
            (t["name"], len(t.get("columns", [])), len(t.get("foreign_keys", [])))
            for t in tables
        ]
        header = ("Table", "Columns", "Foreign keys")
        widths = [max(len(h), *(len(str(r[i])) for r in rows)) for i, h in enumerate(header)]
        line = "+".join("-" * (w + 2) for w in widths)
        line = f"+{line}+"

        def fmt(row):
            return "| " + " | ".join(str(v).ljust(w) for v, w in zip(row, widths, strict=True)) + " |"

        self.stdout.write(line)
        self.stdout.write(fmt(header))
        self.stdout.write(line)
        for row in rows:
            self.stdout.write(fmt(row))
        self.stdout.write(line)

        fallback = " (SQLite fallback)" if snapshot.get("fallback") else ""
        self.stdout.write(self.style.SUCCESS(f"{_scope(len(tables), len(known))} on [{connection}]{fallback}."))
        self.stdout.write("See the diagram with manage.py joist_open.")
        return 0


def _scope(shown: int, known: int) -> str:
    """"9 tables", or "9 of 15 tables" when the exclusions removed some: the
    dashboard footer's wording, so the two say the same about one database."""
    if shown >= known:
        return f"{shown} {'table' if shown == 1 else 'tables'}"
    return f"{shown} of {known} {'table' if known == 1 else 'tables'}"
