// Widget-specific UI for the FortiEDR Command Timeline (fortiedrCommandTimeline) pictures: the widget's own selectors
// (its data-testid values), the arrival proofs each picture waits on, and the graph's node taps. The widget is a View
// Panel widget only: the pictures are taken on an alert's detail view, where the widget is placed in the alert's
// detail template for the run (the spec restores the template).
import type { Locator, Page } from '@playwright/test';

/** The widget's root inside the alert's detail view. Every picture is taken of it (or of a part of it). */
export const ROOT = '[data-testid="fortiedr-command-timeline-root"]';

export function widget(page: Page): Locator {
  return page.locator(ROOT).first();
}

/** Wait until the timeline has rendered its steps (the arrival proof for every picture). The graph tab is not needed. */
export async function waitForTimeline(page: Page): Promise<void> {
  await widget(page).locator('[data-testid="fortiedr-command-timeline-ready"]').first().waitFor({ state: 'visible', timeout: 90_000 });
  await widget(page).locator('[data-testid="fortiedr-command-timeline-step"]').first().waitFor({ state: 'visible', timeout: 30_000 });
}

/** Bring the widget to the top of a wide viewport and let the layout settle. */
export async function frame(page: Page, h = 1100): Promise<void> {
  const vp = page.viewportSize() ?? { width: 1500, height: 900 };
  if (vp.height < h) await page.setViewportSize({ width: vp.width, height: h });
  await widget(page).evaluate((el) => el.scrollIntoView({ block: 'start' }));
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}

/** The timeline's step rows (the story view), in order. */
export function steps(page: Page): Locator {
  return widget(page).locator('[data-testid="fortiedr-command-timeline-step"]');
}

/** The first step that carries a command line and a signal chip (a shell with a socket, an elevation, a temp path). */
export function stepWithSignals(page: Page): Locator {
  return steps(page).filter({ has: page.locator('.fctl-signals .fctl-sig') }).first();
}

/** Expand the folded lead-in ("Show the earlier N") and wait until the earlier steps are drawn. */
export async function showLead(page: Page): Promise<void> {
  const btn = widget(page).locator('.fctl-lead-btn').first();
  if (!(await btn.isVisible().catch(() => false))) return;
  const before = await steps(page).count();
  await btn.click();
  await page.waitForFunction((n) => document.querySelectorAll('[data-testid="fortiedr-command-timeline-step"]').length > n, before, { timeout: 15_000 });
}

/** Open a step's details ("Show details"): the stage facts (cert, bits, child PID, time) and the module frames. */
export async function openStep(page: Page, step: Locator): Promise<Locator> {
  await step.locator('.fctl-body').first().click();
  const detail = step.locator('[data-testid="fortiedr-command-timeline-detail"]').first();
  await detail.waitFor({ state: 'visible', timeout: 15_000 });
  return detail;
}

/** Switch to the Graph tab and wait for the cytoscape canvas to be laid out (the graph's canvas has a pixel size). */
export async function openGraph(page: Page): Promise<Locator> {
  await widget(page).locator('[data-testid="fortiedr-command-timeline-tab-graph"]').click();
  const graph = widget(page).locator('[data-testid="fortiedr-command-timeline-graph"]').first();
  await graph.waitFor({ state: 'visible', timeout: 30_000 });
  await page.waitForFunction(() => {
    const cy = (window as any).__fctlCy;
    return !!cy && cy.nodes().length > 0 && cy.nodes().first().renderedPosition() !== undefined;
  }, undefined, { timeout: 30_000 });
  await page.waitForTimeout(600);   // the layout's final positions settle after the first paint
  return graph;
}

/** Tap a graph node by its name with a real pointer click at its rendered position (the graph's own tap handler opens
 *  the node detail). Returns the detail panel. */
/** The graph node the picture taps: unique by name in the demo chain ("bash" appears twice). */
export const NODE_UNDER_TEST = 'Internet host';

export async function tapNode(page: Page, name: string): Promise<Locator> {
  const pos = await page.evaluate((n) => {
    const cy = (window as any).__fctlCy;
    const node = cy.nodes().filter((x: any) => x.data('name') === n || x.data('label') === n).first();
    if (!node || node.empty()) return null;
    const p = node.renderedPosition();
    const box = document.getElementById('fctl-cy')!.getBoundingClientRect();
    return { x: box.left + p.x, y: box.top + p.y };
  }, name);
  if (!pos) throw new Error(`no graph node named "${name}"`);
  await page.mouse.click(pos.x, pos.y);
  const detail = widget(page).locator('[data-testid="fortiedr-command-timeline-detail"]').first();
  await detail.waitFor({ state: 'visible', timeout: 15_000 });
  return detail;
}

/** The graph's legend row (ancestry, activity, internet host) under the canvas. */
export function legend(page: Page): Locator {
  return widget(page).locator('[data-testid="fortiedr-command-timeline-legend"]').first();
}

/** The timeline's header: the narrative line, the summary tabs and the event facts (OS, ASN, event count). */
export function header(page: Page): Locator {
  return widget(page).locator('.fctl-head').first();
}
