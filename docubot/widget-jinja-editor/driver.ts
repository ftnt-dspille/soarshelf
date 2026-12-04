// Widget-specific UI for the Jinja Editor (jinjaEditorWidget) pictures: the widget's own selectors and the arrival
// proofs each picture waits on. Generic dashboard moves (select a dashboard, edit mode) live in the kit's fsr-ui
// library; this file is the one place the widget's markup is named (the view has no data-testid, so these are its
// classes, found with `make explore`).
import type { Locator, Page } from '@playwright/test';

/** The tile's title, as the dashboard shows it. */
export const TILE = 'Jinja Editor';
/** The settings form's header: the widget's own edit dialog (the kit's generic opener waits for a "Settings" header). */
export const SETTINGS_HEADER = 'Configure Jinja Editor widget';

/** The widget's root inside its dashboard tile. */
export function tile(page: Page): Locator {
  return page.locator('.widget-placement').filter({ hasText: TILE }).first();
}
export function widget(page: Page): Locator {
  return tile(page).locator('.jinja-editor-widget').first();
}
/** The input JSON pane (first Monaco editor) and the template pane (second). */
export function inputPane(page: Page): Locator {
  return widget(page).locator('.monaco-pane').nth(0);
}
export function templatePane(page: Page): Locator {
  return widget(page).locator('.monaco-pane').nth(1);
}

/** Wait until both editors and the toolbar have rendered (the arrival proof for every picture). */
export async function waitForWidget(page: Page): Promise<void> {
  await widget(page).waitFor({ state: 'visible', timeout: 90_000 });
  await templatePane(page).locator('.view-lines').first().waitFor({ state: 'visible', timeout: 60_000 });
  await widget(page).locator('.render-btn').first().waitFor({ state: 'visible', timeout: 30_000 });
}

/** A wide viewport (the tile is a full-width row: ~1430 px), the widget brought to the top, and layout settled. */
export async function frame(page: Page, width = 1500, height = 1100): Promise<void> {
  await page.setViewportSize({ width, height });
  await widget(page).evaluate((el) => el.scrollIntoView({ block: 'start' }));
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}

/** Pick an example from the template example list by its label, then wait until the template pane shows it. */
export async function chooseExample(page: Page, label: string, marker: string): Promise<void> {
  await widget(page).locator('.jinja-example-picker').selectOption({ label });
  await templatePane(page).locator('.view-lines').filter({ hasText: marker }).first().waitFor({ state: 'visible', timeout: 30_000 });
}

/** Replace the whole template text by typing it into the template editor. */
export async function typeTemplate(page: Page, text: string): Promise<void> {
  await templatePane(page).locator('.view-lines').first().click();
  await page.keyboard.press('ControlOrMeta+A');
  await page.keyboard.insertText(text);   // no per-key auto-closing: the template text is exactly as written
}

/** Set the input JSON to a minified document through the input editor's own model (typing a long JSON string into
 *  Monaco is unreliable: its auto-closing inserts stray characters), then press Format JSON and wait until the editor
 *  shows the formatted lines. */
export async function formatInput(page: Page, minified: string): Promise<void> {
  await page.evaluate((text) => {
    const monaco = (window as any).monaco;
    const pane = document.querySelectorAll('.jinja-editor-widget .monaco-pane')[0];
    const editor = monaco.editor.getEditors().find((e: any) => pane.contains(e.getDomNode()));
    editor.setValue(text);
  }, minified);
  await widget(page).locator('button', { hasText: 'Format JSON' }).first().click();
  await inputPane(page).locator('.view-line').nth(5).waitFor({ state: 'attached', timeout: 15_000 });
}

/** Press Render and wait until the output has drawn (the spinner is gone and the output holds text). */
export async function render(page: Page): Promise<void> {
  await widget(page).locator('.render-btn').first().click();
  await widget(page).locator('.output-loader').first().waitFor({ state: 'hidden', timeout: 60_000 }).catch(() => undefined);
  // The output draws in the tab it auto-selects: a raw textarea, a JSON editor or the HTML preview frame.
  await page.waitForFunction(() => {
    const ta = document.querySelector('.jinja-editor-widget .output-area textarea') as HTMLTextAreaElement | null;
    return (!!ta && ta.value.length > 0) || !!document.querySelector('.jinja-editor-widget .jinja-html-preview')
      || !!document.querySelector('.jinja-editor-widget .output-area .view-lines');
  }, undefined, { timeout: 60_000 });
}

/** Wait for the template editor's lint markers (squiggles) to draw. */
export async function waitForLintMarkers(page: Page): Promise<void> {
  await templatePane(page).locator('.squiggly-error, .squiggly-warning').first().waitFor({ state: 'attached', timeout: 30_000 });
}

/** Wait for the error display: the output textarea carries the error border and the server's message. */
export async function waitForErrorOutput(page: Page): Promise<void> {
  await widget(page).locator('.output-area textarea.has-error-border').first().waitFor({ state: 'visible', timeout: 60_000 });
}

/** Open the code completion list at the cursor. The list's details pane (the "Widget input payload" box that the
 *  first suggestion carries) is hidden for the picture: it is Monaco's hover text, not part of the widget's layout. */
export async function openCompletion(page: Page, partial: string): Promise<Locator> {
  await templatePane(page).locator('.view-lines').first().click();
  await page.keyboard.press('ControlOrMeta+A');
  await page.keyboard.type(partial);
  await page.keyboard.press('Control+Space');
  const list = page.locator('.suggest-widget.visible').first();
  await list.locator('.monaco-list-row').first().waitFor({ state: 'visible', timeout: 15_000 });
  await page.addStyleTag({ content: '.suggest-details-container, .suggest-details { display: none !important; }' });
  return list;
}

/** Output tab: Raw, JSON or HTML. The view draws the chosen tab's body when the tab is picked. */
export async function setOutputTab(page: Page, tab: 'Raw' | 'JSON' | 'HTML'): Promise<void> {
  await widget(page).locator('.jinja-output-tabs a', { hasText: new RegExp(`^${tab}$`) }).first().click();
  if (tab === 'HTML') {
    await widget(page).locator('.jinja-html-preview').first().waitFor({ state: 'visible', timeout: 30_000 });
  }
}

/** Choose a pane layout preset by its option value (equal, outputFocus, templateFocus, splitBottom, stacked) and
 *  wait until the output pane's classes have changed to the preset's. */
export async function setLayout(page: Page, preset: string): Promise<void> {
  const out = widget(page).locator('.jinja-pane').nth(2);
  const before = await out.getAttribute('class');
  await widget(page).locator('.jinja-layout-picker').selectOption(preset);
  await page.waitForFunction(
    (prev) => {
      const panes = document.querySelectorAll('.jinja-editor-widget .jinja-pane');
      return !!panes[2] && panes[2].getAttribute('class') !== prev;
    },
    before,
    { timeout: 15_000 },
  );
}

/** Open the Filters palette (the toggle highlights while open). */
export async function openFilters(page: Page): Promise<Locator> {
  await widget(page).locator('.jinja-filter-toggle').click();
  const pal = widget(page).locator('.jinja-filter-palette').first();
  await pal.waitFor({ state: 'visible', timeout: 15_000 });
  return pal;
}

/** Type into the palette's search and wait until the list has narrowed to a matching filter. */
export async function searchFilters(page: Page, query: string): Promise<void> {
  const pal = widget(page).locator('.jinja-filter-palette').first();
  await pal.locator('.jinja-filter-palette-search input').fill(query);
  await pal.locator('.jinja-filter-item-name', { hasText: query }).first().waitFor({ state: 'visible', timeout: 15_000 });
}

/** Open the output pane's expand modal (the third expand control) and wait for the modal. */
export async function openOutputExpand(page: Page): Promise<Locator> {
  await widget(page).locator('.jinja-output-expand').nth(2).click();
  const modal = page.locator('.jinja-output-modal').first();
  await modal.waitFor({ state: 'visible', timeout: 15_000 });
  return modal;
}

/** Close the expand modal with its own close control. */
export async function closeExpand(page: Page): Promise<void> {
  await page.locator('.jinja-output-modal').first().locator('button').first().click();
  await page.locator('.jinja-output-modal').first().waitFor({ state: 'hidden', timeout: 10_000 }).catch(() => undefined);
}

/** The settings dialog (opened by the tile's pencil in dashboard edit mode). */
export function settingsDialog(page: Page): Locator {
  return page.locator('.modal-content').filter({ hasText: SETTINGS_HEADER }).last();
}

/** Open the tile's settings dialog: the pencil is clicked raw (the toolbar sits under the dashboard chrome). */
export async function openSettings(page: Page): Promise<void> {
  const pencil = tile(page).locator('button[id^="edit-widget-"][title="Edit Widget"]').first();
  await pencil.waitFor({ state: 'attached', timeout: 15_000 });
  await pencil.evaluate((el: HTMLElement) => el.click());
  await settingsDialog(page).waitFor({ state: 'visible', timeout: 30_000 });
}

/** Close the settings dialog without saving. */
export async function closeSettings(page: Page): Promise<void> {
  await page.keyboard.press('Escape');
  await settingsDialog(page).waitFor({ state: 'hidden', timeout: 8_000 }).catch(() => undefined);
}

/** Hover the first lint squiggle in the template editor and wait for Monaco's marker hover (the server's message for
 *  that line) to draw. Returns the hover so the picture can crop around it. */
export async function hoverLintError(page: Page): Promise<Locator> {
  const sq = templatePane(page).locator('.squiggly-error').first();
  const box = await sq.boundingBox();
  if (!box) throw new Error('no lint squiggle to hover');
  // Move the pointer in steps onto the squiggle: Monaco shows the marker hover on mouse movement.
  await page.mouse.move(box.x + box.width / 2, box.y - 40);
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2, { steps: 8 });
  const hover = page.locator('.monaco-hover').filter({ hasText: 'never closed' }).first();
  await hover.waitFor({ state: 'visible', timeout: 15_000 });
  return hover;
}
