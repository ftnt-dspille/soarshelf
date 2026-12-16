// Widget-specific UI for the ZTP Automation Step Graph (ztpAutomationGraph) pictures: the widget's own data-testid
// values, the cytoscape node positions (the graph draws on a canvas; the node centres come from the instance the
// widget keeps on its container), and the arrival proof each picture waits on. The graph is a View Panel widget on a
// device record (ztpf_devices), so the spec puts a scratch detail template with one graph on a device's page.
// Several graphs can share a page: each widget instance binds its own cytoscape container (a per-instance id), and the
// node lookups here go through the root, so each graph is read from its own tile.
import type { Locator, Page } from '@playwright/test';

/** The part of the graph's cytoscape instance this driver reads (the widget publishes it on the window). */
interface CyNode { data(key: string): unknown; position(axis: 'x' | 'y'): number; renderedPosition(): { x: number; y: number } }
interface CyNodes { readonly length: number; first(): CyNode; filter(f: (n: CyNode) => boolean): CyNodes; toArray(): CyNode[]; sort(f: (a: CyNode, b: CyNode) => number): CyNode[] }
interface CyCore { nodes(): CyNodes; panBy(p: { x: number; y: number }): void }

/** The scratch detail templates the spec creates on ztpf_devices: the default layout, a card-node layout and a zig-zag
 *  grid. Each holds one graph, and a picture selects the one it needs. */
export const TEMPLATES = {
  overview: 'docubot widget capture ztp-automation-graph',
  card: 'docubot widget capture ztp-automation-graph card',
  grid: 'docubot widget capture ztp-automation-graph grid',
} as const;

/** The graph's root (the header, legend and graph of one widget). */
export const ROOT = '[data-testid="ztp-automation-graph-root"]';
/** The step detail popup a node tap opens (inside the root). */
export const MODAL = '[data-testid="ztp-ag-modal"]';
/** The settings dialog's header, as the widget's edit.html draws it. */
export const SETTINGS_TITLE = 'Edit ZTP Automation Step Graph';

export function graph(page: Page): Locator {
  return page.locator(ROOT).first();
}

/** Wait until the graph is compiled, has drawn its canvas and shows a status (no raw {{ }}). */
export async function waitForGraph(page: Page): Promise<void> {
  await page.waitForFunction((sel) => {
    const el = document.querySelector(sel) as HTMLElement | null;
    const mode = el?.querySelector('[data-testid="ztp-ag-mode"]')?.textContent ?? '';
    return !!el && el.classList.contains('ng-scope') && !!el.querySelector('.ztp-ag__cy-inner canvas') && !!mode.trim() && !mode.includes('{{');
  }, ROOT, { timeout: 120_000 });
}

/** Viewport centre of the node at `index` (in the order the steps are drawn), read from the cytoscape instance. */
export async function nodeCentre(page: Page, index: number): Promise<{ x: number; y: number; label: string }> {
  const at = await page.evaluate(([sel, n]) => {
    const host = document.querySelector<HTMLElement & { _cyreg?: { cy?: CyCore } }>(`${sel} .ztp-ag__cy-inner`);
    const cy = host?._cyreg?.cy;
    if (!cy || !host) return null;
    const node = cy.nodes().sort((a, b) => a.position('x') - b.position('x') || a.position('y') - b.position('y'))[n];
    if (!node) return null;
    const c = host.getBoundingClientRect();
    const p = node.renderedPosition();
    return { x: Math.round(c.left + p.x), y: Math.round(c.top + p.y), label: String(node.data('label') ?? '') };
  }, [ROOT, index] as const);
  if (!at) throw new Error(`graph node ${index} is not drawn`);
  return at;
}

/** Tap a node and wait for its step popup. */
export async function tapNode(page: Page, index: number): Promise<void> {
  const n = await nodeCentre(page, index);
  await page.mouse.click(n.x, n.y);
  await page.locator(MODAL).first().waitFor({ state: 'visible', timeout: 15_000 });
}

/** The header row and the graph window under it (the header is a one-line strip on its own). */
export function headerAndGraph(page: Page): Locator[] {
  return [graph(page).locator('.ztp-ag__header'), graph(page).locator('.ztp-ag__cy')];
}
