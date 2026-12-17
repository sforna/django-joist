import { readFileSync } from 'node:fs';
import { before, describe, test } from 'node:test';
import assert from 'node:assert/strict';
import mermaid from 'mermaid';

import {
  generateErDiagram,
  isMermaidSafeColumn,
  isMermaidSafeTable,
  mermaidColumnName,
  mermaidReadableName,
  mermaidTableIds,
} from '../../src/django_joist/static/joist/js/mermaid-definition.js';

// A table or column name Mermaid's ER grammar rejects used to reach the
// definition verbatim, and one such name blanked the whole diagram. Names are
// now handled at the Mermaid sink, and ONLY when Mermaid would reject them or
// record something else, so every schema that parses today keeps its exact
// output. Ported from the reference (issue #94 there), with its case list and fuzz.
//
// The predicates mirror Mermaid's ER lexer; the oracle tests below pin them to
// the real Mermaid at the vendored version, so an upgrade that changes what it
// accepts turns a test red instead of drifting quietly.

const fixtureUrl = (name) => new URL(`../fixtures/mermaid/${name}`, import.meta.url);
const readFixture = (name) => readFileSync(fixtureUrl(name), 'utf8');

const col = (name, type = 'int') => ({ name, type, nullable: false, default: null });
const table = (name, columns, extra = {}) => ({
  name,
  columns,
  primary_key: [],
  indexes: [],
  foreign_keys: [],
  ...extra,
});

// Mermaid replaces `#code;` entities with placeholders before lexing and turns
// them back at render; decode them so a recorded label compares as text.
function decodeEntities(text) {
  return String(text)
    .replace(/ﬂ°°(\d+)¶ß/g, (_, code) => String.fromCharCode(Number(code)))
    .replace(/ﬂ°(\w+)¶ß/g, (_, name) => ({ quot: '"', amp: '&', lt: '<', gt: '>' })[name] ?? `#${name};`);
}

/**
 * What Mermaid records for a definition, or null when it rejects it. The acc*
 * directives are dropped first: Mermaid sanitises them with DOMPurify, which
 * needs a DOM that Node does not have (the browser lane covers them rendered).
 */
async function record(definition) {
  const text = definition
    .split('\n')
    .filter((line) => !/^\s*acc(Title|Descr):/.test(line))
    .join('\n');
  try {
    const diagram = await mermaid.mermaidAPI.getDiagramFromText(text);
    return [...diagram.db.getEntities().entries()].map(([id, entity]) => ({
      id,
      alias: decodeEntities(entity.alias),
      attributes: entity.attributes.map((a) => ({ name: a.name, comment: decodeEntities(a.comment) })),
    }));
  } catch {
    return null;
  }
}

/** The name Mermaid records for a column, or null when the line is rejected. */
async function recordedColumn(name) {
  const entities = await record(`erDiagram\n  a {\n    int ${name}\n  }`);
  return entities?.[0]?.attributes[0]?.name ?? null;
}

/** The id Mermaid records for a table used in an entity block AND an edge. */
async function recordedTable(name) {
  const entities = await record(`erDiagram\n  ${name} {\n    int x\n  }\n  users ||--o{ ${name} : "x"`);
  // More than two entities means the name was split into phantoms (` 1x`).
  if (entities?.length !== 2) return null;
  return entities.find((e) => e.id !== 'users')?.id ?? null;
}

// Shared with the Python generator tests (tests/test_mermaid_names.py), so both
// sides run the same names.
const CASES = JSON.parse(readFixture('mermaid-name-cases.json'));
const COLUMN_CASES = [...CASES.columns.rejected, ...CASES.columns.accepted];
const TABLE_CASES = [...CASES.tables.rejected, ...CASES.tables.accepted];
// Seeded fuzz names, with what Mermaid does with each (see support/mermaid-name-fuzz.mjs).
const FUZZ = JSON.parse(readFixture('mermaid-name-fuzz.json'));

// Mermaid 11.17 stopped skipping non-ASCII whitespace (U+00A0, U+3000, U+FEFF
// and the rest of \s) before a table name, so it records such a name verbatim.
// Joist still aliases it on purpose: the alias shows the same real name, and a
// definition that keeps it parses on 11.16 too (a CDN mermaid_url, or the
// renderer an export lands in). This is the one place the predicates are
// stricter than the vendored Mermaid; ASCII whitespace it rejects anyway.
const STRICTER_TABLE = /^\s/;

// A quoted label cannot hold a line break, so the generators write it as a space.
const shown = (name) => name.replace(/[\r\n]+/g, ' ');

// The oracle must be the Mermaid the dashboard ships, not whatever the npm range
// resolves to. A bump of one copy without the other fails here, and the fuzz
// verdicts are then regenerated on purpose.
test('runs the oracle on the same Mermaid version that is vendored', () => {
  const vendored = readFileSync(
    new URL('../../src/django_joist/static/joist/vendor/mermaid.min.js', import.meta.url),
    'utf8',
  ).match(/\{version:"(\d+\.\d+\.\d+)"\}/)?.[1];
  const installed = JSON.parse(
    readFileSync(new URL('../../node_modules/mermaid/package.json', import.meta.url), 'utf8'),
  ).version;
  assert.ok(vendored, 'no version found in the vendored Mermaid');
  assert.equal(installed, vendored);
});

before(async () => {
  // The first parse registers the diagram types getDiagramFromText needs.
  await mermaid.parse('erDiagram\n  a {\n    int b\n  }');
});

describe('the safe-name predicates agree with real Mermaid', () => {
  for (const name of COLUMN_CASES) {
    test(`column ${JSON.stringify(name)}`, async () => {
      const verbatim = (await recordedColumn(name)) === name;
      assert.equal(isMermaidSafeColumn(name), verbatim);
      assert.equal(CASES.columns.accepted.includes(name), verbatim);
    });
  }

  for (const name of TABLE_CASES) {
    test(`table ${JSON.stringify(name)}`, async () => {
      const verbatim = (await recordedTable(name)) === name;
      assert.equal(isMermaidSafeTable(name), verbatim && !STRICTER_TABLE.test(name));
      assert.equal(CASES.tables.accepted.includes(name), isMermaidSafeTable(name));
    });
  }

  // The lexer's case-insensitive key keywords fold ASCII only: the Kelvin sign
  // is not `k` to it. The Python port depends on this, so it is pinned here.
  for (const name of ['\u212a', 'p\u212a']) {
    test(`column ${JSON.stringify(name)} with the Kelvin sign`, async () => {
      assert.equal(await recordedColumn(name), name);
      assert.equal(isMermaidSafeColumn(name), true);
    });
  }
});

// Mermaid 11.16 quotes an attribute name in backticks, so the dashboard shows a
// rejected column under its real name with no rewrite. Backticks cannot quote a
// name holding a backtick, one the generic `~` rule claims first, or one with a
// `#code;` entity Mermaid would decode, so those fall back to a readable token.
describe('mermaidColumnName (the dashboard)', () => {
  for (const [name, token] of [
    ['429_error_date', '`429_error_date`'],
    ['pk', '`pk`'],
    ['full name', '`full name`'],
    [' x', '` x`'],
    ['a`b', 'a_b'],
    ['x~ y~ z', 'x__y__z'],
    ['a\rb', 'a_b'],
    ['x #35; y', 'x__35__y'],
  ]) {
    test(`writes ${JSON.stringify(name)} as ${JSON.stringify(token)}`, () => {
      assert.equal(mermaidColumnName(name), token);
    });
  }

  for (const name of COLUMN_CASES.filter((n) => isMermaidSafeColumn(n))) {
    test(`passes the safe ${JSON.stringify(name)} through`, () => {
      assert.equal(mermaidColumnName(name), name);
    });
  }

  for (const name of [...COLUMN_CASES, ...FUZZ.names]) {
    test(`shows ${JSON.stringify(name)} as its real name or a readable token`, async () => {
      const token = mermaidColumnName(name);
      const quoted = token.startsWith('`');
      assert.equal(await recordedColumn(token), quoted ? name : token);
      if (!quoted && token !== name) assert.equal(token, mermaidReadableName(name));
    });
  }
});

// The readable token: what the text exports always use for a rejected column
// (they have no render to quote into, and older renderers may lack backticks).
describe('mermaidReadableName', () => {
  for (const [name, token] of Object.entries(CASES.rewrites).filter(([n]) => n !== '_comment')) {
    test(`rewrites ${JSON.stringify(name)} to ${JSON.stringify(token)}`, () => {
      assert.equal(mermaidReadableName(name), token);
    });
  }

  for (const name of [...COLUMN_CASES, ...FUZZ.names].filter((n) => !isMermaidSafeColumn(n))) {
    test(`yields a token Mermaid records verbatim for ${JSON.stringify(name)}`, async () => {
      const token = mermaidReadableName(name);
      assert.equal(await recordedColumn(token), token);
    });
  }
});

describe('the stored fuzz verdicts match real Mermaid, and so do the predicates', () => {
  FUZZ.names.forEach((name, i) => {
    test(JSON.stringify(name), async () => {
      const column = (await recordedColumn(name)) === name;
      const tableVerbatim = (await recordedTable(name)) === name;
      assert.deepEqual([FUZZ.columns[i], FUZZ.tables[i]], [column, tableVerbatim]);
      assert.deepEqual(
        [isMermaidSafeColumn(name), isMermaidSafeTable(name)],
        [column, tableVerbatim && !STRICTER_TABLE.test(name)],
      );
    });
  });
});

describe('mermaidTableIds', () => {
  test('keeps a safe name as its own id', () => {
    const ids = mermaidTableIds(['users', 'città', '429']);
    assert.equal(ids.get('users'), 'users');
    assert.equal(ids.get('città'), 'città');
    assert.equal(ids.get('429'), '429');
  });

  test('gives a rejected name a t_ id', () => {
    const ids = mermaidTableIds(['429_logs', 'a b', 'style', 'one-x']);
    assert.equal(ids.get('429_logs'), 't_429_logs');
    assert.equal(ids.get('a b'), 't_a_b');
    assert.equal(ids.get('style'), 't_style');
    assert.equal(ids.get('one-x'), 't_one-x');
  });

  // Two tables sharing an id would merge into one entity, so later ones get a
  // numeric suffix in table order, and a safe name is never taken over.
  test('deduplicates colliding ids in table order, without taking a real name', () => {
    const ids = mermaidTableIds(['a$b', 't_a_b', 'a b', 'a~b']);
    assert.equal(ids.get('t_a_b'), 't_a_b');
    assert.equal(ids.get('a$b'), 't_a_b_2');
    assert.equal(ids.get('a b'), 't_a_b_3');
    assert.equal(ids.get('a~b'), 't_a_b_4');
  });
});

describe('generateErDiagram with names Mermaid rejects', () => {
  const awkward = [
    table('users', [col('id'), col('429_error_date', 'date'), col('pk'), col('full name')], {
      primary_key: ['id'],
    }),
    table('429_logs', [col('id'), col('user_id')], {
      foreign_keys: [{ name: 'fk "quoted"', columns: ['user_id'], references_table: 'users', references_columns: ['id'] }],
    }),
    table('a$b', [col('id'), col('a$b'), col('a_b')]),
    table('style', [col('id'), col('parent_id')], {
      foreign_keys: [
        { name: 'style_parent', columns: ['parent_id'], references_table: 'style', references_columns: ['id'] },
        { name: 'style_ab', columns: ['id'], references_table: 'a$b', references_columns: ['id'] },
      ],
    }),
    table('50% "off"', [col('id')]),
  ];

  test('produces a definition real Mermaid parses', async () => {
    assert.notEqual(await record(generateErDiagram(awkward)), null);
  });

  test('keeps every real table name as the label Mermaid renders', async () => {
    const entities = await record(generateErDiagram(awkward));
    const labels = entities.map((e) => e.alias || e.id).sort();
    assert.deepEqual(labels, ['429_logs', '50% "off"', 'a$b', 'style', 'users'].sort());
  });

  test('aliases a rejected table name and points its edges at the alias id', () => {
    const out = generateErDiagram(awkward);
    assert.ok(out.includes('  t_429_logs["429#95;logs"] {'));
    assert.ok(out.includes('  users ||--o{ t_429_logs : '));
    assert.ok(out.includes('  t_a_b ||--o{ t_style : "style_ab"'));
  });

  test('encodes characters a quoted label cannot hold', () => {
    const out = generateErDiagram(awkward);
    assert.ok(out.includes('t_50___off_["50#37; #34;off#34;"] {'));
    assert.ok(out.includes(': "fk #34;quoted#34;"'));
  });

  // The label goes through markdown too, and the dashboard finds a table by its
  // label text, so an alias carries no emphasis delimiters either.
  test('encodes markdown emphasis in a dashboard alias', () => {
    const out = generateErDiagram([table('_a b_', [col('id')]), table('*x y*', [col('id')])]);
    assert.ok(out.includes('t__a_b_["#95;a b#95;"] {'));
    assert.ok(out.includes('t_*x_y*["#42;x y#42;"] {'));
  });

  test('quotes rejected column names, so Mermaid keeps the real ones', async () => {
    const out = generateErDiagram(awkward);
    assert.match(out, /date `429_error_date`$/m);
    assert.match(out, /int `pk`$/m);
    assert.match(out, /int `full name`$/m);

    const entities = await record(out);
    const ab = entities.find((e) => e.alias === 'a$b');
    assert.deepEqual(
      ab.attributes.map((a) => a.name),
      ['id', 'a$b', 'a_b'],
    );
  });

  test('carries no real-name comment in the dashboard definition', () => {
    assert.ok(!generateErDiagram(awkward).includes('"429_error_date"'));
  });

  // `direction TB` anywhere on an INITIAL-state line is taken as the layout
  // directive and eats the line, so one letter of it is entity-coded.
  test('keeps a direction directive out of an alias and a relationship label', async () => {
    const out = generateErDiagram([
      table('users', [col('id')]),
      table('sort direction LR', [col('user_id')], {
        foreign_keys: [{ name: 'by direction tb', columns: ['user_id'], references_table: 'users', references_columns: ['id'] }],
      }),
    ]);
    const entities = await record(out);
    assert.deepEqual(
      entities.map((e) => e.alias || e.id),
      ['users', 'sort direction LR'],
    );
  });
});

// The Python generator (joist_export --format=mermaid, MCP get_schema) cannot be
// parsed by Mermaid in pytest, so pytest pins its output to these committed
// files and this suite parses the same files: Python output is checked against
// real Mermaid. The files are the reference's own fixtures, so the Python port
// also matches its PHP generator byte for byte.
describe('the Python generator fixture parses in real Mermaid', () => {
  test('is accepted', async () => {
    assert.notEqual(await record(readFixture('awkward-names.mmd')), null);
  });

  test('keeps every real name, as a label or a column comment', async () => {
    const entities = await record(readFixture('awkward-names.mmd'));
    const labels = entities.map((e) => e.alias || e.id).sort();
    assert.deepEqual(labels, ['429_logs', '50% "off"', 'a$b', 'style', 'users'].sort());

    const users = entities.find((e) => e.id === 'users');
    assert.deepEqual(
      users.attributes.find((a) => a.name === '_429_error_date'),
      { name: '_429_error_date', comment: '429_error_date' },
    );
    assert.deepEqual(users.attributes.find((a) => a.name === '_pk'), { name: '_pk', comment: 'pk' });
    assert.deepEqual(users.attributes.find((a) => a.name === 'a__b'), { name: 'a__b', comment: 'a ~b' });

    const style = entities.find((e) => e.alias === 'style');
    assert.deepEqual(style.attributes.find((a) => a.name === 'parent_id'), { name: 'parent_id', comment: 'self-ref' });
    assert.deepEqual(style.attributes.find((a) => a.name === '_fk'), { name: '_fk', comment: 'fk, self-ref' });
  });
});

// Every case through the Python generator: the rejected columns of one table,
// the accepted ones of another, and each table name as its own table with an edge.
describe('the Python generator renders every name case so real Mermaid keeps it', () => {
  const entities = () => record(readFixture('mermaid-name-cases.mmd'));

  test('is accepted', async () => {
    assert.notEqual(await entities(), null);
  });

  test('keeps a rejected column name in the comment of a token Mermaid accepts', async () => {
    const rejected = (await entities()).find((e) => e.id === 'columns_rejected');
    assert.deepEqual(
      rejected.attributes.map((a) => a.comment),
      CASES.columns.rejected.map(shown),
    );
    assert.deepEqual(
      rejected.attributes.map((a) => a.name),
      CASES.columns.rejected.map(mermaidReadableName),
    );
  });

  test('passes an accepted column name through, with no comment', async () => {
    const accepted = (await entities()).find((e) => e.id === 'columns_accepted');
    assert.deepEqual(
      accepted.attributes,
      CASES.columns.accepted.map((name) => ({ name, comment: '' })),
    );
  });

  test('shows every table under its real name', async () => {
    const labels = (await entities()).map((e) => e.alias || e.id);
    assert.deepEqual(labels, ['users', 'columns_rejected', 'columns_accepted', ...TABLE_CASES.map(shown)]);
  });
});

// The fuzz names through the Python generator: pytest pins its output to this file.
describe('the Python generator renders every fuzz name so real Mermaid keeps it', () => {
  const entities = () => record(readFixture('mermaid-name-fuzz.mmd'));

  test('is accepted', async () => {
    assert.notEqual(await entities(), null);
  });

  test('keeps every column, verbatim or as a readable token with the real name in its comment', async () => {
    const columns = (await entities()).find((e) => e.id === 'columns');
    assert.deepEqual(
      columns.attributes,
      FUZZ.names.map((name, i) =>
        FUZZ.columns[i] ? { name, comment: '' } : { name: mermaidReadableName(name), comment: shown(name) },
      ),
    );
  });

  test('shows every table under its real name', async () => {
    const labels = (await entities())
      .filter((e) => e.id !== 'columns' && e.id !== 'users')
      .map((e) => e.alias || e.id);
    assert.deepEqual(labels, FUZZ.names.map(shown));
  });
});
