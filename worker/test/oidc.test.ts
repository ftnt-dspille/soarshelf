import { describe, expect, it, beforeAll } from 'vitest';
import { looksLikeJwt, verifyOidc } from '../src/oidc';

const REPO = 'owner/soarshelf';
let priv: CryptoKey;
let pubJwk: JsonWebKey;
let other: CryptoKey;

const enc = (o: unknown) => btoa(JSON.stringify(o)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const b64u = (b: ArrayBuffer) => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');

async function jwt(claims: Record<string, unknown>, key = priv, kid = 'k1') {
  const h = enc({ alg: 'RS256', kid, typ: 'JWT' });
  const p = enc(claims);
  const sig = await crypto.subtle.sign('RSASSA-PKCS1-v1_5', key, new TextEncoder().encode(`${h}.${p}`));
  return `${h}.${p}.${b64u(sig)}`;
}

const now = Date.UTC(2026, 0, 1);
const good = () => ({
  iss: 'https://token.actions.githubusercontent.com',
  aud: 'soarshelf',
  exp: now / 1000 + 300,
  repository: 'someone/widget-x',
  repository_id: '42',
  ref: 'refs/tags/v1.0.8',
  sha: 'abc',
  actor: 'someone',
  actor_id: '18267818',
  job_workflow_ref: `${REPO}/.github/workflows/release-widget.yml@refs/heads/main`
});
const fetcher = (async () => new Response(JSON.stringify({ keys: [{ ...pubJwk, kid: 'k1' }] }))) as unknown as typeof fetch;

beforeAll(async () => {
  const gen = () => crypto.subtle.generateKey(
    { name: 'RSASSA-PKCS1-v1_5', modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: 'SHA-256' },
    true, ['sign', 'verify']) as Promise<CryptoKeyPair>;
  const kp = await gen();
  priv = kp.privateKey;
  pubJwk = await crypto.subtle.exportKey('jwk', kp.publicKey) as JsonWebKey;
  other = (await gen()).privateKey;
});

describe('GitHub OIDC trusted publishing', () => {
  it('accepts a token from soarshelf\'s release workflow on a version tag', async () => {
    const c = await verifyOidc(await jwt(good()), REPO, now, fetcher);
    expect(c.actor).toBe('someone');
    expect(c.repository).toBe('someone/widget-x');
  });

  const refuse = async (patch: Record<string, unknown>, msg: RegExp, key?: CryptoKey) =>
    expect(verifyOidc(await jwt({ ...good(), ...patch }, key), REPO, now, fetcher)).rejects.toThrow(msg);

  it('refuses a token signed by another key', () => refuse({}, /signature/, other));
  it('accepts a token from the connector release workflow', async () => {
    const c = await verifyOidc(await jwt({ ...good(), job_workflow_ref: `${REPO}/.github/workflows/release-connector.yml@refs/heads/main` }), REPO, now, fetcher);
    expect(c.actor).toBe('someone');
  });
  it('refuses another issuer', () => refuse({ iss: 'https://evil.example' }, /not from GitHub Actions/));
  it('refuses another audience', () => refuse({ aud: 'pypi' }, /audience/));
  it('refuses an expired token', () => refuse({ exp: now / 1000 - 1 }, /expired/));
  it('refuses a branch push', () => refuse({ ref: 'refs/heads/main' }, /version tag/));
  it('refuses any other workflow', () =>
    refuse({ job_workflow_ref: 'someone/widget-x/.github/workflows/release.yml@refs/tags/v1.0.8' }, /release workflow/));
  it('refuses the release workflow from a fork of soarshelf', () =>
    refuse({ job_workflow_ref: 'evil/soarshelf/.github/workflows/release-widget.yml@refs/heads/main' }, /release workflow/));
  it('tells a CLI token from a JWT', () => {
    expect(looksLikeJwt('sst_abcdef')).toBe(false);
    expect(looksLikeJwt('a.b.c')).toBe(true);
  });
});
