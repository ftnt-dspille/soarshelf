// The connector's picture helpers: thin wrappers over the kit's FortiSOAR page library, plus the one API read a step needs
// (the id of an ingested alert, so the record picture opens a real record). Nothing here writes to the box.
import type { FortisoarSession } from 'docubot/products/fortisoar';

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

/**
 * The id of an alert the connector's ingestion wrote (the source the mapping stamps). A read only: the picture opens
 * the record, nothing is created or changed. Throws when the box holds none, so the step fails with that reason.
 */
export async function firstIngestedAlert(soar: FortisoarSession, source: string): Promise<string> {
  const res: any = await soar.api('POST', '/api/query/alerts', {
    logic: 'AND',
    filters: [{ field: 'source', operator: 'eq', value: source }],
  });
  const items: any[] = res?.['hydra:member'] ?? res?.data ?? [];
  if (!items.length || !items[0]?.uuid) throw new Error(`no alert with source "${source}" on this box: run the ingestion first`);
  return String(items[0].uuid);
}

/** The uuid of a use-case playbook imported to the box, by its exact name. Read only. */
export async function useCasePlaybook(soar: FortisoarSession, name: string): Promise<string> {
  const res: any = await soar.api('POST', '/api/query/workflows', {
    logic: 'AND',
    filters: [{ field: 'name', operator: 'eq', value: name }],
  });
  const items: any[] = res?.['hydra:member'] ?? res?.data ?? [];
  if (!items.length || !items[0]?.uuid) throw new Error(`no playbook named "${name}" on this box: import the use cases first`);
  return String(items[0].uuid);
}
