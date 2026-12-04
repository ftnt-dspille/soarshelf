// Widget-specific UI for the ZTPF Template Map (ztpTemplateMap) pictures: the board, its columns and cards, and the
// arrival proof each picture waits on. data-testid values come from the widget's view.html. Generic dashboard moves
// (select a dashboard, edit mode, a tile's settings dialog) live in the kit's fsr-ui library.
import type { Locator, Page } from '@playwright/test';

export const SETTINGS_HEADER = 'Edit ZTPF Template Map';
export const KINDS = ['profile', 'action', 'template', 'source'] as const;

export function root(page: Page): Locator {
  return page.locator('[data-testid="tpm-root"]').first();
}
export function board(page: Page): Locator {
  return root(page).locator('[data-testid="tpm-board"]').first();
}
export function column(page: Page, kind: string): Locator {
  return root(page).locator(`[data-testid="tpm-col-${kind}"]`).first();
}
export function header(page: Page, kind: string): Locator {
  return root(page).locator(`[data-testid="tpm-colhead-${kind}"]`).first();
}
/** The first card of a column. */
export function firstCard(page: Page, kind: string): Locator {
  return column(page, kind).locator('[data-testid="tpm-node"]').first();
}

/** The first card of a column that has been used (it shows a run or device-step count): a chain worth showing. */
export function usedCard(page: Page, kind: string): Locator {
  return column(page, kind).locator('[data-testid="tpm-node"]').filter({ has: page.locator('.tpm-bignum b') }).first();
}

/** Every column has cards and the link lines are drawn: the arrival proof for every picture. */
export async function waitForBoard(page: Page): Promise<void> {
  await root(page).waitFor({ state: 'visible', timeout: 90_000 });
  for (const k of KINDS) await firstCard(page, k).waitFor({ state: 'visible', timeout: 90_000 });
  await page.locator('[data-testid="tpm-loading"]').waitFor({ state: 'hidden', timeout: 90_000 }).catch(() => undefined);
  await root(page).locator('[data-testid="tpm-links"] path').first().waitFor({ state: 'attached', timeout: 30_000 });
  await settle(page);
}

/** Two animation frames: the links are redrawn after layout. */
export async function settle(page: Page): Promise<void> {
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}

/** A wide viewport with the widget brought to the top. */
export async function frame(page: Page, width = 1600, height = 1150): Promise<void> {
  await page.setViewportSize({ width, height });
  await root(page).evaluate((el) => el.scrollIntoView({ block: 'start' }));
  await settle(page);
}

/** The kinds in the order the board shows them, left to right. */
export async function columnOrder(page: Page): Promise<string[]> {
  return root(page).locator('[data-testid^="tpm-colhead-"]')
    .evaluateAll((els) => els.map((e) => (e.getAttribute('data-testid') || '').replace('tpm-colhead-', '')));
}

/** Move a column one place with its header arrow, and wait until the board shows the new order. */
export async function moveColumn(page: Page, kind: string, dir: 'left' | 'right'): Promise<void> {
  const before = await columnOrder(page);
  await header(page, kind).hover();
  await root(page).locator(`[data-testid="tpm-col-${dir}-${kind}"]`).click();
  await page.waitForFunction(([b]) => {
    const now = Array.from(document.querySelectorAll('[data-testid^="tpm-colhead-"]')).map((e) => e.getAttribute('data-testid'));
    return now.join() !== b;
  }, [before.map((k) => `tpm-colhead-${k}`).join()], { timeout: 10_000 });
  await settle(page);
}

/** The widget's per-browser preferences (column order, card layout, where details open). */
const PREF_KEYS = ["ztpTemplateMap.columns", "ztpTemplateMap.layout", "ztpTemplateMap.placement"];

/** Put the per-browser preferences back to their defaults: every picture starts from the board a new user sees. */
export async function resetColumns(page: Page): Promise<void> {
  await page.evaluate((keys) => keys.forEach((k) => window.localStorage.removeItem(k)), PREF_KEYS);
}

/** Click a card: the board narrows to that record's chain (the focus bar names it). */
export async function focusCard(page: Page, card: Locator): Promise<void> {
  const name = (await card.locator('.tpm-nm').first().innerText()).trim();
  await card.click({ position: { x: 20, y: 40 } });
  await root(page).locator('[data-testid="tpm-focus-name"]', { hasText: name }).waitFor({ timeout: 15_000 });
  await settle(page);
}

/** Open a card's details with its Details button, and wait for the fields to load. */
export async function openDetails(page: Page, card: Locator): Promise<Locator> {
  await card.hover();
  await card.locator('[data-testid="tpm-details-btn"]').click();
  const panel = root(page).locator('[data-testid="tpm-detail"]').first();
  await panel.waitFor({ state: 'visible', timeout: 15_000 });
  await panel.locator('[data-testid="tpm-detail-loading"]').waitFor({ state: 'hidden', timeout: 30_000 }).catch(() => undefined);
  await settle(page);
  return panel;
}

export function dialog(page: Page): Locator {
  return page.locator('.modal-content').filter({ hasText: SETTINGS_HEADER }).last();
}
