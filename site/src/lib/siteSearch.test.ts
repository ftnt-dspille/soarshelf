import { expect, it } from 'vitest';
import { createSiteSearch } from './siteSearch';
import type { SearchData } from './types';

const data: SearchData = {
  items: [
    ['entra', 'connector', 'Microsoft Entra ID v2', 'Manage users and groups', null],
    ['fgt', 'connector', 'Fortinet FortiGate v2', 'Manage firewalls', null],
    ['respond', 'playbook', 'Compromised user response', 'Revoke sessions after approval', null]
  ],
  actions: [
    [0, 'revoke_user_sessions', 'Revoke User Sessions', 'Invalidates all refresh tokens.'],
    [0, 'disable_user', 'Disable User', 'Blocks sign-in. Existing sessions are not revoked.'],
    [1, 'block_ip', 'Block IP Address', 'Adds an address to a block policy.']
  ],
  playbooks: [[2, '0:1', 'Contain: revoke sessions']]
};
const search = createSiteSearch(data);
const ids = (q: string) => search(q).map((g) => g.id);

it('finds a connector by what it can do, best match first', () => {
  const [actions] = search('revoke sessions');
  expect(actions.id).toBe('actions');
  expect(actions.hits.map((h) => h.title)).toEqual(['Revoke User Sessions', 'Disable User']);
  expect(actions.hits[0].href).toBe('/items/entra#action/revoke_user_sessions');
});

it('does not take a playbook title for a product name', () => {
  expect(ids('revoke sessions')[0]).toBe('actions');
  expect(ids('compromised user')[0]).not.toBe('actions');
});

it('puts the product first when its name is what was typed', () => {
  expect(ids('entra')[0]).toBe('items');
  expect(ids('gate')[0]).toBe('items');
  expect(ids('block ip')[0]).toBe('actions');
});

it('narrows an action by product, and forgives a typo', () => {
  expect(search('block ip fortigate')[0].hits[0].href).toBe('/items/fgt#action/block_ip');
  expect(search('revke sessions')[0].hits[0].title).toBe('Revoke User Sessions');
});

it('links a playbook to its graph, and answers nothing for nothing', () => {
  expect(search('contain').find((g) => g.id === 'playbooks')?.hits[0].href).toBe('/items/respond#playbooks/0:1');
  expect(search('  ')).toEqual([]);
  expect(search('zzzz')).toEqual([]);
});
