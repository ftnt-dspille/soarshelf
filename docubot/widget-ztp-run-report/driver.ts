// Widget-specific UI for the ZTP Run Report (ztpRunReport) pictures: the widget's own control ids (data-testid) and
// the arrival proofs each picture waits on. Generic dashboard moves (select a dashboard, edit mode, the tile's
// settings dialog) live in the kit's fsr-ui library; this file is the one place the widget's markup is named.
//
// Template for a new widget: copy this folder, rename the constants, and map each picture's controls here with
// `make explore` before the spec uses them (docubot/docs/building-a-driver.md).
import type { Locator, Page } from '@playwright/test';

/** The tile's root: every picture of the widget is taken of this element. */
export const ROOT = '[data-testid="ztp-run-report-root"]';

/** The widget inside the dashboard tile whose title is `title`. */
export function widget(page: Page, title: string): Locator {
  return page.locator('.widget-placement').filter({ hasText: title }).first().locator(ROOT).first();
}

/** Wait until the run list has rendered its rows (the arrival proof for every picture). */
export async function waitForRuns(page: Page, title: string): Promise<void> {
  await widget(page, title).locator('[data-testid="rr-run-head"]').first().waitFor({ state: 'visible', timeout: 90_000 });
}

/** Give the page enough height to draw `h` px of the widget: the viewport is only as tall as the browser window, so a
 *  taller list is cut at its bottom edge (the white band). Brings the widget's top into view and lets layout settle. */
export async function frame(page: Page, title: string, h = 1400): Promise<void> {
  const vp = page.viewportSize() ?? { width: 1600, height: 900 };
  if (vp.height < h) await page.setViewportSize({ width: vp.width, height: h });
  await widget(page, title).evaluate((el) => el.scrollIntoView({ block: 'start' }));
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}

/** The crop for a shot of the widget: its title bar (the first child of the root) down to `bottom`, which bounds the
 *  height (a row, a chart or the popup), so nothing below the content is drawn. */
export function band(page: Page, title: string, ...bottom: Locator[]): Locator[] {
  return [widget(page, title).locator('xpath=./*').first(), ...bottom];
}

/** Choose "All time" in the time scale (the default 7 days holds no runs on the reference box). */
export async function chooseAllTime(page: Page, title: string): Promise<void> {
  await widget(page, title).locator('[data-testid="rr-range-all"]').click();
  await waitForRuns(page, title);
}

/** Every run group row the list draws (the list is capped by the caller, not by the widget). */
export function runRows(page: Page, title: string): Locator {
  return widget(page, title).locator('[data-testid="rr-run"]');
}

/** The Charts layout's body: every chart it draws, together. */
export function chartsBody(page: Page, title: string): Locator {
  return widget(page, title).locator('[data-testid="rr-layout-body-charts"]').first();
}

/** Every device row of the Devices layout. */
export function deviceRows(page: Page, title: string): Locator {
  return widget(page, title).locator('[data-testid="rr-device"]');
}

/** The run group row for `runName` (its head row shows the name). */
export function runRow(page: Page, title: string, runName: string): Locator {
  return widget(page, title).locator('[data-testid="rr-run"]').filter({ hasText: runName }).first();
}

/** Expand one run group and wait for its step table. The list shows the newest 25 run groups; an older one is reached
 *  with the widget's own "Show more" control, one page at a time, until its row is drawn. */
export async function expandRun(page: Page, title: string, runName: string): Promise<void> {
  const row = runRow(page, title, runName);
  const more = widget(page, title).locator('[data-testid="rr-runs-show-more"]').first();
  for (let pages = 0; pages < 40 && !(await row.isVisible().catch(() => false)); pages++) {
    await more.waitFor({ state: 'visible', timeout: 30_000 });
    const before = await widget(page, title).locator('[data-testid="rr-run"]').count();
    await more.click();
    await widget(page, title).locator('[data-testid="rr-run"]').nth(before).waitFor({ state: 'visible', timeout: 30_000 }).catch(() => undefined);
  }
  await row.waitFor({ state: 'visible', timeout: 10_000 });
  await row.scrollIntoViewIfNeeded();
  await row.locator('[data-testid="rr-run-head"]').first().click();
  await row.locator('[data-testid="rr-steps"]').first().waitFor({ state: 'visible', timeout: 90_000 });
}

/** Open the rendered report of the first finished step (status Complete or Fail) of an expanded run. */
export async function openStepReport(page: Page, title: string, runName: string): Promise<void> {
  const steps = runRow(page, title, runName).locator('[data-testid="rr-step"]');
  const finished = steps.filter({ hasText: /\bComplete\b|\bFail\b/ }).first();
  await finished.waitFor({ state: 'visible', timeout: 30_000 });
  await finished.locator('[data-testid="rr-step-toggle"]').click();
  await runRow(page, title, runName).locator('[data-testid="rr-step-doc-row"]').first().waitFor({ state: 'visible', timeout: 60_000 });
}

/** Switch the layout (Run Groups, Devices, Charts) and wait for its body to render. */
export async function chooseLayout(page: Page, title: string, layout: 'groups' | 'grid' | 'charts'): Promise<void> {
  await widget(page, title).locator(`[data-testid="rr-layout-${layout}"]`).click();
  const body = { groups: 'rr-layout-body-groups', grid: 'rr-layout-body-grid', charts: 'rr-layout-body-charts' }[layout];
  await widget(page, title).locator(`[data-testid="${body}"]`).first().waitFor({ state: 'visible', timeout: 60_000 });
}

/** The steps-over-time line chart is drawn (its mount holds the rendered svg). */
export async function waitForLineChart(page: Page, title: string): Promise<void> {
  await widget(page, title).locator('[data-testid="rr-chart-line-mount"] svg').first().waitFor({ state: 'visible', timeout: 60_000 });
}

/** Open the Filters panel (the toggle carries the active-filter count). */
export async function openFilters(page: Page, title: string): Promise<void> {
  await widget(page, title).locator('[data-testid="rr-filter-toggle"]').click();
  await widget(page, title).locator('[data-testid="rr-facets"]').first().waitFor({ state: 'visible', timeout: 15_000 });
}

/** Open the Export menu. */
export async function openExportMenu(page: Page, title: string): Promise<void> {
  await widget(page, title).locator('[data-testid="rr-export"]').click();
  await widget(page, title).locator('[data-testid="rr-export-menu"]').first().waitFor({ state: 'visible', timeout: 15_000 });
}

/** Close the Export menu without choosing (Escape; the menu is a veil over the widget). */
export async function closeExportMenu(page: Page): Promise<void> {
  await page.keyboard.press('Escape');
}

/** The custom date range popup: open it, set the From and To date and time, and say whether Apply was pressed. */
export async function setCustomRange(
  page: Page, title: string, range: { from: { date: string; time: string }; to: { date: string; time: string } }, apply: boolean,
): Promise<void> {
  const w = widget(page, title);
  await w.locator('[data-testid="rr-range-custom"]').click();
  const pop = w.locator('[data-testid="rr-customrange-pop"]').first();
  await pop.waitFor({ state: 'visible', timeout: 15_000 });
  await pop.locator('[data-testid="rr-customrange-from-date"]').fill(range.from.date);
  await pop.locator('[data-testid="rr-customrange-from-time"]').fill(range.from.time);
  await pop.locator('[data-testid="rr-customrange-to-date"]').fill(range.to.date);
  await pop.locator('[data-testid="rr-customrange-to-time"]').fill(range.to.time);
  if (apply) {
    await pop.locator('[data-testid="rr-customrange-apply"]').click();
    await pop.waitFor({ state: 'hidden', timeout: 30_000 }).catch(() => undefined);
    await waitForRuns(page, title);
  }
}

/** Reopen the custom popup after it was applied, so the picture shows the values in force. */
export async function reopenCustomRange(page: Page, title: string): Promise<void> {
  await widget(page, title).locator('[data-testid="rr-range-custom"]').click();
  await widget(page, title).locator('[data-testid="rr-customrange-pop"]').first().waitFor({ state: 'visible', timeout: 15_000 });
}

/** The custom popup element (for a shot that shows it open). */
export function customRangePopup(page: Page, title: string): Locator {
  return widget(page, title).locator('[data-testid="rr-customrange-pop"]').first();
}

