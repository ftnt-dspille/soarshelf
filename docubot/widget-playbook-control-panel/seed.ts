// Demo data for the Playbook Control Panel pictures: one module shared by the picture spec and the explore scripts, so a
// step proven by hand in explore runs against exactly the state the spec builds.
import { randomUUID } from 'node:crypto';
import type { FortisoarSession } from 'docubot/products/fortisoar';
import type { FsrList, pyfsr } from 'docubot/products/fortisoar';

export const WIDGET_TYPE = 'playbookControlPanel-1.0.4';   // the package this spec was written for (name-version)
export const DASHBOARD = 'docubot widget capture playbook-control-panel';
export const COLLECTION = 'Endpoint Response Desk';
export const PANELS = ['settings', 'actions', 'runs', 'records', 'inputs', 'history'];

// Documentation-range addresses only (RFC 5737): the start forms and the alert text use these.
export const ATTACKER_IP = '198.51.100.23';
export const HOST_IP = '203.0.113.47';


const log = (m: string): void => console.log(`[playbook-control-panel seed] ${m}`);

// ----------------------------------------------------------------------------------------------- playbook seed (REST)
// The Manual trigger, Set Variable and Manual Input step types are the platform's own (the same UUIDs the kit's
// playbook helpers use). The start forms are the platform's inputVariables shape; the Configuration step carries the
// settings schema under _settings_schema (the widget reads it there).
export const TRIGGER_TYPE = '/api/3/workflow_step_types/f414d039-bb0d-4e59-9c39-a8f1e880b18a';       // Manual
export const SETVAR_TYPE = '/api/3/workflow_step_types/04d0cf46-b6a8-42c4-8683-60a7eaa69e8f';        // Set Variable
export const MANUAL_INPUT_TYPE = '/api/3/workflow_step_types/fc04082a-d7dc-4299-96fb-6837b1baa0fe';   // Manual Input

type IriOf = (key: string) => string;
interface NodeSpec { key: string; name: string; type: 'set' | 'input'; args: Record<string, unknown> | ((iri: IriOf) => Record<string, unknown>) }
interface EdgeSpec { from: string; to: string; label?: string }
interface PlaybookSpec { name: string; collection: string; module: string; inputVariables: unknown[]; nodes: NodeSpec[]; edges: EdgeSpec[] }

/** The Configuration step's settings schema (v1) and its saved values: the Settings panel reads both from this step. */
const settingsSchema = (settings: Array<Record<string, unknown>>) => ({ v: 1, settings });

const lookupField = (name: string, label: string, required: boolean) => ({
  name, type: 'people', label, title: 'Lookup', usable: true, tooltip: '', dataType: 'lookup', formType: 'lookup',
  dataSource: { model: 'people' }, required, defaultValue: null,
});
const picklistField = (name: string, label: string, required: boolean) => ({
  name, type: 'picklists', label, title: 'Picklist', usable: true, tooltip: '', dataType: 'picklist', formType: 'picklist',
  dataSource: { model: 'picklists', query: { sort: [{ field: 'orderIndex', direction: 'ASC' }], logic: 'AND', filters: [{ field: 'listName__name', value: 'Severity', operator: 'eq' }] } },
  required, defaultValue: null,
});
const selectField = (name: string, label: string, options: string[], defaultValue: string | null, required: boolean) => ({
  name, type: 'string', label, title: label, usable: true, tooltip: '', dataType: 'text', formType: 'select', options, required, defaultValue,
});
const ipField = (name: string, label: string, required: boolean) => ({
  name, type: 'string', label, title: 'IPv4', usable: true, tooltip: '', dataType: 'text', formType: 'ipv4', required, defaultValue: null,
});

/** Build one playbook: a Manual trigger on `module` (a card in the Actions panel and an Execute-menu button), then its steps. */
function buildPlaybook(p: PlaybookSpec): Record<string, unknown> {
  const wfU = randomUUID();
  const routeFirst = randomUUID();
  const u: Record<string, string> = { start: randomUUID() };
  for (const n of p.nodes) u[n.key] = randomUUID();
  const iri: IriOf = (k) => `/api/3/workflow_steps/${u[k]}`;
  const nameOf: Record<string, string> = { start: 'Start' };
  for (const n of p.nodes) nameOf[n.key] = n.name;
  const startArgs = {
    route: routeFirst, title: p.name, resources: [p.module], inputVariables: p.inputVariables,
    step_variables: { input: { params: [], records: '{{vars.input.records}}' } },
    displayConditions: { [p.module]: { sort: [], limit: 30, logic: 'AND', filters: [] } },
    executeButtonText: 'Execute', noRecordExecution: false, singleRecordExecution: true,
  };
  const steps = [
    { '@type': 'WorkflowStep', uuid: u.start, name: 'Start', top: '20', left: '40', stepType: TRIGGER_TYPE, arguments: startArgs },
    ...p.nodes.map((n, i) => ({
      '@type': 'WorkflowStep', uuid: u[n.key], name: n.name, top: String(20 + 140 * (i + 1)), left: '40',
      stepType: n.type === 'input' ? MANUAL_INPUT_TYPE : SETVAR_TYPE,
      arguments: typeof n.args === 'function' ? n.args(iri) : n.args,
    })),
  ];
  const routes = p.edges.map((e, i) => ({
    '@type': 'WorkflowRoute', uuid: i === 0 ? routeFirst : randomUUID(), name: `${nameOf[e.from]}-> ${nameOf[e.to]}`,
    sourceStep: iri(e.from), targetStep: iri(e.to), label: e.label ?? null, isExecuted: false, group: null,
  }));
  return {
    '@type': 'Workflow', name: p.name, tag: null, description: null, isActive: true, singleRecordExecution: false,
    // debug on: FortiSOAR keeps a run's input (records) and step results only for debug runs, and the Records panel reads them.
    debug: true,
    collection: p.collection, triggerLimit: null, uuid: wfU, triggerStep: iri('start'), steps, routes, groups: [],
  };
}

/** The Manual Input step of the containment playbook: an analyst's note, and two answers that each route the run. */
const containmentInput = (iri: IriOf) => ({
  type: 'InputBased', record: '', agent_id: null, resources: 'alerts', is_approval: false,
  owner_detail: { isAssigned: false, emailRecipients: '' }, isRecordLinked: false, step_variables: [],
  response_mapping: {
    options: [
      { option: 'Approve containment', primary: true, step_iri: iri('approved') },
      { option: 'Keep monitoring', primary: false, step_iri: iri('monitor') },
    ],
    duplicateOption: false, customSuccessMessage: 'Awaiting Playbook resumed successfully.',
  },
  email_notification: { enabled: false, smtpParameters: [] }, customEmailExternal: false,
  inline_channel_list: [], external_channel_list: [], unauthenticated_input: false,
  external_email_subject: null, internal_email_subject: 'A FortiSOAR playbook is requesting your input',
  custom_email_body_external: null, external_email_attachments: [],
  input: {
    schema: {
      title: 'Containment decision', description: 'Approve isolating the host from the network, or keep monitoring it.',
      inputVariables: [{ name: 'analyst_note', type: 'string', label: 'Analyst note', dataType: 'text', formType: 'textarea', required: false, defaultValue: null, tooltip: '' }],
    },
  },
});

/** Poll (a condition, not a timer) until the collection lists `count` playbooks: a playbook created a moment ago may not list yet. */
async function awaitListed(soar: FortisoarSession, path: string, count: number, timeoutMs = 60_000): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    const res = await soar.api<FsrList<pyfsr.BaseRecord>>('GET', path);
    if ((res['hydra:member'] ?? []).length >= count) return;
    if (Date.now() > deadline) throw new Error(`the box lists fewer than ${count} playbook(s) at ${path}`);
    await soar.page.evaluate(() => new Promise<void>((r) => setTimeout(r, 1000)));
  }
}

export interface Seeded {
  collection: { uuid: string; name: string };
  playbooks: { block: string; assign: string; contain: string };
  alerts: { triage: string; beacon: string };
  incident: string;
  owner: string;
  dashboard: string;
}

export const seedSettings = [
  { name: 'default_block_hours', kind: 'integer', label: 'Default block (hours)', min: 1, max: 720, order: 1, tooltip: 'How long an enforced block stays in place.' },
  { name: 'severity_threshold', kind: 'select', label: 'Auto-block from severity', options: ['Low', 'Medium', 'High', 'Critical'], order: 2 },
  { name: 'auto_block', kind: 'boolean', label: 'Block without analyst approval', order: 3 },
  { name: 'ticket_queue', kind: 'text', label: 'Ticket queue', order: 4 },
];

/** Create the seed's objects, tracking each the moment it exists. Shared by the spec (memoised per run) and explore scripts. */
export async function seed(soar: FortisoarSession, track: (kind: string, id: string, label?: string) => void): Promise<Seeded> {
  // The owner lookup lists the People module. The box's People cannot be created over REST (the create answers 500 here),
  // so the lookup takes the box's own "Tenant User" record: a generic account, never a person's name.
  const listed = await soar.api<FsrList<pyfsr.User>>('GET', '/api/3/people?$limit=100');
  const owner = (listed['hydra:member'] ?? []).find((p) => p.firstname === 'Tenant' && p.lastname === 'User');
  if (!owner) throw new Error('the box has no "Tenant User" People record for the owner lookup');
  const people: Array<{ uuid: string; label: string }> = [{ uuid: String(owner.uuid), label: 'Tenant User' }];

  const coll = await soar.api<pyfsr.WorkflowCollection>('POST', '/api/3/workflow_collections', {
    name: COLLECTION, description: 'Endpoint containment and triage actions for the SOC desk', visible: true,
  });
  track('collections', String(coll.uuid), COLLECTION);
  const collIri = String(coll['@id']);

  // Block Attacker IP: alerts. A select, the Severity picklist, a People lookup and an IP.
  const block = await soar.api<pyfsr.Workflow>('POST', '/api/3/workflows', buildPlaybook({
    name: 'Block Attacker IP', collection: collIri, module: 'alerts',
    inputVariables: [
      ipField('attacker_ip', 'Attacker IP', true),
      picklistField('severity', 'Severity', false),
      selectField('block_for', 'Block for', ['1 hour', '24 hours', '7 days'], '24 hours', true),
      lookupField('owner', 'Assign owner', false),
    ],
    nodes: [
      { key: 'config', name: 'Configuration', type: 'set', args: {
        _settings_schema: settingsSchema(seedSettings),
        default_block_hours: '24', severity_threshold: 'High', auto_block: 'false', ticket_queue: 'SOC Tier 1',
      } },
      { key: 'record', name: 'Record Block Decision', type: 'set', args: {
        blocked_ip: '{{ vars.input.params.attacker_ip }}', block_for: '{{ vars.input.params.block_for }}',
      } },
    ],
    edges: [{ from: 'start', to: 'config' }, { from: 'config', to: 'record' }],
  }));
  track('workflows', String(block.uuid), 'Block Attacker IP');

  // Assign Incident Owner: incidents. The shared Severity and owner inputs also appear in the bulk run.
  const assign = await soar.api<pyfsr.Workflow>('POST', '/api/3/workflows', buildPlaybook({
    name: 'Assign Incident Owner', collection: collIri, module: 'incidents',
    inputVariables: [
      lookupField('owner', 'Assign owner', true),
      selectField('priority', 'Priority', ['P1 - Critical', 'P2 - High', 'P3 - Medium'], 'P2 - High', true),
      picklistField('severity', 'Severity', false),
    ],
    nodes: [
      { key: 'set', name: 'Set Incident Owner', type: 'set', args: {
        owner: '{{ vars.input.params.owner }}', priority: '{{ vars.input.params.priority }}',
      } },
    ],
    edges: [{ from: 'start', to: 'set' }],
  }));
  track('workflows', String(assign.uuid), 'Assign Incident Owner');

  // Contain Host After Analyst Approval: alerts. Pauses at a Manual Input step until an analyst answers.
  const contain = await soar.api<pyfsr.Workflow>('POST', '/api/3/workflows', buildPlaybook({
    name: 'Contain Host After Analyst Approval', collection: collIri, module: 'alerts',
    inputVariables: [ipField('host_ip', 'Host IP', true)],
    nodes: [
      { key: 'config', name: 'Configuration', type: 'set', args: {
        _settings_schema: settingsSchema([{ name: 'approval_timeout_hours', kind: 'integer', label: 'Approval timeout (hours)', min: 1, max: 168, order: 1 }]),
        approval_timeout_hours: '4',
      } },
      { key: 'input', name: 'Get Containment Decision', type: 'input', args: containmentInput },
      { key: 'approved', name: 'Containment Approved', type: 'set', args: { host_ip: '{{ vars.input.params.host_ip }}', decision: 'contain' } },
      { key: 'monitor', name: 'Monitoring Only', type: 'set', args: { host_ip: '{{ vars.input.params.host_ip }}', decision: 'monitor' } },
    ],
    edges: [
      { from: 'start', to: 'config' },
      { from: 'config', to: 'input' },
      { from: 'input', to: 'approved', label: 'Approve containment' },
      { from: 'input', to: 'monitor', label: 'Keep monitoring' },
    ],
  }));
  track('workflows', String(contain.uuid), 'Contain Host After Analyst Approval');

  // Scratch records the runs act on: two alerts and an incident, named like a SOC queue (no lab identity).
  const alert = async (name: string, description: string) => {
    const a = await soar.api<pyfsr.Alert>('POST', '/api/3/alerts', { name, description });
    track('alerts', String(a.uuid), name);
    return String(a.uuid);
  };
  const triage = await alert('Suspicious PowerShell spawned by Office macro (FIN-WS-0142)',
    `EDR saw WINWORD.EXE start powershell.exe with an encoded command on a finance workstation. Outbound connection to ${ATTACKER_IP}:443.`);
  const beacon = await alert('Periodic beacon to a newly registered domain from the Accounting VLAN',
    'Proxy logs show a 60-second beacon pattern over 6 hours. Destination category: newly registered.');
  const inc = await soar.api<pyfsr.Incident>('POST', '/api/3/incidents', {
    name: 'Credential phishing campaign against finance approvers',
    description: 'Three finance approvers reported the same invoice lure. Two clicked; one entered credentials on the lure page.',
  });
  track('incidents', String(inc.uuid), 'Credential phishing campaign against finance approvers');

  // The scratch collection's settings are its Configuration steps' variables; the dashboard carries the widget.
  const dash = await soar.api<pyfsr.Dashboard>('POST', '/api/3/dashboard', {
    displayName: DASHBOARD, type: 'rows', templateType: 'dashboard', isDefault: false, hidden: false,
    config: {
      wid: randomUUID(), metadata: { customTemplateTitle: DASHBOARD },
      rows: [{
        wid: randomUUID(),
        columns: [{ style: 'col-lg-12', widgets: [{ type: WIDGET_TYPE, config: {
          wid: randomUUID(), collection: { uuid: coll.uuid, name: COLLECTION }, panels: PANELS,
        } }] }],
      }],
    },
  });
  // No label: dashboards keep their name in displayName, and the kit's record handler matches a label against `name`,
  // so a labelled dashboard is never "ours" and teardown would leave it (and the next run would open the stale one).
  track('dashboard', String(dash.uuid));

  // Runs the seed starts through the widget's own run route (the body the Actions panel posts): a plain action, a run on
  // each scratch record, and the containment run that stops at its Manual Input step.
  const run = (uuid: string, body: Record<string, unknown>) => soar.api('POST', `/api/triggers/1/notrigger/${uuid}`, body);
  await run(String(block.uuid), { attacker_ip: ATTACKER_IP, severity: 'High', block_for: '24 hours' });
  await run(String(block.uuid), { attacker_ip: ATTACKER_IP, severity: 'High', block_for: '24 hours', records: [{ '@id': `/api/3/alerts/${triage}` }], __resource: 'alerts', singleRecordExecution: true });
  await run(String(block.uuid), { attacker_ip: ATTACKER_IP, severity: 'Medium', block_for: '1 hour', records: [{ '@id': `/api/3/alerts/${beacon}` }], __resource: 'alerts', singleRecordExecution: true });
  await run(String(assign.uuid), { owner: `/api/3/people/${people[0]!.uuid}`, priority: 'P2 - High', records: [{ '@id': `/api/3/incidents/${inc.uuid}` }], __resource: 'incidents', singleRecordExecution: true });
  // Left pending at its Manual Input step (the Inputs picture); the records panel reads finished runs' inputs.
  await run(String(contain.uuid), { host_ip: HOST_IP });
  await awaitListed(soar, `/api/3/workflows?collection=${encodeURIComponent(collIri)}&$limit=500`, 3);

  return {
    collection: { uuid: String(coll.uuid), name: COLLECTION },
    playbooks: { block: String(block.uuid), assign: String(assign.uuid), contain: String(contain.uuid) },
    alerts: { triage, beacon },
    incident: String(inc.uuid),
    owner: people[0]!.label,
    dashboard: String(dash.uuid),
  };
}

