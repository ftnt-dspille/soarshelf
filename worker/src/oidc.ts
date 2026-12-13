// Trusted publishing from GitHub Actions (like PyPI's): a release workflow sends the OIDC token GitHub
// minted for that run instead of a stored secret. We check GitHub's signature, that the token was made
// for soarshelf, that the run is soarshelf's own reusable release workflow started by a version tag, and
// act as the GitHub account that pushed the tag (`actor`). The item and source-repository match is
// checked at intake, where the item's meta.yaml is (submission.py).
import type { Env, Session } from './env';
import { HttpError } from './http';
import { trustOf } from './trust';

export const OIDC_ISSUER = 'https://token.actions.githubusercontent.com';
export const OIDC_AUDIENCE = 'soarshelf';
/** The only workflows allowed to publish this way. */
export const RELEASE_WORKFLOWS = ['.github/workflows/release-widget.yml', '.github/workflows/release-connector.yml', '.github/workflows/release-playbook.yml'];

export interface Publisher {
  repository: string;
  repositoryId: string;
  ref: string;
  sha: string;
  workflow: string;
}

export interface OidcClaims {
  iss: string;
  aud: string | string[];
  exp: number;
  nbf?: number;
  iat?: number;
  repository: string;
  repository_id: string;
  ref: string;
  ref_type?: string;
  sha: string;
  actor: string;
  actor_id: string;
  job_workflow_ref: string;
}

export const looksLikeJwt = (t: string) => /^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(t);

const b64url = (s: string) => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (s.length % 4)) % 4)), (c) => c.charCodeAt(0));

type Jwks = { keys: (JsonWebKey & { kid?: string })[] };
let jwksCache: { at: number; keys: Jwks } | null = null;

async function jwks(fetcher: typeof fetch): Promise<Jwks> {
  if (jwksCache && Date.now() - jwksCache.at < 3600_000) return jwksCache.keys;
  const r = await fetcher(`${OIDC_ISSUER}/.well-known/jwks`);
  if (!r.ok) throw new HttpError(503, 'Could not reach GitHub to check the release token');
  jwksCache = { at: Date.now(), keys: (await r.json()) as Jwks };
  return jwksCache.keys;
}

/** Verify a GitHub Actions OIDC token. Throws 401 with the reason when it is not acceptable. */
export async function verifyOidc(token: string, repo: string, now = Date.now(), fetcher: typeof fetch = fetch): Promise<OidcClaims> {
  const [h, p, sig] = token.split('.');
  let header: { alg?: string; kid?: string };
  let claims: OidcClaims;
  try {
    header = JSON.parse(new TextDecoder().decode(b64url(h)));
    claims = JSON.parse(new TextDecoder().decode(b64url(p)));
  } catch {
    throw new HttpError(401, 'Invalid release token');
  }
  if (header.alg !== 'RS256' || !header.kid) throw new HttpError(401, 'Invalid release token');
  const jwk = (await jwks(fetcher)).keys.find((k) => k.kid === header.kid);
  if (!jwk) throw new HttpError(401, 'Release token signed by an unknown key');
  const key = await crypto.subtle.importKey('jwk', jwk, { name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-256' }, false, ['verify']);
  const ok = await crypto.subtle.verify('RSASSA-PKCS1-v1_5', key, b64url(sig), new TextEncoder().encode(`${h}.${p}`));
  if (!ok) throw new HttpError(401, 'Release token signature does not match');

  const sec = now / 1000;
  if (claims.iss !== OIDC_ISSUER) throw new HttpError(401, 'Release token is not from GitHub Actions');
  const aud = Array.isArray(claims.aud) ? claims.aud : [claims.aud];
  if (!aud.includes(OIDC_AUDIENCE)) throw new HttpError(401, `Release token must be requested for audience "${OIDC_AUDIENCE}"`);
  if (!(claims.exp > sec) || (claims.nbf !== undefined && claims.nbf > sec + 60)) throw new HttpError(401, 'Release token expired');
  if (!claims.ref?.startsWith('refs/tags/v')) throw new HttpError(403, 'Releases publish from a version tag (refs/tags/v...)');
  const wf = claims.job_workflow_ref ?? '';
  const ours = RELEASE_WORKFLOWS.some((w) => wf.startsWith(`${repo}/${w}@`));
  if (!ours) throw new HttpError(403, "Only soarshelf's release workflow can publish with a GitHub token");
  if (!/^\d+$/.test(String(claims.actor_id ?? '')) || !claims.actor) throw new HttpError(401, 'Release token has no actor');
  return claims;
}

/** A session for the account that pushed the tag. Only trusted or maintainer accounts publish this way;
 * everyone else uses `soarshelf login`. */
export async function oidcSession(token: string, env: Env): Promise<{ session: Session; publisher: Publisher }> {
  const c = await verifyOidc(token, env.REPO);
  const session: Session = {
    id: Number(c.actor_id),
    login: c.actor,
    avatar: '',
    created: '1970-01-01T00:00:00Z',
    exp: c.exp
  };
  const trust = await trustOf(env, session);
  if (trust !== 'trusted' && trust !== 'maintainer')
    throw new HttpError(403, `${c.actor} is not a trusted soarshelf publisher; upload with soarshelf login instead`);
  // Submissions reference users; a publisher who never signed in on the site gets a row (login only).
  await env.DB.prepare(
    `INSERT INTO users (github_id, login, avatar_url, account_created_at, first_seen) VALUES (?1, ?2, '', ?3, ?3)
     ON CONFLICT (github_id) DO UPDATE SET login = ?2`
  )
    .bind(session.id, session.login, new Date().toISOString())
    .run();
  return {
    session,
    publisher: { repository: c.repository, repositoryId: String(c.repository_id), ref: c.ref, sha: c.sha, workflow: c.job_workflow_ref }
  };
}
