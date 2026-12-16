// The connector's picture helpers: thin wrappers over the kit's FortiSOAR page library, plus the one API read a step needs
// (the id of an ingested alert, so the record picture opens a real record). Nothing here writes to the box.
import type { FortisoarSession } from 'docubot/products/fortisoar';
import type { FsrList, pyfsr } from 'docubot/products/fortisoar';

/** Open the connector's detail panel from the Content Hub (the tile title is the connector's display label). */
export async function openDetail(soar: FortisoarSession, label: string): Promise<void> {
  await soar.ui.contentHub.openConnector(label);
}

/** Switch the open connector panel to a tab by its visible label. */
export async function openTab(soar: FortisoarSession, tab: string): Promise<void> {
  await soar.ui.contentHub.openConnectorTab(tab);
}

/** Close the wizard modal the step opened (the Cancel button), so no later picture inherits it. */
export async function closeModal(soar: FortisoarSession): Promise<void> {
  await soar.ui.dialogs.dismissDialog({ via: 'cancel' });
}

/** The records of an /api/query reply: `hydra:member`, or a bare `data` array (the fallback the driver has always read). */
function rowsOf<T>(res: FsrList<T> | undefined): T[] {
  const data: unknown = res?.data;
  return res?.['hydra:member'] ?? (Array.isArray(data) ? data as T[] : []);
}

/**
 * The id of an alert the connector's ingestion wrote (the source the mapping stamps). A read only: the picture opens
 * the record, nothing is created or changed. Throws when the box holds none, so the step fails with that reason.
 */
export async function firstIngestedAlert(soar: FortisoarSession, source: string): Promise<string> {
  const res = await soar.api<FsrList<pyfsr.Alert>>('POST', '/api/query/alerts', {
    logic: 'AND',
    filters: [{ field: 'source', operator: 'eq', value: source }],
  });
  const items = rowsOf(res);
  if (!items.length || !items[0]?.uuid) throw new Error(`no alert with source "${source}" on this box: run the ingestion first`);
  return String(items[0].uuid);
}

/** The uuid of a use-case playbook imported to the box, by its exact name. Read only. */
export async function useCasePlaybook(soar: FortisoarSession, name: string): Promise<string> {
  const res = await soar.api<FsrList<pyfsr.Workflow>>('POST', '/api/query/workflows', {
    logic: 'AND',
    filters: [{ field: 'name', operator: 'eq', value: name }],
  });
  const items = rowsOf(res);
  if (!items.length || !items[0]?.uuid) throw new Error(`no playbook named "${name}" on this box: import the use cases first`);
  return String(items[0].uuid);
}

/**
 * Open the Data Ingestion wizard for the connector row (label + version as the row shows), through its Settings link.
 * The wizard is a full-height side panel on this build, not a modal, so the wait is on its Start screen text.
 */
export async function openIngestionWizard(soar: FortisoarSession, label: string, version: string): Promise<void> {
  const page = soar.page;
  await page.goto(new URL(page.url()).origin + '/data-ingestion', { waitUntil: 'domcontentloaded', timeout: 60000 });
  const row = page.locator('a.accordion-toggle').filter({ hasText: label }).filter({ hasText: version }).first();
  await row.scrollIntoViewIfNeeded();
  await row.click();
  await page.getByText('Settings', { exact: true }).first().click({ timeout: 15000 });
  await page.getByText(/start by fetching some data/i).first().waitFor({ timeout: 20000 });
}
