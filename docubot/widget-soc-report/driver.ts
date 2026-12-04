// Widget-specific UI for the SOC Report (socreport) pictures: the widget's own markup (classes from view.html) and the
// arrival proofs each picture waits on. Generic dashboard moves live in the kit's fsr-ui library; this file names the
// widget's markup only.
import type { Locator, Page } from '@playwright/test';

/** The tile that carries the widget (found by its content: its header carries the report's query badge). */
export const TILE = '.widget-placement:has(.chg-widget-header)';

export function widget(page: Page): Locator {
  return page.locator(TILE).first();
}

/** Give the page enough height to draw the whole report (the matching revisions run long). */
export async function frame(page: Page, h = 2000): Promise<void> {
  const vp = page.viewportSize() ?? { width: 1500, height: 900 };
  if (vp.height < h) await page.setViewportSize({ width: vp.width, height: h });
  await widget(page).evaluate((el) => el.scrollIntoView({ block: 'start' }));
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}

/** The stats, the device summary and the revision cards are drawn: the arrival proof for every picture. */
export async function waitForReport(page: Page): Promise<void> {
  await widget(page).locator('.stats-row .stat-number').first().waitFor({ state: 'visible', timeout: 90_000 });
  await widget(page).locator('.summary-table tbody tr').first().waitFor({ state: 'visible', timeout: 90_000 });
  await widget(page).locator('.revision-card').first().waitFor({ state: 'visible', timeout: 90_000 });
}

/** The header bar (title, query badge, source line) down to the stats row: a band of the report's top. */
export function topBand(page: Page): Locator[] {
  return [widget(page).locator('.chg-widget-header').first(), widget(page).locator('.stats-row').first()];
}

/** The device summary table: device, total revisions, change matches and the match rate bar. */
export function summary(page: Page): Locator {
  return widget(page).locator('.summary-table').first();
}

/** The first two matching revision cards (a bounded band of the list). */
export function firstRevisions(page: Page): Locator[] {
  return [widget(page).locator('.revision-card').nth(0), widget(page).locator('.revision-card').nth(1)];
}

/** The settings dialog's header text (the view's title for it, as the edit dialog shows it). */
export const SETTINGS_HEADER = 'Edit SOC Report Widget';

/** Open the widget's own settings dialog from edit mode: the tile's pencil ("Edit Widget"), then the dialog. */
export async function openSettingsDialog(page: Page, header: string): Promise<Locator> {
  const pencil = page.locator('button[id^="edit-widget-"][title="Edit Widget"]').first();   // one widget per scratch dashboard
  await pencil.waitFor({ state: 'attached', timeout: 30_000 });
  await pencil.evaluate((el: HTMLElement) => el.click());
  const dialog = page.locator('.modal-content').filter({ hasText: header }).last();
  await dialog.waitFor({ state: 'visible', timeout: 30_000 });
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
  return dialog;
}

/** Close the settings dialog without saving. */
export async function closeSettingsDialog(page: Page, header: string): Promise<void> {
  await page.keyboard.press('Escape');
  const dialog = page.locator('.modal-content').filter({ hasText: header }).last();
  const hidden = await dialog.waitFor({ state: 'hidden', timeout: 5_000 }).then(() => true).catch(() => false);
  if (!hidden) {
    await dialog.locator('button', { hasText: /^Cancel$/ }).first().click();
    await dialog.waitFor({ state: 'hidden', timeout: 15_000 }).catch(() => undefined);
  }
}
