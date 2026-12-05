// Widget-specific UI for the Agentic Assistant (agenticAssistant, 1.4.x) pictures: the drawer over the playbook designer,
// its chat turns, the PLAYBOOK YAML pane, an enhancement offer, and the settings dialog. data-testid values come from the
// widget's view.html and edit.html. Generic designer moves (open a playbook) live in the kit's fsr-ui library.
import type { Locator, Page } from '@playwright/test';

export const PLAYBOOK = 'Action - Asset Mitigation';
export const PROMPT_PLACEHOLDER = 'Describe a change to this playbook…';
export const SETTINGS_HEADER = 'Agentic Assistant — Settings';

/** The drawer (FortiSOAR's custom modal) that holds the widget. */
export function drawer(page: Page): Locator {
  return page.locator('.custom-modal:visible').first();
}

export function prompt(page: Page): Locator {
  return page.getByPlaceholder(PROMPT_PLACEHOLDER);
}

/** Assistant messages in the transcript, oldest first. */
export function assistantMessages(page: Page): Locator {
  return page.locator('[data-testid^="chat-message-assistant-"]');
}

/** Send a prompt and wait until the assistant has answered (its message is there and nothing is still streaming). */
export async function ask(page: Page, text: string): Promise<void> {
  const before = await assistantMessages(page).count();
  await prompt(page).fill(text);
  await page.getByRole('button', { name: 'Send', exact: true }).click();
  await page.waitForFunction((n) => {
    const msgs = document.querySelectorAll('[data-testid^="chat-message-assistant-"]');
    const streaming = document.querySelector('[data-testid="streaming-preview"], [data-testid="typing-indicator"]');
    return msgs.length > n && !streaming;
  }, before, { timeout: 240_000 });
  await settle(page);
}

/** Two animation frames after the transcript changes. */
export async function settle(page: Page): Promise<void> {
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}
