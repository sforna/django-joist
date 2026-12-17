import { expect, test } from '@playwright/test';

// The footer's table count explains the visible scope: what the diagram draws
// against what it could draw. The wording is unit-tested in
// tests/js/table-count.test.js; this drives the numbers on the real page.
//
// The served database excludes Django's own tables by default, so the payload
// reports an excluded count and the unfiltered footer reads "N of M tables".

const footer = (page) => page.locator('#joist-stat-tables');
const nodes = (page) => page.locator('#joist-canvas svg g.node');

async function served(page) {
  const payload = await (await page.request.get('/joist/api/schema')).json();
  return { shown: payload.tables.length, excluded: payload.excluded.count };
}

test.beforeEach(async ({ page }) => {
  await page.goto('/joist/');
  await expect(page.locator('#joist-canvas svg')).toBeVisible();
});

test('the unfiltered footer counts the excluded tables in the total', async ({ page }) => {
  const { shown, excluded } = await served(page);
  expect(excluded).toBeGreaterThan(0);
  await expect(footer(page)).toHaveText(`${shown} of ${shown + excluded} tables`);
  await expect(nodes(page)).toHaveCount(shown);
});

test('a filter narrows the drawn count, against the tables the diagram knows', async ({ page }) => {
  const { shown } = await served(page);
  // `testapp_book` is a substring of `testapp_booktag`, so two tables match.
  await page.fill('#joist-search', 'testapp_book');
  await expect(nodes(page)).toHaveCount(2);
  // Two numbers, never three: the excluded tables do not widen a filtered total.
  await expect(footer(page)).toHaveText(`2 of ${shown} tables`);

  await page.fill('#joist-search', 'no_such_table_anywhere');
  await expect(footer(page)).toHaveText(`0 of ${shown} tables`);

  await page.fill('#joist-search', '');
  const { excluded } = await served(page);
  await expect(footer(page)).toHaveText(`${shown} of ${shown + excluded} tables`);
});

test('a focus narrows the drawn count to the neighbourhood', async ({ page }) => {
  const { shown } = await served(page);
  await page.fill('#joist-focus', 'testapp_book');
  await expect(page.locator('#joist-focus-list')).toContainText('testapp_book');
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('Enter');
  await expect(page.locator('#joist-focus')).toHaveValue('testapp_book');

  // Wait for the re-render before reading the count it drew.
  await expect(nodes(page)).not.toHaveCount(shown);
  const drawn = await nodes(page).count();
  expect(drawn).toBeGreaterThan(0);
  await expect(footer(page)).toHaveText(`${drawn} of ${shown} tables`);
});
