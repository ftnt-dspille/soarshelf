// Widget-specific UI for the FortiEDR Command Timeline (fortiedrCommandTimeline) pictures: the widget's own selectors
// (its data-testid values), the arrival proofs each picture waits on, and the graph's node taps. The widget is a View
// Panel widget only: the pictures are taken on an alert's detail view, where the widget is placed in the alert's
// detail template for the run (the spec restores the template).
import type { Locator, Page } from '@playwright/test';

/** The part of the graph's cytoscape instance this driver reads (the widget publishes it on the window). */
interface CyNode { data(key: string): unknown; position(axis: 'x' | 'y'): number; renderedPosition(): { x: number; y: number } }
interface CyNodes { readonly length: number; first(): CyNode; filter(f: (n: CyNode) => boolean): CyNodes; toArray(): CyNode[]; sort(f: (a: CyNode, b: CyNode) => number): CyNode[] }
interface CyCore { nodes(): CyNodes; panBy(p: { x: number; y: number }): void }
declare global { interface Window { __fctlCy?: CyCore } }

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
  // The widget mounts after the alert view opens (its scripts load and the record arrives); the locator default of 20s is
  // too short on a busy box, so the root is awaited on its own budget.
  await widget(page).waitFor({ state: 'attached', timeout: 90_000 });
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
  // The alert view opens its collaboration side panel over the right edge, and it covers this tab, so a pointer click never
  // lands. The tab's own ng-click handler is what switches the view, so the click is dispatched on the element.
  await widget(page).locator('[data-testid="fortiedr-command-timeline-tab-graph"]').evaluate((el: HTMLElement) => el.click());
  const graph = widget(page).locator('[data-testid="fortiedr-command-timeline-graph"]').first();
  await graph.waitFor({ state: 'visible', timeout: 30_000 });
  await page.waitForFunction(() => {
    const cy = window.__fctlCy;
    return !!cy && cy.nodes().length > 0 && cy.nodes().first().renderedPosition() !== undefined;
  }, undefined, { timeout: 30_000 });
  await page.waitForTimeout(600);   // the layout's final positions settle after the first paint
  return graph;
}

/** Tap a process node of the graph with a real pointer click. The alert view's Comments panel covers the right edge of the
 *  graph, so only a node whose centre is not covered (elementFromPoint resolves inside the canvas) can be clicked. Process
 *  nodes with stages are preferred so the detail is rich. When no node is clear, the viewport is panned left (a view change,
 *  not a synthetic tap) until one is. Returns the node detail panel. */
export async function tapNode(page: Page): Promise<Locator> {
  const pick = () => page.evaluate(() => {
    const cy = window.__fctlCy!;
    const host = document.getElementById('fctl-cy')!;
    const hb = host.getBoundingClientRect();
    const score = (n: CyNode) => (n.data('role') === 'ancestry' ? 2 : 0) + (Number(n.data('stageCount')) > 0 ? 1 : 0);
    const nodes = cy.nodes().filter((n) => n.data('role') !== 'fold').toArray().sort((a, b) => score(b) - score(a));
    for (const n of nodes) {
      const p = n.renderedPosition();
      const x = hb.left + p.x, y = hb.top + p.y;
      const top = document.elementFromPoint(x, y);
      if (top && host.contains(top)) return { x, y, name: n.data('name') || n.data('label') };
    }
    return null;
  });
  let at = await pick();
  for (let i = 0; !at && i < 6; i++) {
    await page.evaluate(() => window.__fctlCy!.panBy({ x: -160, y: 0 }));
    await page.waitForTimeout(300);
    at = await pick();
  }
  if (!at) throw new Error('no graph node is clear of the Comments panel, even after panning the graph');
  await page.mouse.click(at.x, at.y);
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

/** The alert view opens its Comments panel at the right edge, as a per-user sticky setting, and the panel covers the right
 *  part of the graph. The pictures show the widget with the panel closed, through the panel's own close control. Whether it
 *  was open is remembered, so the teardown reopens it (the same control) and the user's view is left as it was. */
let collabWasOpen = false;

export async function closeCollabPanel(page: Page): Promise<void> {
  collabWasOpen = await page.locator('#collaborate-viewpanel').isVisible().catch(() => false);
  if (!collabWasOpen) return;
  await page.locator('#toggle-collab-panel-close').click();
  await page.waitForFunction(() => !document.querySelector('#collaborate-viewpanel'), undefined, { timeout: 15_000 });
}

export async function reopenCollabPanel(page: Page): Promise<void> {
  if (!collabWasOpen) return;
  collabWasOpen = false;
  await page.locator('#toggle-collab-panel').click();
  await page.waitForFunction(() => !!document.querySelector('#collaborate-viewpanel'), undefined, { timeout: 15_000 });
}

/** Every point of a grid across the widget's full box must resolve to the widget itself: nothing may cover it. */
export async function assertUncovered(page: Page): Promise<void> {
  const covered = await page.evaluate(() => {
    const host = document.querySelector('[data-testid="fortiedr-command-timeline-root"]')!;
    const r = host.getBoundingClientRect();
    const bad: string[] = [];
    for (let x = r.left + 4; x < r.right; x += 40) for (let y = r.top + 4; y < r.bottom; y += 40) {
      const e = document.elementFromPoint(x, y);
      if (e && !host.contains(e)) bad.push(`${Math.round(x)},${Math.round(y)}`);
    }
    return bad;
  });
  if (covered.length) throw new Error(`the widget is covered by another element at ${covered.length} points (first ${covered[0]})`);
}
