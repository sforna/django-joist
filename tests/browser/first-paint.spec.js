import { expect, test } from '@playwright/test';

// Mermaid is about 1 MB. Loaded with a blocking <script> in <head>, the page
// stayed blank until it had downloaded and run; deferred, the toolbar shows at
// once and the diagram follows. The response is held here to stand in for a
// slow connection: the toolbar must be on screen while Mermaid is still in
// flight, and the diagram must still draw once it arrives.
test('the toolbar paints while Mermaid is still loading, and the diagram follows', async ({ page }) => {
  let release;
  const held = new Promise((resolve) => { release = resolve; });
  let requested;
  const mermaidRequested = new Promise((resolve) => { requested = resolve; });
  await page.route('**/mermaid.min.js', async (route) => {
    requested();
    await held;
    await route.continue();
  });

  // 'commit', not the default 'load': load waits for every script, Mermaid
  // included, which is exactly what is being held back.
  await page.goto('/joist/', { waitUntil: 'commit' });
  await mermaidRequested;

  await expect(page.locator('.joist-toolbar')).toBeVisible();
  await expect(page.locator('#joist-search')).toBeVisible();
  await expect(page.locator('#joist-canvas svg')).toHaveCount(0);

  release();
  await expect(page.locator('#joist-canvas svg')).toBeVisible();
  await expect(page.locator('#joist-canvas svg g.node').first()).toBeVisible();
});
