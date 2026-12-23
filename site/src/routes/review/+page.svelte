<script lang="ts">
  import { onMount } from 'svelte';
  import { page } from '$app/state';
  import { SITE } from '#lib/config';
  import { formatDate } from '#lib/format';
  import { ApiError, decideReview, getReviewChanges, listReviews, loginUrl, type FileChange, type Review } from '#lib/api';
  import { session } from '#lib/session.svelte';
  import CheckList from '#lib/components/CheckList.svelte';
  import ChevronRight from '@lucide/svelte/icons/chevron-right';
  import Inbox from '@lucide/svelte/icons/inbox';
  import LogIn from '@lucide/svelte/icons/log-in';

  let items = $state<Review[] | null>(null);
  let error = $state<ApiError | null>(null);
  let open = $state<string | null>(null);
  let files = $state<Record<string, FileChange[]>>({});
  let note = $state('');
  let busy = $state(false);
  let failed = $state<string | null>(null);
  let done = $state<string | null>(null);

  const asError = (e: unknown) => (e instanceof ApiError ? e : new ApiError(0, 'Something went wrong. Try again.'));

  onMount(async () => {
    if (!(await session.load())) return;
    try {
      items = await listReviews();
      if (items.length === 1) toggle(items[0].id);
    } catch (e) {
      error = asError(e);
    }
  });

  async function toggle(id: string) {
    open = open === id ? null : id;
    note = '';
    failed = null;
    if (open !== id || files[id]) return;
    try {
      files[id] = (await getReviewChanges(id)).files;
    } catch (e) {
      failed = `The changed files could not be loaded: ${asError(e).message}`;
    }
  }

  async function decide(r: Review, action: 'approve' | 'reject') {
    failed = null;
    if (action === 'reject' && !note.trim()) {
      failed = 'Say why, so the uploader can fix it.';
      return;
    }
    busy = true;
    try {
      await decideReview(r.id, action, note);
      items = (items ?? []).filter((x) => x.id !== r.id);
      done = action === 'approve' ? `${r.title} is being published. It is on the site in about three minutes.` : `${r.title} was rejected. ${r.login} sees your reason.`;
      open = null;
      note = '';
    } catch (e) {
      failed = asError(e).message;
    } finally {
      busy = false;
    }
  }

  const tone = (line: string) =>
    line.startsWith('+') ? 'bg-ok-soft text-ok' : line.startsWith('-') ? 'bg-block-soft text-block' : line.startsWith('@@') ? 'text-faint' : 'text-muted';
</script>

<svelte:head>
  <title>Review uploads · {SITE.name}</title>
  <meta name="robots" content="noindex" />
</svelte:head>

<div class="mx-auto max-w-5xl px-4 pt-12 sm:px-6">
  <h1 class="text-3xl font-semibold tracking-tight">Review uploads</h1>
  <p class="mt-1 text-muted">Uploads that wait for a maintainer. Nothing here is on the site until you approve it.</p>

  {#if done}<p class="mt-6 rounded-lg bg-ok-soft px-4 py-3 text-sm text-ok" role="status">{done}</p>{/if}

  <div class="mt-8">
    {#if !session.loaded || (session.me && !items && !error)}
      <div class="h-[72px] animate-pulse rounded-xl border border-line bg-surface" aria-busy="true"></div>
    {:else if !session.me}
      <div class="rounded-2xl border border-line bg-surface p-8 text-center">
        <p class="font-medium">Sign in to review uploads</p>
        <a href={loginUrl(page.url.pathname)} data-sveltekit-reload class="mt-4 inline-flex items-center gap-2 rounded-lg bg-fg px-4 py-2 text-sm font-medium text-bg hover:opacity-85"><LogIn size={15} aria-hidden="true" />Sign in with GitHub</a>
      </div>
    {:else if error}
      <p class="rounded-lg bg-block-soft px-4 py-3 text-sm text-block" role="alert">{error.status === 404 ? 'Only maintainers can review uploads.' : error.message}</p>
    {:else if items && !items.length}
      <div class="rounded-2xl border border-dashed border-line p-10 text-center">
        <Inbox size={28} class="mx-auto text-faint" aria-hidden="true" />
        <p class="mt-3 font-medium">Nothing is waiting</p>
      </div>
    {:else if items}
      <ul class="space-y-4">
        {#each items as r (r.id)}
          <li class="rounded-2xl border border-line bg-surface">
            <button type="button" onclick={() => toggle(r.id)} aria-expanded={open === r.id} aria-controls="review-{r.id}" class="flex w-full items-start gap-3 px-5 py-4 text-left">
              <ChevronRight size={16} class="mt-1 shrink-0 text-faint transition {open === r.id ? 'rotate-90' : ''}" aria-hidden="true" />
              <span class="min-w-0 flex-1">
                <span class="block font-medium">{r.title}{#if r.version}<span class="ml-2 text-sm font-normal text-faint">{r.version}</span>{/if}</span>
                <span class="mt-0.5 block text-sm text-muted">{r.summary}</span>
                <span class="mt-1 block text-xs text-faint">{r.login} · <span class="font-mono">{r.filename}</span> · {formatDate(r.createdAt)}</span>
              </span>
            </button>

            {#if open === r.id}
              <div id="review-{r.id}" class="border-t border-line px-5 py-5">
                {#if r.reasons.length}
                  <h2 class="text-sm font-semibold">Why it waits for you</h2>
                  <ul class="mt-2 list-disc space-y-0.5 pl-5 text-sm text-muted">{#each r.reasons as x, i (i)}<li>{x}</li>{/each}</ul>
                {/if}
                {#if r.changes}
                  <h2 class="mt-6 text-sm font-semibold">What the uploader says changed</h2>
                  <p class="mt-2 text-sm whitespace-pre-line text-muted">{r.changes}</p>
                {/if}

                <h2 class="mt-6 text-sm font-semibold">{files[r.id] ? `Files (${files[r.id].length})` : 'Files'}</h2>
                {#if files[r.id]}
                  <ul class="mt-2 divide-y divide-line overflow-hidden rounded-xl border border-line">
                    {#each files[r.id] as f (f.path)}
                      <li>
                        <details>
                          <summary class="flex cursor-pointer flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5 text-sm hover:bg-surface-2">
                            <span class="min-w-0 flex-1 font-mono text-xs break-all">{f.path}</span>
                            <span class="text-xs text-faint">{f.status}</span>
                            {#if f.diff !== null}<span class="text-xs text-ok">+{f.added}</span><span class="text-xs text-block">-{f.removed}</span>{/if}
                          </summary>
                          {#if f.note}<p class="px-4 pb-3 text-xs text-faint">{f.note}</p>{/if}
                          {#if f.diff}
                            <pre class="max-h-[32rem] overflow-auto border-t border-line bg-bg py-2 font-mono text-xs leading-5">{#each f.diff.split('\n') as line, i (i)}<span class="block px-4 {tone(line)}">{line || ' '}</span>{/each}</pre>
                          {/if}
                        </details>
                      </li>
                    {/each}
                  </ul>
                {:else if !failed}
                  <div class="mt-2 h-10 animate-pulse rounded-xl bg-surface-2" aria-busy="true"></div>
                {/if}

                {#if r.checks.length}
                  <h2 class="mt-6 mb-3 text-sm font-semibold">Check report</h2>
                  <CheckList checks={r.checks} />
                {/if}

                <label for="note-{r.id}" class="mt-6 block text-sm font-semibold">Note to the uploader</label>
                <p class="text-xs text-faint">Needed when you reject.</p>
                <textarea id="note-{r.id}" bind:value={note} rows="3" maxlength="500" class="mt-2 w-full rounded-lg border border-line bg-bg px-3 py-2 text-sm"></textarea>
                {#if failed}<p class="mt-2 text-sm text-block" role="alert">{failed}</p>{/if}
                <div class="mt-3 flex flex-wrap gap-2">
                  <button type="button" disabled={busy} onclick={() => decide(r, 'approve')} class="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-accent-fg hover:bg-accent-hover disabled:opacity-60">Approve and publish</button>
                  <button type="button" disabled={busy} onclick={() => decide(r, 'reject')} class="rounded-lg border border-line px-4 py-2 text-sm font-medium hover:bg-surface-2 disabled:opacity-60">Reject</button>
                </div>
              </div>
            {/if}
          </li>
        {/each}
      </ul>
    {/if}
  </div>
</div>
