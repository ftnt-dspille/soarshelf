import { describe, expect, it } from 'vitest';
import { actionGroups, flowPicture, isHelper, mainSteps, outcomes, shortSetup, startFields, type FlowNode } from './glance';

const step = (id: string, family: FlowNode['family'], extra: Partial<FlowNode> = {}): FlowNode => ({ id, name: id, label: id, family, ...extra });
const line = (source: string, target: string, label: string | null = null) => ({ source, target, label });

describe('actions', () => {
  it('are grouped by what they do, unknown words under Change', () => {
    const groups = actionGroups(['List Users', 'Isolate User', 'Restore User', 'Attach Policy', 'Delete User', 'Execute Query'].map((title) => ({ operation: title, title })));
    expect(groups.map((g) => [g.name, g.actions.map((a) => a.title)])).toEqual([
      ['Look up', ['List Users']], ['Contain', ['Isolate User']], ['Recover', ['Restore User']],
      ['Change', ['Attach Policy']], ['Run', ['Execute Query']], ['Remove', ['Delete User']]
    ]);
  });
  it('leave out the ones that only fill a dropdown', () => {
    expect(['list_user_options', 'list_users'].map((operation) => isHelper({ operation, title: null }))).toEqual([true, false]);
  });
  it('fall back to the machine name', () => {
    expect(actionGroups([{ operation: 'get_user', title: null }])[0].name).toBe('Look up');
  });
});

describe('a playbook', () => {
  it('names its start fields', () => {
    expect(startFields([step('s', 'trigger', { args: { inputVariables: [{ name: 'ip', label: 'IP address' }, { name: 'note' }] } })])).toEqual(['IP address', 'note']);
    expect(startFields([step('s', 'trigger')])).toEqual([]);
  });
  it('names its outcomes', () => {
    const of = (outcome: unknown) => outcomes(step('o', 'utility', { args: { outcome } }));
    expect(of('not_found')).toEqual(['not found']);
    expect(of("{{ 'escalated' if vars.steps.Get.data.severity == 'High' else 'triaged' }}")).toEqual(['escalated', 'triaged']);
    expect(of('{{ vars.result }}')).toEqual([]);
    expect(of(undefined)).toEqual([]);
  });
  it('drops variable steps and joins their lines', () => {
    const g = mainSteps(
      [step('start', 'trigger'), step('vars', 'utility'), step('ask', 'decision'), step('done', 'utility', { args: { outcome: 'closed' } })],
      [line('start', 'vars'), line('vars', 'ask'), line('ask', 'done', 'yes')]
    );
    expect(g.nodes.map((n) => n.id)).toEqual(['start', 'ask', 'done']);
    expect(g.edges).toEqual([line('ask', 'done', 'yes'), line('start', 'ask')]);
  });
  it('is drawn left to right, loops included', () => {
    const p = flowPicture([step('a', 'trigger'), step('b', 'connector'), step('c', 'end')], [line('a', 'b'), line('b', 'c'), line('c', 'b')]);
    expect(p.nodes[0].x).toBeLessThan(p.nodes[1].x);
    expect(p.edges).toHaveLength(3);
    expect(p.edges.every((e) => !e.d.includes('NaN'))).toBe(true);
  });
});

it('setup steps of one kind become one line', () => {
  const s = (kind: Parameters<typeof shortSetup>[0][number]['kind'], title: string) => ({ kind, title, detail: '' });
  expect(shortSetup([
    s('note', "Know what you're installing"), s('install-connector', 'Install A'), s('configure-connector', 'Configure A'),
    s('install-connector', 'Install B'), s('import', 'Import the file'), s('note', 'Read the code steps')
  ])).toEqual(['Install 2 connectors', 'Configure A', 'Import the file', 'Read the code steps']);
});
