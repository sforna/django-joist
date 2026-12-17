// Best-effort native-type -> Django-flavoured short label. This is a
// presentation convenience only: it is lossy and never written back into the
// schema. The native full type remains the source of truth (see the reference
// implementation's docs/DESIGN.md). The UI toggles between the two; this
// computes the "django" side, naming the closest Django model field family.

const BASE = (type) => String(type).trim().toLowerCase().match(/^[a-z0-9_]+/)?.[0] ?? '';

// Native base type -> Django field family. Anything not listed (enum and set
// included: their value list is shown in its own popover) keeps its keyword.
const FAMILIES = new Map(
  Object.entries({
    'big integer field': ['bigint', 'int8'],
    'small integer field': ['smallint', 'int2'],
    'integer field': ['mediumint', 'int', 'integer', 'int4'],
    'char field': ['char', 'varchar', 'nvarchar', 'character', 'string'],
    'text field': ['text', 'tinytext', 'mediumtext', 'longtext'],
    'decimal field': ['decimal', 'numeric'],
    // "double precision" reaches here as "double": BASE stops at the space.
    'float field': ['float', 'float4', 'double', 'real', 'float8'],
    'datetime field': ['timestamp', 'timestamptz', 'datetime'],
    'date field': ['date'],
    'time field': ['time'],
    'boolean field': ['bool', 'boolean'],
    'json field': ['json', 'jsonb'],
    'uuid field': ['uuid'],
    'binary field': ['binary', 'varbinary', 'blob', 'tinyblob', 'mediumblob', 'longblob', 'bytea'],
  }).flatMap(([label, bases]) => bases.map((base) => [base, label])),
);

/**
 * @param {string} nativeType e.g. "bigint unsigned", "varchar(255)", "tinyint(1)"
 * @returns {string} e.g. "big integer field", "char field", "boolean field"
 */
export function toShortLabel(nativeType) {
  const raw = String(nativeType).trim().toLowerCase();
  const base = BASE(raw);

  // tinyint(1) is the classic boolean storage; wider tinyint is a plain int.
  if (base === 'tinyint') {
    return /\(\s*1\s*\)/.test(raw) ? 'boolean field' : 'small integer field';
  }

  return FAMILIES.get(base) ?? base;
}
