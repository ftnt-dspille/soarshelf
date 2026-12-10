import type { Env } from './env';

/** Null when the token is good, otherwise the message to show. An expired or
 * reused token is the common case (the form sat open too long), so it gets
 * its own wording instead of reading like a bot verdict. */
export async function verifyTurnstile(env: Env, token: string, ip: string | null): Promise<string | null> {
  const body = new FormData();
  body.set('secret', env.TURNSTILE_SECRET);
  body.set('response', token);
  if (ip) body.set('remoteip', ip);
  const res = await fetch('https://challenges.cloudflare.com/turnstile/v0/siteverify', { method: 'POST', body });
  const out = res.ok ? ((await res.json()) as { success?: boolean; 'error-codes'?: string[] }) : {};
  if (out.success === true) return null;
  if (out['error-codes']?.includes('timeout-or-duplicate'))
    return 'The bot check expired. Run it again and resubmit.';
  return 'Bot check failed. Reload the page and try again.';
}
