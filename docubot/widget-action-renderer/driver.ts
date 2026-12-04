// Widget-specific UI for the Action Renderer (actionRendererWidget) pictures: the widget's own selectors and the arrival
// proofs each picture waits on. Generic dashboard moves (select a dashboard, edit mode) live in the kit's fsr-ui library;
// this file is the one place the widget's markup is named (its classes, found with `make explore`: the view and the
// wizard carry no data-testid).
import type { Locator, Page } from '@playwright/test';

/** Tile titles of the scratch dashboard (the widget's own config.title; the view header shows it). */
export const TILE_TABLE = 'Playbooks table';
export const TILE_CARDS = 'Playbooks as cards';
export const TILE_COMPACT = 'Playbooks compact';
export const TILE_RAW = 'CIDR check, raw JSON';
export const TILE_JINJA = 'Playbook summary, Jinja';

/** The widget's header (its title bar, the first child of the root) down to `bottom`: a picture is cropped to its
 *  content, never to the tile's empty space below it. */
export function band(page: Page, title: string, ...bottom: Locator[]): Locator[] {
  return [widget(page, title).locator('xpath=./*').first(), ...bottom];
}

/** The tile on the dashboard whose title is `title`. */
export function tile(page: Page, title: string): Locator {
  // The innermost placement: a row's placement wraps the other tiles of the dashboard, so `.widget-placement` alone
  // matches a container that holds every tile.
  return page.locator('.widget-placement:not(:has(.widget-placement))').filter({ hasText: title }).first();
}
/** The widget root inside its tile: every view picture is taken of it (or of a part of it). */
export function widget(page: Page, title: string): Locator {
  return tile(page, title).locator('.action-renderer-widget').first();
}

/** Wait until the view has drawn a result (the arrival proof for every view picture): a table, a raw block or the
 *  Jinja preview. The Run button's spinner is gone by then. */
export async function waitForResult(page: Page, title: string): Promise<void> {
  const w = widget(page, title);
  await w.locator('.action-renderer-table, .action-renderer-result-raw, .action-renderer-jinja-rendered').first()
    .waitFor({ state: 'visible', timeout: 120_000 });
  await w.locator('.fa-spinner').first().waitFor({ state: 'detached', timeout: 60_000 }).catch(() => undefined);
}

/** Bring the tile to the top of a wide viewport and let the layout settle (the viewport is only as tall as the window:
 *  a tall tile is cut at its bottom edge without it). */
export async function frame(page: Page, title: string, h = 1100): Promise<void> {
  const vp = page.viewportSize() ?? { width: 1500, height: 900 };
  if (vp.height < h) await page.setViewportSize({ width: vp.width, height: h });
  await tile(page, title).evaluate((el) => el.scrollIntoView({ block: 'start' }));
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}

/** The wizard's settings dialog (the widget's own edit form, opened by the tile's pencil in dashboard edit mode). */
export function wizard(page: Page): Locator {
  return page.locator('.modal-content').filter({ hasText: '1. Source' }).last();
}

/** Open the tile's wizard: the pencil is clicked raw (the tile's toolbar sits under the dashboard chrome). */
export async function openWizard(page: Page, title: string): Promise<Locator> {
  const pencil = tile(page, title).locator('button[id^="edit-widget-"][title="Edit Widget"]').first();
  await pencil.waitFor({ state: 'attached', timeout: 30_000 });
  await pencil.evaluate((el: HTMLElement) => el.click());
  const dlg = wizard(page);
  await dlg.waitFor({ state: 'visible', timeout: 30_000 });
  await page.waitForFunction(() => !document.querySelector('.action-renderer-body .fa-spinner.fa-spin'), undefined, { timeout: 30_000 }).catch(() => undefined);
  return dlg;
}

/** Close the wizard without saving (Escape). */
export async function closeWizard(page: Page): Promise<void> {
  await page.keyboard.press('Escape');
  await wizard(page).waitFor({ state: 'hidden', timeout: 8_000 }).catch(() => undefined);
}

/** Go to a wizard step by its stepper label ("1. Source" .. "4. Output") and wait until its heading is the active one. */
export async function gotoStep(page: Page, n: 1 | 2 | 3 | 4): Promise<void> {
  const dlg = wizard(page);
  await dlg.locator('.action-renderer-stepper span').nth(n - 1).click();
  await dlg.locator('.action-renderer-stepper span.active').filter({ hasText: String(n) }).first().waitFor({ state: 'visible', timeout: 10_000 });
}

/** The ui-select of a labelled form group (Connector, Operation, Action playbook). */
function selectOf(page: Page, label: string): Locator {
  const dlg = wizard(page);
  return dlg.locator('.form-group').filter({ has: page.locator('label', { hasText: label }) }).first();
}

/** Open a ui-select's list and type a search; the list of matching choices is the popup the picture shows. */
export async function openPicker(page: Page, label: string, search: string): Promise<Locator> {
  await selectOf(page, label).locator('.ui-select-toggle').first().click();
  const input = page.locator('input.ui-select-search:visible').first();
  await input.waitFor({ state: 'visible', timeout: 15_000 });
  await input.fill(search);
  // The popup of this form group (ui-select renders its choices inside the group). The list narrows as the search
  // settles: wait for a row that carries the search text.
  const list = selectOf(page, label).locator('.ui-select-choices').filter({ has: page.locator('.ui-select-choices-row') }).first();
  await list.locator('.ui-select-choices-row').filter({ hasText: search }).first().waitFor({ state: 'visible', timeout: 20_000 });
  return list;
}

/** Choose the first matching row of an open picker, and wait until the form group shows that choice. */
export async function pickFirst(page: Page, label: string, search: string): Promise<void> {
  const list = await openPicker(page, label, search);
  await list.locator('.ui-select-choices-row').first().click();
  await page.waitForTimeout(400);
}

/** Press "Resolve preview against current record" and wait for the preview block. */
export async function resolvePreview(page: Page): Promise<Locator> {
  const dlg = wizard(page);
  await dlg.locator('button', { hasText: 'Resolve preview' }).first().click();
  const pre = dlg.locator('pre.action-renderer-preview').first();
  await pre.waitFor({ state: 'visible', timeout: 60_000 });
  return pre;
}

/** Run the sample with the current record and wait for its output. */
export async function runSample(page: Page): Promise<Locator> {
  const dlg = wizard(page);
  await dlg.locator('button', { hasText: 'Run with current record' }).first().click();
  const pre = dlg.locator('pre.action-renderer-sample').first();
  await pre.waitFor({ state: 'visible', timeout: 120_000 });
  await dlg.locator('.fa-spinner').first().waitFor({ state: 'detached', timeout: 60_000 }).catch(() => undefined);
  // The sample is drawn by a JSON filter over the whole result (tens of thousands of characters): wait for its text.
  await pre.evaluate((el: HTMLElement) => new Promise<void>((resolve, reject) => {
    const t0 = Date.now();
    const tick = () => (el.textContent ?? '').trim().length > 0 ? resolve() : Date.now() - t0 > 60_000 ? reject(new Error('sample text never drawn')) : setTimeout(tick, 100);
    tick();
  }));
  await paintSettled(page);
  return pre;
}

/** Let the browser paint what the last action drew (two animation frames after the DOM changed): a large block of text
 *  is laid out after its text node is set, and a shot taken in between shows an empty box. */
export function paintSettled(page: Page): Promise<void> {
  return page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}

/** Output step: choose an output mode by its pill label ("Raw JSON", "Table", "Jinja template"). */
export async function outputTab(page: Page, label: 'Raw JSON' | 'Table' | 'Jinja template'): Promise<void> {
  await wizard(page).locator('ul.nav-pills a', { hasText: label }).first().click();
  await paintSettled(page);
}

/** The table step's path status line and sample (the picture of "pick the rows with a path"). */
export function pathStatus(page: Page): Locator {
  return wizard(page).locator('.action-renderer-tree-wrap').first();
}

/** The explicit-columns editor (Columns table with its Auto-fill and Add column buttons). */
export function columnsEditor(page: Page): Locator {
  return wizard(page).locator('table.action-renderer-cols').first();
}

/** The output step's inline Jinja editor pane. */
export function jinjaPane(page: Page): Locator {
  return wizard(page).locator('.action-renderer-jinja-pane').first();
}

/** The output step's path status line only (the "Status: array of N item(s)" line above the sample). */
export function pathStatusLine(page: Page): Locator {
  return wizard(page).locator('.action-renderer-tree-wrap > div.font-size-12').first();
}

/** The table-mode select of the output step (Auto / Explicit columns) and its label block. */
export function tableModeBlock(page: Page): Locator {
  return wizard(page).locator('.form-group').filter({ has: page.locator('label', { hasText: 'Table mode' }) }).first();
}

/** The playbook source's first input (its domain): a plain textarea per input variable, bound like any form field. */
export async function fillPlaybookParam(page: Page, name: string, value: string): Promise<void> {
  const ta = wizard(page).locator(`textarea[placeholder="Value or Jinja expression for ${name}"]`).first();
  await ta.fill(value);
  await ta.blur();
  await page.waitForTimeout(300);
}

/** Type a Jinja template into the output step's template editor (replacing the text it holds). */
export async function typeJinjaTemplate(page: Page, template: string): Promise<void> {
  await wizard(page).locator('textarea.action-renderer-jinja-template').first().fill(template);
}

/** Press Render in the Jinja editor and wait for the output to draw (the HTML preview of the template). */
export async function renderJinja(page: Page): Promise<void> {
  await wizard(page).locator('button', { hasText: 'Render' }).first().click();
  await wizard(page).locator('.action-renderer-jinja-pane .jinja-html-preview, .action-renderer-jinja-pane iframe, .action-renderer-jinja-pane ul').first()
    .waitFor({ state: 'visible', timeout: 30_000 }).catch(() => undefined);
  await page.waitForTimeout(800);
}

/** The output step's sample block under the path status (the executed sample the path is resolved against). */
export function pathSample(page: Page): Locator {
  return wizard(page).locator('.action-renderer-tree-wrap pre.action-renderer-sample').first();
}
