import { expect, test } from '@playwright/test';

// Native controls follow the chosen theme, not the operating system.
//
// `color-scheme` is what tells the browser how to paint the parts of a
// checkbox, a select or a scrollbar it draws itself. Declared once as
// `light dark`, it means "use the OS preference", which is right only while
// the dashboard is on auto. Forced to light on a machine set to dark, the page
// turned light while its checkboxes and selects stayed dark.
//
// The theme is chosen the way a person chooses it, with the toolbar button
// (auto -> light -> dark -> auto), and read off a real control.

const scheme = (page, selector) =>
  page.locator(selector).evaluate((node) => getComputedStyle(node).colorScheme);

async function open(page, os, clicks) {
  await page.emulateMedia({ colorScheme: os });
  await page.goto('/joist/');
  await page.evaluate(() => localStorage.removeItem('joist-theme'));
  await page.reload();
  await expect(page.locator('#joist-canvas svg')).toBeVisible();
  for (let i = 0; i < clicks; i += 1) await page.locator('#joist-theme-btn').click();
}

const CONTROLS = ['html', '#joist-labels', '#joist-connection', '#joist-depth'];

test('controls are light when the theme is light on a dark machine', async ({ page }) => {
  await open(page, 'dark', 1);
  await expect(page.locator('#joist-theme-btn')).toHaveAttribute('title', 'Theme: light');
  for (const selector of CONTROLS) expect(await scheme(page, selector), selector).toBe('light');
});

test('controls are dark when the theme is dark on a light machine', async ({ page }) => {
  await open(page, 'light', 2);
  await expect(page.locator('#joist-theme-btn')).toHaveAttribute('title', 'Theme: dark');
  for (const selector of CONTROLS) expect(await scheme(page, selector), selector).toBe('dark');
});

test('on auto both stay open, so the OS decides', async ({ page }) => {
  await open(page, 'dark', 3);
  await expect(page.locator('#joist-theme-btn')).toHaveAttribute('title', 'Theme: auto');
  for (const selector of CONTROLS) expect(await scheme(page, selector), selector).toBe('light dark');
});
