// Widget-specific UI for the Agentic Assistant Monitor (agenticAssistantMonitor, 1.1.x) pictures: the widget root and
// the settings dialog. The per-tab arrival proof (openMonitorTab) and the tab readers come from the kit's fsr-ui monitor
// library; data-testid values come from the widget's view.html. Generic dashboard moves live in the kit's fsr-ui library.
import type { Locator, Page } from '@playwright/test';

export const SETTINGS_HEADER = 'Agentic Assistant Monitor - Settings';

export function root(page: Page): Locator {
  return page.locator('[data-testid="soc-monitor-root"]').first();
}

/** The widget's settings dialog (dashboard edit mode, the tile's pencil). */
export function dialog(page: Page): Locator {
  return page.locator('.modal-content').filter({ hasText: SETTINGS_HEADER }).last();
}

/** Two animation frames: the charts and tables lay out after the tab's data arrives. */
export async function settle(page: Page): Promise<void> {
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}

/** A wide viewport with the widget brought to the top. */
export async function frame(page: Page, width = 1500, height = 1100): Promise<void> {
  await page.setViewportSize({ width, height });
  await root(page).evaluate((el) => el.scrollIntoView({ block: 'start' }));
  await settle(page);
}
