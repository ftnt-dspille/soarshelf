<script lang="ts">
  import { onMount } from 'svelte';
  import { page } from '$app/state';
  import { PUBLIC_TURNSTILE_SITE_KEY } from '$app/env/public';
  import { SITE } from '#lib/config';
  import { ApiError, approveCliDevice, denyCliDevice, getCliDevice, listCliTokens, loginUrl, revokeCliToken, type CliDevice, type CliToken } from '#lib/api';
  import { session } from '#lib/session.svelte';

  // Only a plain code (letters, digits, dash) from the URL is ever sent to the API.
  const rawCode = $derived(page.url.searchParams.get('code') ?? '');
  const code = $derived(rawCode.toUpperCase().replace(/[^A-Z0-9]/g, '').replace(/^(.{4})(.{4})$/, '$1-$2'));

  let device = $state<CliDevice | null>(null);
  let tokens = $state<CliToken[]>([]);
  let typed = $state('');
  let error = $state<ApiError | null>(null);
  let outcome = $state<'approved' | 'denied' | null>(null);
  let busy = $state(false);

  let turnstileEl = $state<HTMLElement>();
  let turnstileToken = $state<string | null>(null);
  let turnstileFailed = $state(false);
  const TEST_SITE_KEY = '1x00000000000000000000AA';

  // Bot check on the approve page only. The CLI itself never sees Turnstile.
  $effect(() => {
    if (!turnstileEl || !device || outcome) return;
    const el = turnstileEl;
    let widget: string | undefined;
    const w = window as unknown as { turnstile?: Turnstile };
    const render = () => {
      if (!w.turnstile) return;
      widget = w.turnstile.render(el, {
        sitekey: PUBLIC_TURNSTILE_SITE_KEY || TEST_SITE_KEY,
        callback: (t: string) => (turnstileToken = t),
        'expired-callback': () => (turnstileToken = null),
        'error-callback': () => {
          turnstileFailed = true;
          turnstileToken = null;
        }
      });
    };
    if (w.turnstile) render();
    else {
      const id = 'cf-turnstile-script';
      let s = document.getElementById(id) as HTMLScriptElement | null;
      if (!s) {
        s = document.createElement('script');
        s.id = id;
        s.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
        s.async = true;
        s.onerror = () => (turnstileFailed = true);
        document.head.appendChild(s);
      }
      s.addEventListener('load', render, { once: true });
    }
    return () => {
      if (widget && w.turnstile) w.turnstile.remove(widget);
    };
  });

  interface Turnstile {
    render(el: HTMLElement, opts: Record<string, unknown>): string;
    remove(id: string): void;
  }

  async function refreshTokens() {
    try {
      tokens = await listCliTokens();
    } catch {
      tokens = [];
    }
  }

  onMount(async () => {
    const me = await session.load();
    if (!me) {
      // Straight into GitHub, and back here with the code still in the URL.
      window.location.href = loginUrl(`/cli${code ? `?code=${code}` : ''}`);
      return;
    }
    if (code) {
      try {
        device = await getCliDevice(code);
      } catch (e) {
        error = e instanceof ApiError ? e : new ApiError(0, 'Could not load this code.');
      }
    }
    await refreshTokens();
  });

  function enterCode(e: Event) {
    e.preventDefault();
    const c = typed.toUpperCase().replace(/[^A-Z0-9]/g, '');
    if (c.length === 8) window.location.href = `/cli?code=${c.slice(0, 4)}-${c.slice(4)}`;
    else error = new ApiError(400, 'Codes have 8 letters or digits, as in ABCD-EFGH.');
  }

  async function approve() {
    if (!device) return;
    if (!turnstileToken) {
      error = new ApiError(400, turnstileFailed ? 'The bot check couldn’t load. Disable content blockers and reload.' : 'Please complete the bot check first.');
      return;
    }
    busy = true;
    error = null;
    try {
      await approveCliDevice(device.userCode, turnstileToken);
      outcome = 'approved';
      await refreshTokens();
    } catch (e) {
      error = e instanceof ApiError ? e : new ApiError(0, 'Something went wrong. Try again.');
      turnstileToken = null;
    } finally {
      busy = false;
    }
  }

  async function deny() {
    if (!device) return;
    busy = true;
    try {
      await denyCliDevice(device.userCode);
      outcome = 'denied';
    } catch (e) {
      error = e instanceof ApiError ? e : new ApiError(0, 'Something went wrong. Try again.');
    } finally {
      busy = false;
    }
  }

  async function revoke(id: string) {
    try {
      await revokeCliToken(id);
      await refreshTokens();
    } catch (e) {
      error = e instanceof ApiError ? e : new ApiError(0, 'Could not revoke that token.');
    }
  }

  const when = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' }) : 'never');
  const live = (t: CliToken) => !t.revokedAt && Date.parse(t.expiresAt) > Date.now();
</script>

<svelte:head>
  <title>Sign in the CLI · {SITE.name}</title>
</svelte:head>

<div class="mx-auto w-full max-w-2xl space-y-10 px-4 py-10">
  <header class="space-y-2">
    <h1 class="text-3xl font-semibold tracking-tight">Sign in the CLI</h1>
    <p class="text-muted">Approve a <code>soarshelf login</code> from your terminal. The CLI can then upload on your behalf until you revoke it below.</p>
  </header>

  {#if error}
    <p role="alert" class="rounded-lg border border-line bg-surface p-3 text-sm text-block">{error.message}</p>
  {/if}

  {#if outcome === 'approved'}
    <p class="rounded-lg border border-line bg-surface p-4">Approved. You can return to your terminal.</p>
  {:else if outcome === 'denied'}
    <p class="rounded-lg border border-line bg-surface p-4">Denied. The CLI will stop waiting.</p>
  {:else if device}
    <section class="space-y-4 rounded-xl border border-line bg-surface p-5">
      <dl class="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-2 text-sm">
        <dt class="text-muted">Code</dt><dd class="font-mono text-base">{device.userCode}</dd>
        <dt class="text-muted">Client</dt><dd>{device.client}</dd>
        <dt class="text-muted">Scope</dt><dd>Upload submissions as @{session.me?.login}</dd>
      </dl>
      <p class="text-sm text-muted">Only approve if you ran <code>soarshelf login</code> yourself and the code matches your terminal.</p>
      <div bind:this={turnstileEl}></div>
      <div class="flex gap-3">
        <button type="button" onclick={approve} disabled={busy} class="rounded-lg bg-accent px-5 py-2.5 text-sm font-medium text-accent-fg hover:bg-accent-hover disabled:opacity-70">Approve</button>
        <button type="button" onclick={deny} disabled={busy} class="rounded-lg border border-line px-5 py-2.5 text-sm font-medium hover:bg-surface-2 disabled:opacity-70">Deny</button>
      </div>
    </section>
  {:else}
    <form onsubmit={enterCode} class="flex gap-3">
      <input bind:value={typed} aria-label="Code from your terminal" placeholder="ABCD-EFGH" autocomplete="off" class="flex-1 rounded-lg border border-line bg-surface px-3 py-2 font-mono" />
      <button type="submit" class="rounded-lg bg-accent px-5 py-2.5 text-sm font-medium text-accent-fg hover:bg-accent-hover">Continue</button>
    </form>
  {/if}

  <section class="space-y-3">
    <h2 class="text-lg font-semibold">Your CLI tokens</h2>
    {#if tokens.length === 0}
      <p class="text-sm text-muted">No tokens yet.</p>
    {:else}
      <ul class="divide-y divide-line rounded-xl border border-line">
        {#each tokens as t (t.id)}
          <li class="flex items-center justify-between gap-4 p-4 text-sm">
            <div>
              <div class="font-medium">{t.client} <span class="text-muted">· {live(t) ? 'active' : t.revokedAt ? 'revoked' : 'expired'}</span></div>
              <div class="text-muted">Created {when(t.createdAt)} · expires {when(t.expiresAt)} · last used {when(t.lastUsedAt)}</div>
            </div>
            {#if live(t)}
              <button type="button" onclick={() => revoke(t.id)} class="rounded-lg border border-line px-3 py-1.5 hover:bg-surface-2">Revoke</button>
            {/if}
          </li>
        {/each}
      </ul>
    {/if}
  </section>
</div>
