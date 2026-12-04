// Widget-specific UI for the ZTP Group Timer (ztpGroupTimer) pictures: the widget's own data-testid values and the
// arrival proof each picture waits on. The timer is a View Panel widget: it reads the run group record it sits on, so
// the spec puts a scratch view template (five timer tiles, one per theme) on a run group's detail page and selects it.
// The generic record moves (open a record, pick a template, enter template edit mode) are the kit's fsr-ui helpers.
import type { Locator, Page } from '@playwright/test';

/** The scratch detail template the spec creates on ztpf_run_groups; one timer tile per theme, in this order. */
export const TEMPLATE = 'docubot widget capture ztp-group-timer';
export const TILES = [
  { title: 'Run Timer', theme: 'digital' },
  { title: 'Flip digits', theme: 'flip' },
  { title: 'Minimal text', theme: 'minimal' },
  { title: 'Spinner ring', theme: 'ring' },
  { title: 'Compact badge', theme: 'badge' },
] as const;
/** The timer's root (one per tile). */
export const ROOT = '[data-testid="ztp-group-timer-root"]';
/** The settings dialog's header, as the widget's edit.html draws it. */
export const SETTINGS_TITLE = 'ZTP Group Timer -- Settings';

/** Tile `i` (0 = Run Timer, digital), in the order the template draws them. */
export function tile(page: Page, i: number): Locator {
  return page.locator(ROOT).nth(i);
}

/** Wait until tile `i` is compiled and shows a clock (no raw {{ }} and a digit in the reading). */
export async function waitForTile(page: Page, i: number): Promise<void> {
  await page.waitForFunction(
    ([sel, n]) => {
      const el = document.querySelectorAll(sel)[n] as HTMLElement | undefined;
      return !!el && el.classList.contains('ng-scope') && !!el.querySelector('.ztp-gt-card')
        && !el.textContent?.includes('{{') && /\d/.test(el.textContent ?? '');
    },
    [ROOT, i] as const,
    { timeout: 120_000 },
  );
}

/** The crop for tiles `from`..`to` (inclusive): their union, so a picture is never drawn shorter than the sync's
 *  minimum (one timer tile is ~130 px tall). Neighbouring tiles are real widget content from the same template. */
export function span(page: Page, from: number, to: number): Locator[] {
  return Array.from({ length: to - from + 1 }, (_, k) => tile(page, from + k));
}
