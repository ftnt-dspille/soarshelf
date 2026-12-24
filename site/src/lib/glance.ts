// What an item page can say at a glance, read from the item's own data: which actions do what,
// what a playbook asks for and how it ends, and the setup in a few lines.
import dagre from 'dagre';
import type { ConnectorOperation, ItemDetail, NodeFamily, SetupStep } from './types';

export interface FlowNode {
  id: string;
  name: string;
  label: string;
  family: NodeFamily;
  operationTitle?: string;
  connector?: string;
  args?: Record<string, unknown>;
}
export interface FlowEdge {
  source: string;
  target: string;
  label: string | null;
}

/** Groups of connector actions, by the first word of the action's name. The rest is "Change". */
const GROUPS: [string, NodeFamily, string][] = [
  ['Look up', 'record', 'get list search find fetch query retrieve check validate scan download health lookup read count view describe show export poll'],
  ['Contain', 'connector', 'isolate block disable deactivate revoke quarantine terminate stop suspend lock ban kill contain reject deny'],
  ['Recover', 'end', 'restore unblock enable activate unquarantine reset release unisolate unmute unlock unban resume rejoin deisolate'],
  ['Change', 'reference', ''],
  ['Run', 'code', 'execute run send start schedule generic http submit trigger ingest invoke call test json make'],
  ['Remove', 'decision', 'delete remove purge clear unassign detach']
];

export interface ActionGroup {
  name: string;
  family: NodeFamily;
  actions: ConnectorOperation[];
}

const HELPER = /_options$/;
/** Actions that only fill a dropdown of another action (the pipeline's search skips them by the same rule). */
export const isHelper = (op: ConnectorOperation) => HELPER.test(op.operation);

export function actionGroups(ops: ConnectorOperation[]): ActionGroup[] {
  const out = GROUPS.map(([name, family]) => ({ name, family, actions: [] as ConnectorOperation[] }));
  for (const op of ops) {
    const verb = (op.title || op.operation).toLowerCase().split(/[^a-z]+/).find(Boolean) ?? '';
    const i = GROUPS.findIndex(([, , words]) => words.split(' ').includes(verb));
    out[i < 0 ? 3 : i].actions.push(op);
  }
  return out.filter((g) => g.actions.length);
}

/** The fields a person fills in to start the playbook. */
export function startFields(nodes: FlowNode[]): string[] {
  const vars = nodes.find((n) => n.family === 'trigger')?.args?.inputVariables;
  if (!Array.isArray(vars)) return [];
  return vars.map((v) => String(v?.label || v?.name || '')).filter(Boolean);
}

/** What a "Set variable" step called `outcome` can hold: plain text, or the words an inline if picks from. */
export function outcomes(node: FlowNode): string[] {
  const o = node.args?.outcome;
  if (typeof o !== 'string' || !o.trim()) return [];
  const words = o.includes('{{') ? [...o.matchAll(/(?:\{\{|\belse)\s*'([\w -]+)'/g)].map((m) => m[1]) : o.length <= 40 && !o.includes('{%') ? [o] : [];
  return words.map((w) => w.replaceAll('_', ' '));
}

/** The steps worth drawing: variables and no-op joints go, and their lines are joined up. Outcomes stay. */
export function mainSteps<N extends FlowNode>(nodes: N[], edges: FlowEdge[]): { nodes: N[]; edges: FlowEdge[] } {
  const keep = new Map(nodes.map((n) => [n.id, n]));
  let lines = edges.filter((e) => keep.has(e.source) && keep.has(e.target) && e.source !== e.target);
  for (const n of nodes) {
    if (n.family !== 'utility' && !(n.connector === 'cyops_utilities' && /no operation/i.test(n.operationTitle ?? ''))) continue;
    if (outcomes(n).length) continue;
    const into = lines.filter((e) => e.target === n.id);
    const from = lines.filter((e) => e.source === n.id);
    // A joint of many lines would become a web of them.
    if (into.length > 1 && from.length > 1) continue;
    lines = lines.filter((e) => e.source !== n.id && e.target !== n.id);
    for (const a of into)
      for (const b of from)
        if (a.source !== b.target && !lines.some((e) => e.source === a.source && e.target === b.target))
          lines.push({ source: a.source, target: b.target, label: a.label ?? b.label });
    keep.delete(n.id);
  }
  return { nodes: [...keep.values()], edges: lines };
}

export interface FlowPicture<N> {
  width: number;
  height: number;
  nodes: (N & { x: number; y: number })[];
  edges: { d: string }[];
}

/** Left to right, each step a dot. With names there is room for them below the dot. */
export function flowPicture<N extends FlowNode>(nodes: N[], edges: FlowEdge[], names = true): FlowPicture<N> {
  const g = new dagre.graphlib.Graph();
  g.setGraph({ rankdir: 'LR', nodesep: names ? 14 : 10, ranksep: names ? 24 : 14, marginx: 4, marginy: 4 });
  g.setDefaultEdgeLabel(() => ({}));
  for (const n of nodes) g.setNode(n.id, names ? { width: 104, height: 84 } : { width: 24, height: 24 });
  for (const e of edges) g.setEdge(e.source, e.target);
  dagre.layout(g);
  // The dot sits above the middle of the step's box; its name fills the rest.
  const gap = names ? 20 : 9;
  const at = (id: string) => ({ x: g.node(id).x, y: g.node(id).y - (names ? 20 : 0) });
  return {
    width: Math.ceil(g.graph().width ?? 0),
    height: Math.ceil(g.graph().height ?? 0),
    nodes: nodes.map((n) => ({ ...n, ...at(n.id) })),
    edges: edges.map((e) => {
      const a = at(e.source);
      const b = at(e.target);
      const side = b.x > a.x ? 1 : -1;
      const [x1, x2] = [a.x + gap * side, b.x - gap * side];
      const bend = Math.min(60, Math.abs(x2 - x1) / 2) * side;
      return { d: `M${x1} ${a.y}C${x1 + bend} ${a.y} ${x2 - bend} ${b.y} ${x2} ${b.y}` };
    })
  };
}

const MANY: Partial<Record<SetupStep['kind'], (n: number) => string>> = {
  'install-connector': (n) => `Install ${n} connectors`,
  'configure-connector': (n) => `Give ${n} connectors a default configuration`,
  'install-pack': (n) => `Install ${n} solution packs`,
  'custom-module': (n) => `Check ${n} modules`
};

/** The setup in a few lines: steps of the same kind become one. */
export function shortSetup(setup: SetupStep[]): string[] {
  const kinds = new Map<SetupStep['kind'], SetupStep[]>();
  const out: (string | SetupStep['kind'])[] = [];
  for (const s of setup) {
    if (s.kind === 'note') {
      // The page already says next to the download that this is community code.
      if (s.title !== "Know what you're installing") out.push(s.title);
    } else if (kinds.has(s.kind)) kinds.get(s.kind)!.push(s);
    else {
      kinds.set(s.kind, [s]);
      out.push(s.kind);
    }
  }
  return out.map((line) => {
    const same = kinds.get(line as SetupStep['kind']);
    if (!same) return line;
    return same.length === 1 ? same[0].title : (MANY[same[0].kind]?.(same.length) ?? same[0].title);
  });
}

export const words = (s: string) => s.split(/\s+/).filter(Boolean).length;

/** Every playbook of an item with the key the Playbooks tab opens it by. */
export function allPlaybooks(item: Pick<ItemDetail, 'collections'>) {
  return item.collections.flatMap((c, ci) => c.playbooks.map((p, pi) => ({ key: `${ci}:${pi}`, collection: c.name, playbook: p })));
}
