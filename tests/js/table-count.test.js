import test from 'node:test';
import assert from 'node:assert/strict';

import { tableCountLabel } from '../../src/django_joist/static/joist/js/table-count.js';

// What the footer says about scope. joist.js decides the two numbers (what is
// drawn, and what could be); tests/browser/table-count.spec.js drives that.

test('states a plain count when the diagram draws everything it knows about', () => {
  assert.equal(tableCountLabel(32, 32), '32 tables');
});

test('keeps the singular for one table', () => {
  assert.equal(tableCountLabel(1, 1), '1 table');
});

test('reads as scope when part of the schema is not drawn', () => {
  // "32 of 40" says Joist saw 40 and is drawing 32, the question the reader has.
  // "32 tables, 8 hidden" answers one nobody asked and reads as withholding.
  assert.equal(tableCountLabel(32, 40), '32 of 40 tables');
});

test('pluralises on the total, so a single known table still reads correctly', () => {
  assert.equal(tableCountLabel(0, 1), '0 of 1 table');
});

test('never claims a total smaller than what is drawn', () => {
  assert.equal(tableCountLabel(5, 3), '5 tables');
});

test('falls back to the plain count when there is no usable total', () => {
  assert.equal(tableCountLabel(7), '7 tables');
  assert.equal(tableCountLabel(7, null), '7 tables');
  assert.equal(tableCountLabel(7, Number.NaN), '7 tables');
});
