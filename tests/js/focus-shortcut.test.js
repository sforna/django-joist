import test from 'node:test';
import assert from 'node:assert/strict';

import { isFocusShortcut } from '../../src/django_joist/static/joist/js/focus-combobox.js';

// Cmd-K (macOS) or Ctrl-K (everywhere else) jumps to the Focus picker. The
// predicate is kept DOM-free so the key matrix is tested here; joist.js wires
// it to a document keydown listener, which tests/browser/toolbar.spec.js drives.

const key = (overrides) => ({
  key: 'k', metaKey: false, ctrlKey: false, altKey: false, shiftKey: false,
  isComposing: false, defaultPrevented: false, ...overrides,
});

test('accepts Cmd-K and Ctrl-K', () => {
  assert.equal(isFocusShortcut(key({ metaKey: true })), true);
  assert.equal(isFocusShortcut(key({ ctrlKey: true })), true);
});

test('accepts an upper-case K, as caps lock sends it', () => {
  assert.equal(isFocusShortcut(key({ key: 'K', ctrlKey: true })), true);
});

test('ignores a bare K, so typing a table name is never hijacked', () => {
  assert.equal(isFocusShortcut(key()), false);
});

test('ignores Shift and Alt variants, which belong to the browser or the OS', () => {
  assert.equal(isFocusShortcut(key({ metaKey: true, shiftKey: true })), false);
  assert.equal(isFocusShortcut(key({ ctrlKey: true, altKey: true })), false);
});

test('ignores other keys with the modifier', () => {
  assert.equal(isFocusShortcut(key({ key: 'j', metaKey: true })), false);
});

test('ignores a key pressed during IME composition', () => {
  assert.equal(isFocusShortcut(key({ metaKey: true, isComposing: true })), false);
});

test('leaves a key the page has already handled to it', () => {
  // A host page embedding the dashboard may bind Ctrl-K itself.
  assert.equal(isFocusShortcut(key({ ctrlKey: true, defaultPrevented: true })), false);
});

test('ignores a keydown with no key, as some autofill events send', () => {
  assert.equal(isFocusShortcut(key({ key: undefined, ctrlKey: true })), false);
});
