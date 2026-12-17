# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.5.0] - 2026-12-18

### Changed

- The vendored Mermaid moves from 11.17.2 to 12.4.1 - the verbatim
  `dist/mermaid.min.js` of that npm release, as before. Mermaid 12 records
  every table and column name exactly as 11.17 did, so the generated
  definitions do not change. A `JOIST["diagram"]["mermaid_url"]` pointing at a
  CDN copy of 11.17 keeps working.
- The dashboard footer says how much of the schema is on screen. It reads
  "9 of 15 tables" when `excluded_tables` removed some, and it follows the
  filter and the focus, so a filtered diagram reads "2 of 9 tables" instead of
  repeating the full count. The schema endpoint and `django_joist.payload()`
  carry a new `excluded` field, `{"count": n}`: how many tables the exclusions
  removed, never which. A payload without it, from an older Joist or built by
  hand, reads as none excluded.
- `joist_show` ends with the same count, "9 of 15 tables on [default]", and
  tells an empty database ("No tables found") from one whose every table is
  excluded ("Every table on database [default] is excluded by config").
- The dashboard paints before Mermaid has loaded. The diagram library, about
  1 MB, used to block the page from rendering until it had downloaded and run,
  which on a slow connection meant seconds of blank screen. It now loads
  deferred, so the toolbar and page appear straight away and the diagram
  follows. This applies to the self-hosted copy and to a
  `JOIST["diagram"]["mermaid_url"]` CDN alike. If your project overrides the
  `joist/index.html` template, add `defer` to its Mermaid `<script>` to get
  this; the dashboard works either way.

### Added

- Python 3.15 is supported and tested, with Django 6.1 (6.1.3 or later), the
  only Django release that supports it so far.
- `manage.py joist_check`, an alias for `joist_doctor`, with the same options,
  output and exit codes.
- Cmd-K (Ctrl-K on Windows and Linux) jumps to the Focus picker from anywhere
  on the dashboard, the Filter field included, with its list of tables open
  and ready to type into. At 1024px and below, where the picker is folded
  behind the ⋯ button, the shortcut opens that panel first. A host page that
  embeds the dashboard and handles Ctrl-K itself keeps it. The shortcut is
  announced to screen readers through `aria-keyshortcuts`; if your project
  overrides the `joist/index.html` template, copy the attribute onto
  `#joist-focus` to get it. The shortcut itself works either way.
- Three new schema doctor rules. The first two run under the `recommended`
  preset, so a `joist_doctor` run in CI can report findings it did not report
  before, and `--fail-on=error` turns the build red on `JOIST-INT-008`.
  - `JOIST-INT-004` (warning): the same foreign key declared more than once on
    a table. Composite keys are compared as a set of column pairs, so listing
    the columns in another order is still a duplicate.
  - `JOIST-INT-008` (error): a foreign key that references columns which are
    not exactly the primary key or the key of a unique index. MySQL up to 8.3,
    MariaDB and SQLite accept this; on MySQL and MariaDB one child row can then
    match several parent rows, and SQLite fails writes to the child table with
    "foreign key mismatch". A unique index on an expression, such as
    `Lower("email")`, does not make the plain column unique. Django refuses such
    a `to_field` itself, so this finds raw-SQL, legacy or unmanaged keys.
  - `JOIST-TYP-009` (warning, heuristic, `strict` preset only): a `uuid` or
    `ulid` column, or a `*_uuid` / `*_ulid` foreign key column, stored as a
    varchar wider than the identifier (36 characters for a UUID, 26 for a
    ULID). The hint points at `models.UUIDField`. SQLite is checked too.

### Fixed

- Native controls follow the theme chosen in the dashboard, not the operating
  system. The page declared `color-scheme: light dark` whatever the toggle
  said, so on a machine set to dark, a dashboard switched to light kept dark
  checkboxes, selects and scrollbars in a light toolbar, and the other way
  round. Light and dark now set their own `color-scheme`; auto still follows
  the system.
- The theme and legend buttons look the same in every browser. Their icons
  were text characters no Joist font carries (`▤`, `◐`, `☀`, `☾`), so each
  browser drew them from its own fallback font: in Firefox the half circle was
  smaller, the sun a thin asterisk and the moon filled. They are now SVG at the
  same size and stroke as the other toolbar icons, and a screen reader names
  the buttons from their title rather than reading out the character. If your
  project overrides the `joist/index.html` template, copy the new buttons.
- The MCP `list_tables` tool writes "1 column" for a one-column table, not
  "1 columns", as it already did for foreign keys.
- An index with an expression is no longer shown as a plain index on its
  columns, or left out. Django's introspection drops the expression part, so an
  index on `(tenant_id, Lower("email"))` appeared everywhere as an index on
  `tenant_id`: in every export, the MCP tools and the schema diff. A unique one
  claimed `tenant_id` was unique, and the doctor could report a duplicate or
  redundant index that did not exist, or take a pivot pair as covered when it
  was not. An index on an expression alone was missing altogether. Joist now
  reads the key parts from each database's catalogue (PostgreSQL, MySQL 8.0.13
  and later, SQLite; MariaDB has no expression indexes), and an index with an
  expression carries them in a new `parts` field, in key order, each
  expression exactly as the database prints it. `columns` keeps only real
  column names, and a plain column index is serialized exactly as before, so a
  committed `joist_export --check` file only moves where the schema has
  expression indexes. A diff baseline saved before this release reports each
  such index as changed, or added, once.
- One table or column name Mermaid rejects no longer blanks the whole diagram.
  A column starting with a digit (`429_error_date`), a column called `pk`, `fk`
  or `uk`, a `$`, a space or a quote in a name, or a table called `style`, `one`
  or `to` made Mermaid reject the whole definition, so the dashboard showed
  "Diagram failed to render", and `joist_export --format=mermaid` (and the MCP
  `get_schema` tool) wrote a definition no renderer accepts. Such names are now
  rewritten for Mermaid only. The dashboard still shows every real name. In the
  Mermaid export a rewritten table keeps its real name as its label, and a
  rewritten column keeps it in the column's comment. Only names Mermaid would
  reject are touched, so a schema that rendered before exports byte for byte as
  it did, and a committed `--check` file does not move.
- The DBML export opens in dbdiagram.io whatever the table and column names
  are. Every name was written bare, so a name with a space, a `$`, a `%`, or
  an accented or non-Latin letter made the file invalid DBML, and the MCP
  `get_schema` tool, which defaults to DBML, served the same file. Such names
  are now double-quoted in the table, its columns, its indexes and its `Ref:`
  lines. DBML cannot hold a double quote or a line break inside a name, so
  those become `_`. Names that were already valid, a leading digit included,
  export exactly as before.
- The DBML export writes a string default as one DBML string on SQLite and
  PostgreSQL. Those databases report it as an SQL literal (`'draft'`, or
  `'draft'::character varying` on PostgreSQL), and the export quoted it
  again, so it came out as `'\'draft\''`. It now unwraps the literal, drops
  the PostgreSQL cast and writes `'draft'`. MySQL, which reports the bare
  value, was not affected. The other formats still show the default as the
  database reports it. A committed `joist_export --format=dbml --check` file
  with such defaults will report drift once.

## [0.4.0] - 2026-11-09

### Added

- `django_joist.payload(alias=None)` returns the dict the dashboard runs on,
  in process and with no HTTP request: the snapshot with `excluded_tables`
  filtered out, plus the `diff`, the `doctor` report and the
  `diff_unavailable` / `cache_unavailable` flags, none of which `schema()`
  carries. The JSON endpoint now serves the result of the same function, so
  the two cannot differ. It runs no authorization, which belongs to whatever
  page exposes it, and raises `ValueError` for an alias Joist does not manage.
- The diagram can run on a payload embedded in the page instead of fetching
  the schema endpoint. `django_joist.views.embedded_dashboard(request,
  alias=None)` serves the dashboard page with `payload()` written into it,
  for a view of your own to gate (`staff_member_required`, say); a template
  of your own can do the same with `{{ payload|json_script:"joist-payload" }}`
  inside the `joist-app` container. No schema request is made, and filter,
  focus and type labels still work client-side. A malformed block is reported
  in a banner rather than silently fetched. Joist's own dashboard is
  unchanged and keeps fetching.

### Fixed

- `joist_export --check` now prints a regenerate command that repeats the
  run's `--format`, table filters, `--focus`/`--depth`, `--compact` and
  `--no-annotations`. It used to suggest only `--output`, which rewrote the
  file in the default format, so the next check still failed.

## [0.3.1] - 2026-09-30

### Added

- `joist_install_agent` accepts the full MCP server command after `--`, for
  projects where the agent cannot run the project's Python directly, e.g.
  `joist_install_agent -- docker exec -i web python manage.py joist_mcp`.

### Fixed

- `joist_install_agent` no longer resolves symlinks in the interpreter path.
  A virtualenv's `python` is a symlink to the base interpreter, so 0.3.0 wrote
  an interpreter that could not import Django or the project. Entries written
  by 0.3.0 are updated on the next run. A bare `--python` name is now looked up
  on `PATH`.
- `joist_install_agent` accepts an entry that `claude mcp add` wrote for the
  same command (with the default `type` and an empty `env`) instead of
  reporting it as customized.
- The bundled skills no longer tell the agent to run `python manage.py`
  directly when MCP is unavailable. They now use the same command prefix as the
  project's `joist` MCP server entry, so the fallback also works for
  containerised projects. `joist_install_agent` recognizes the skills written by
  0.3.0 and updates them instead of reporting them as customized.

## [0.3.0] - 2026-09-30

### Added

- `manage.py joist_install_agent` configures the Joist MCP server for Claude
  Code, Codex, and Cursor, installs the bundled `joist-schema` and
  `joist-model-review` skills, and adds a pointer to `AGENTS.md`. Re-running it
  preserves unrelated configuration and detects customized Joist entries.

### Changed

- Migration replay on an in-memory SQLite database is now opt-in through
  `JOIST["fallback"]["enabled"] = True`. Django migrations can execute custom
  Python and SQL, including queries against other database aliases. With the
  default setting, an unreachable database now raises the connection error
  instead of presenting an empty or replayed schema.
- When no connection is specified, Joist uses the first alias in
  `JOIST["connections"]`. Reads of an alias outside that list are rejected
  consistently across MCP, HTTP, CLI, and the Python API.

### Fixed

- Schema diff now captures the live structure before `migrate` even when the
  snapshot cache is empty or expired. It records a new baseline only when the
  structure changes, so a no-op `migrate` or `flush` preserves the previous
  diff. Migrations on an unmanaged alias no longer refresh managed aliases.
- The PostgreSQL and MySQL isolation test now registers both database aliases
  with Joist, matching the managed-connection rule enforced by the package.

## [0.2.0] - 2026-09-28

### Added

- An optional MCP server with structure-only responses (`manage.py joist_mcp`),
  exposing the live schema to coding agents over stdio: the five tools
  `list_tables`, `describe_table`, `get_schema`, `focus_table` and
  `get_structural_review`, plus the `joist://schema` resource. Every call rides
  the same cached, `excluded_tables`-filtered snapshot as the dashboard, the
  CLI and the export route. Responses contain only structure; the SQLite
  fallback could execute project migrations when a database was unavailable.
  It adds no dependency: the newline-delimited JSON-RPC stdio transport is
  implemented in the package instead of pulling an MCP SDK (and its web-server
  stack) into the host project's environment, a deliberate divergence from the
  reference's SDK-based server.

- Static analysis: `mypy` (against `django-stubs`, on the shipped package) and
  `ruff` are now development dependencies, configured in `pyproject.toml`,
  enforced by a `lint` CI job and a pre-commit hook.

### Changed

- Python 3.10 through 3.14 are now supported. `requires-python` drops from
  `>=3.13` to `>=3.10`, matching Django 5.2's own floor, and the CI matrix
  covers every combination Django allows instead of 3.13 and 3.14 alone: 5.2 on
  all five Pythons, 6.0 and 6.1 on 3.12+, whose four unsupported pairings are
  excluded. No source change was needed - the code already parses and imports
  on 3.10. The `Django latest` canary moves from Python 3.13 to 3.14, because on
  the 3.10 floor a plain `pip install --upgrade Django` resolves back to 5.2,
  which the matrix already covers.

### Fixed

- The SQLite fallback replay's per-migration retry called
  `MigrationRecorder.add_record`, which does not exist, inside a bare
  `except: pass`. The "fake the failed migration into history" step therefore
  never ran, and every migration after a failure was re-attempted and skipped
  with it. It now calls `record_applied`, and a test fails against the old
  call. Found by the new `mypy` check on its first run.

- `manage.py joist_doctor --format=json` dropped each finding's `confidence`
  and `category`, although `/joist/api/schema` and the MCP server serve them:
  `report.py` claimed all three surfaces shared that one contract, and only the
  HTTP shape was pinned by a test. The CLI now serializes
  `DoctorReport.to_payload` itself, so the three cannot drift apart again, and
  a test asserts the CLI emits that payload byte for byte.

- The demo's `JOIST["annotations"]` named the `sales_order` table and
  `sales_order.total_cents`. The annotator matches the physical table name, and
  the model's is `sales_salesorder`, so neither annotation ever resolved and
  the static showcase shipped without them.

- `django_joist.__version__` was still `0.1.0` while the distribution was
  `0.1.2`; the MCP handshake advertises it as `serverInfo.version`. A test now
  holds it to the installed distribution's metadata, so a bumped
  `pyproject.toml` with an unchanged module fails instead of shipping.

## [0.1.2] - 2026-09-23

### Changed

- The vendored Mermaid moves from 11.16.0 to 11.17.2 - the verbatim
  `dist/mermaid.min.js` of that npm release, as before. The version is now
  recorded in `mermaid.LICENSE` and asserted by `tests/test_static.py`
  together with the bundle's flavour (the IIFE that assigns the `mermaid`
  global), so a swapped file, a forgotten note and an ESM-only build each fail
  there instead of shipping a blank diagram with no error.

- A default palette of its own. The shipped colours were byte-for-byte those
  of the reference implementation, so a default install was indistinguishable
  from it: a navy blueprint on a blue-tinted canvas. The default is now a
  neutral graphite canvas with an indigo ink and a magenta accent, in both
  themes. Only colours changed - the drafting grid, the layout and the JS are
  untouched, and every host-configured `JOIST["theme"]` knob still wins.
- The FK connector lines now meet 3:1 against the canvas in light mode
  (`--bp-rel` was 2.92:1, a pre-existing miss). A new
  `tests/test_palette_contrast.py` holds the whole default palette to 4.5:1
  for text pairs and 3:1 for graphic pairs, in all three palette blocks, and
  fails if the two dark blocks drift apart.

### Fixed

- ``JOIST-INT-003`` no longer reports Django's own ``BigAutoField`` DDL as a
  type mismatch on SQLite. The backend declares such a primary key ``integer``
  (SQLite's rowid alias) and every foreign key pointing at it ``bigint``
  (``BigAutoField.rel_db_type``), so the raw names differ on every foreign key
  of every project on the modern default - all of them on the one engine where
  the two are the same column (both INTEGER affinity). Types are now compared
  by affinity on SQLite, and by name everywhere else, because there they must
  match. On the bundled demo schema this turns 30 errors into 1: the 29 false
  positives go, the deliberate unindexed foreign key stays.

- ``JOIST-INT-003`` compares a fallback snapshot's types by SQLite affinity.
  The replay behind `fallback: true` is SQLite whatever the alias's own
  backend, so on an unreachable PostgreSQL or MySQL database the rule compared
  SQLite's type names under the live vendor's rules and reported every foreign
  key as an error. The other rules are still told the live vendor, as in the
  reference, since the findings are about the real database.

- On MySQL the snapshot keeps the index InnoDB builds for each foreign key.
  InnoDB names it after the constraint and Django's introspection reports the
  two as one entry, which the snapshot read as a foreign key only - Django
  creates no index of its own there, so the key looked unindexed.
  ``JOIST-IDX-001`` reported every such key, and the diagram and exports were
  missing the index.

- The shared popover's explanatory comment no longer renders as visible text at
  the bottom of the dashboard. Django's template lexer matches `{# ... #}`
  comments without `re.DOTALL`, so the wrapped four-line comment was emitted as
  literal text instead of being stripped.

## [0.1.1] - 2026-09-19

### Fixed

- Fallback snapshot replay no longer aborts when one migration fails: the
  remaining migrations are still applied, so the reconstructed structure stays
  as close to the live schema as possible.
- The dashboard's landmark and live-region structure (WCAG 4.1.3): the toolbar
  is a `<header>`, the three overlays are named `<aside>`s, and the notice
  banner is a polite status region, so a failure to load the schema is
  announced and not only drawn.
- The shared popover is a labelled non-modal dialog, so each of the four menus
  it holds (a table's, a column list, an enum list, the export menu) announces
  what it is.

## [0.1.0] - 2026-09-11

Initial release.

### Added

- Live ER diagram of the database structure, rendered with self-hosted Mermaid
  (no CDN, no build step), with map-style pan/zoom, auto-fit and focus mode
  over a table and its foreign-key neighbours.
- Table-name filter and toggling between native DB types and Django-style
  field labels.
- Structure introspection that reads tables, columns, keys, indexes and
  foreign keys only — row data is never queried.
- Multiple database support: list aliases under `JOIST["connections"]` and
  switch diagrams from the toolbar.
- Exports, from the dashboard and from the CLI: PNG/SVG in the browser;
  DBML, JSON, CSV, Markdown data dictionary, Mermaid and a token-trimmed
  `llm` format via `manage.py joist_export`. Deterministic output, with
  `--check` to fail the build when a committed schema file drifts.
- AI grounding context through `joist_export --format=llm`, with annotations
  for business meaning, `--compact` to trim tokens and `--focus`/`--depth` to
  narrow the export to one neighbourhood.
- Schema diff against the last migration, shown in the dashboard's Changes
  panel and via `manage.py joist_diff`.
- Schema doctor (`manage.py joist_doctor`): 14 deterministic structure rules
  (missing primary keys, unindexed foreign keys, duplicate and
  prefix-redundant indexes, risky types), console and JSON formatters,
  `--fail-on` exit codes for CI, and the same findings in the dashboard's
  Health panel.
- Management commands `joist_show`, `joist_open`, `joist_diff`,
  `joist_rebuild`, `joist_doctor` and `joist_export`, with exit codes wired
  through a common command base.
- Theme support: light/dark "blueprint" by default, re-skinnable through a
  handful of semantic colour and font settings, served as a same-origin
  stylesheet with no inline styles (CSP-safe).
- Automatic snapshot refresh after every `migrate`, degrading gracefully when
  the cache store is unreachable.
- Gated dashboard routes: on by default when `DEBUG = True`, otherwise
  requires an explicit `enabled` flag plus an email allow-list or a custom
  callable authorizer.

### Security

- Routes answer 404 unless explicitly enabled and denials never confirm that
  the dashboard exists.
- Excluded tables are filtered server-side, so their structure never reaches
  the browser.

[Unreleased]: https://github.com/sforna/django-joist/compare/v0.5.0...HEAD
[0.5.0]: https://github.com/sforna/django-joist/releases/tag/v0.5.0
[0.4.0]: https://github.com/sforna/django-joist/releases/tag/v0.4.0
[0.3.1]: https://github.com/sforna/django-joist/releases/tag/v0.3.1
[0.3.0]: https://github.com/sforna/django-joist/releases/tag/v0.3.0
[0.2.0]: https://github.com/sforna/django-joist/releases/tag/v0.2.0
[0.1.2]: https://github.com/sforna/django-joist/releases/tag/v0.1.2
[0.1.1]: https://github.com/sforna/django-joist/releases/tag/v0.1.1
[0.1.0]: https://github.com/sforna/django-joist/releases/tag/v0.1.0
