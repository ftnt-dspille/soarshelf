// Widget-specific UI for the Playbook Control Panel pictures (playbookControlPanel, v1.0.2): the widget's own markup
// (data-testid values from view.html and edit.html) and the arrival proofs each picture waits on. Generic dashboard moves
// (select a dashboard, edit mode) live in the kit's fsr-ui library; this file is the one place the widget's markup is named.
import type { Locator, Page } from '@playwright/test';

/** The tile that carries the widget (the view has no title of its own: the tile is found by its content). */
export const TILE = '.widget-placement:has([data-testid="pcp-root"])';

/** The widget root: every picture is taken of this element (or of the configuration dialog). */
export function widget(page: Page): Locator {
  return page.locator(TILE).first().locator('[data-testid="pcp-root"]').first();
}

/** The panel tabs, by the widget's own panel ids (settings, actions, runs, records, inputs, history). */
export type Panel = 'settings' | 'actions' | 'runs' | 'records' | 'inputs' | 'history';

/** The view has loaded its collection: the title shows the collection name and the playbook count is drawn. */
export async function waitForCollection(page: Page, name: string, playbooks: number): Promise<void> {
  const root = widget(page);
  await root.locator('[data-testid="pcp-title"]').filter({ hasText: name }).first().waitFor({ state: 'visible', timeout: 90_000 });
  await root.locator('[data-testid="pcp-count"]').filter({ hasText: `${playbooks} playbook(s)` }).first().waitFor({ state: 'visible', timeout: 90_000 }).catch(async (e) => {  // a failed read is left to the caller's retry
    const text = (await page.locator(TILE).first().innerText().catch(() => '')).slice(0, 1500);
    throw new Error(`the widget did not show ${playbooks} playbook(s): ${String(e).split('\n')[0]}\n--- tile text ---\n${text}`);
  });
  await page.waitForFunction(() => !document.querySelector('[data-testid="pcp-root"] .pcp-spin, [data-testid="pcp-root"] [data-testid="pcp-loading"]'), undefined, { timeout: 90_000 }).catch(() => undefined);
}

/** The widget's own Reload: it reads the collection's playbooks again (the view reads them once, when it is drawn). */
export async function reload(page: Page): Promise<void> {
  await widget(page).locator('[data-testid="pcp-reload"]').first().click();
}

/** Open one panel by its tab and wait until the panel is drawn. */
export async function openPanel(page: Page, panel: Panel): Promise<Locator> {
  const root = widget(page);
  await root.locator(`[data-testid="pcp-tab-${panel}"]`).first().click();
  const pane = root.locator(`[data-testid="pcp-panel-${panel}"]`).first();
  await pane.waitFor({ state: 'visible', timeout: 60_000 });
  return pane;
}

/** The settings table: every setting row drawn (the locked view, the pencil shown). */
export async function waitForSettings(page: Page, names: string[]): Promise<void> {
  const root = widget(page);
  for (const n of names) await root.locator(`[data-testid="pcp-setting-${n}"]`).first().waitFor({ state: 'visible', timeout: 60_000 });
  await root.locator('[data-testid="pcp-edit-settings"]').first().waitFor({ state: 'visible', timeout: 30_000 });
}

/** The actions: each manual playbook's card is drawn with its start-form fields. */
export async function waitForActions(page: Page, uuids: string[]): Promise<void> {
  const root = widget(page);
  for (const u of uuids) await root.locator(`[data-testid="pcp-action-${u}"]`).first().waitFor({ state: 'visible', timeout: 60_000 });
}

/** Fill one start-form field: a lookup select by its record's label, a select by its option label, or a text input. */
export async function fillStartField(page: Page, uuid: string, field: string, value: string, kind: 'text' | 'select' | 'lookup'): Promise<void> {
  const root = widget(page);
  if (kind === 'lookup') {
    await root.locator(`select[data-testid="pcp-start-${uuid}-${field}-lookup"]`).first().selectOption({ label: value });
    return;
  }
  const host = root.locator(`[data-testid="pcp-start-${uuid}-${field}"]`).first();
  await host.waitFor({ state: 'visible', timeout: 30_000 });
  if (kind === 'select') {
    await host.locator('select').first().selectOption({ label: value });
    return;
  }
  const input = host.locator('input, textarea').first();
  await input.fill(value);
  await input.press('Tab');
}

/** Run one manual playbook from its card and wait for the widget's own result line. */
export async function runAction(page: Page, uuid: string): Promise<void> {
  const root = widget(page);
  await root.locator(`[data-testid="pcp-run-${uuid}"]`).first().click();
  await root.locator(`[data-testid="pcp-run-result-${uuid}"]`).first().waitFor({ state: 'visible', timeout: 60_000 });
}

/** The records panel: every record the collection's runs touched is a row (the bulk section waits on the selection). */
export async function waitForRecords(page: Page, uuids: string[]): Promise<void> {
  const root = widget(page);
  for (const u of uuids) {
    await root.locator(`[data-testid="pcp-record-${u}"]`).first().waitFor({ state: 'visible', timeout: 120_000 }).catch(async (e) => {
      const text = (await root.innerText().catch(() => '')).slice(0, 1200);
      const rows = await root.locator('[data-testid^="pcp-record-"]').count();
      throw new Error(`record ${u} not drawn (${rows} record row(s) drawn): ${String(e).split('\n')[0]}\n--- records panel text ---\n${text}`);
    });
  }
}

/** Tick the given records and wait for the bulk-run section to plan them (one playbook per module, shared inputs drawn). */
export async function selectRecordsForBulk(page: Page, uuids: string[]): Promise<void> {
  const root = widget(page);
  for (const u of uuids) await root.locator(`[data-testid="pcp-record-pick-${u}"]`).first().check();
  await root.locator('[data-testid="pcp-bulk"]').first().waitFor({ state: 'visible', timeout: 60_000 });
  await root.locator('[data-testid="pcp-bulk-run"]').first().waitFor({ state: 'visible', timeout: 60_000 });
}

/** The runs table: at least `rows` runs drawn. */
export async function waitForRuns(page: Page, rows: number): Promise<void> {
  const root = widget(page);
  await root.locator('[data-testid="pcp-runs-table"] tbody tr').nth(rows - 1).waitFor({ state: 'visible', timeout: 90_000 });
}

/**
 * The manual inputs inbox: refresh until the pending input of the run is listed (the wait is on the widget's own table,
 * not a timer). Returns the row's input id, read from its data-testid.
 */
export async function waitForPendingInput(page: Page, timeoutMs = 180_000): Promise<string> {
  const root = widget(page);
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    await waitForInboxIdle(page);
    const rows = root.locator('[data-testid="pcp-inputs-table"] tbody tr[data-testid^="pcp-input-"]');
    if (await rows.count() > 0) {
      const tid = await rows.first().getAttribute('data-testid');
      return String(tid).replace(/^pcp-input-/, '');
    }
    if (Date.now() > deadline) throw new Error('no pending manual input reached the inbox in time');
    await root.locator('[data-testid="pcp-inputs-refresh"]').first().click();
    await root.locator('[data-testid="pcp-inputs-empty"], [data-testid="pcp-inputs-table"]').first().waitFor({ state: 'visible', timeout: 30_000 });
  }
}

/**
 * The inbox has finished loading: its Refresh button is enabled again (it is disabled while the widget reads the inbox).
 * A row can be drawn before the load ends, and the load's end clears any tick, so ticks wait for this.
 */
export async function waitForInboxIdle(page: Page): Promise<void> {
  await widget(page).locator('[data-testid="pcp-inputs-refresh"]:not([disabled])').first().waitFor({ state: 'visible', timeout: 120_000 });
}

/** Tick the pending input (once the inbox load has ended) and wait for the answer bar with its option buttons. */
export async function selectPendingInput(page: Page, id: string): Promise<void> {
  const root = widget(page);
  await waitForInboxIdle(page);
  await root.locator(`[data-testid="pcp-input-pick-${id}"]`).first().check();
  await root.locator('[data-testid="pcp-answer-bar"]').first().waitFor({ state: 'visible', timeout: 30_000 });
}

/** Answer the picked input with one of its options (the widget's own answer button); waits for the widget's result. */
export async function answerPendingInput(page: Page, option: string): Promise<void> {
  const root = widget(page);
  await root.locator(`[data-testid="pcp-answer-${option}"]`).first().click();
  await root.locator('[data-testid="pcp-answer-result"]').first().waitFor({ state: 'visible', timeout: 60_000 });
}

/**
 * Open the widget's configuration dialog from dashboard edit mode: the tile's pencil ("Edit Widget"), then the dialog
 * whose form carries the collection picker. The collection list loads from the box; wait until the chosen one is drawn.
 */
export async function openConfigDialog(page: Page, collectionName: string): Promise<Locator> {
  const pencil = page.locator('button[id^="edit-widget-"][title="Edit Widget"]').first();   // one widget per scratch dashboard
  await pencil.waitFor({ state: 'attached', timeout: 30_000 });
  await pencil.evaluate((el: HTMLElement) => el.click());   // a raw click: the tile toolbar sits under the dashboard chrome
  const dialog = page.locator('.modal-content').filter({ has: page.locator('[data-testid="pcp-cfg-collection"]') }).last();
  await dialog.waitFor({ state: 'visible', timeout: 30_000 });
  const picker = dialog.locator('[data-testid="pcp-cfg-collection"]').first();
  await picker.locator('option').filter({ hasText: collectionName }).first().waitFor({ state: 'attached', timeout: 60_000 });
  await page.waitForFunction((name) => {
    const sel = document.querySelector('[data-testid="pcp-cfg-collection"]') as HTMLSelectElement | null;
    return !!sel && !!sel.selectedOptions[0] && sel.selectedOptions[0].textContent?.trim() === name;
  }, collectionName, { timeout: 60_000 });
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
  return dialog;
}

/** Close the configuration dialog without saving (its own Cancel button). */
export async function closeConfigDialog(page: Page): Promise<void> {
  await page.locator('[data-testid="pcp-cfg-cancel"]').first().click();
  await page.locator('[data-testid="pcp-cfg-collection"]').first().waitFor({ state: 'hidden', timeout: 15_000 }).catch(() => undefined);
}
