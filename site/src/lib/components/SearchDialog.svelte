<script lang="ts">
  import { goto } from '$app/navigation';
  import { TYPE_LABEL } from '#lib/format';
  import { searchBox } from '#lib/searchBox.svelte';
  import type { Group, GroupId, Hit } from '#lib/siteSearch';
  import Search from '@lucide/svelte/icons/search';
  import Zap from '@lucide/svelte/icons/zap';
  import Workflow from '@lucide/svelte/icons/workflow';
  import Package from '@lucide/svelte/icons/package';
  import X from '@lucide/svelte/icons/x';

  const EXAMPLES = ['block ip', 'revoke sessions', 'create ticket', 'isolate device'];
  const SHOWN: Record<GroupId, number> = { actions: 8, items: 4, playbooks: 4 };

  let dialog: HTMLDialogElement | undefined = $state();
  let input: HTMLInputElement | undefined = $state();
  let list: HTMLElement | undefined = $state();
  let find = $state.raw<((q: string) => Group[]) | null>(null);
  let failed = $state(false);
  let all = $state<GroupId | null>(null);
  let at = $state(0);

  async function load() {
    failed = false;
    try {
      find = await searchBox.index();
    } catch {
      failed = true;
    }
  }
  $effect(() => {
    if (!searchBox.open || !dialog || dialog.open) return;
    dialog.showModal();
    input?.focus();
    void load();
  });
  $effect(() => {
    void searchBox.q;
    all = null;
    at = 0;
  });

  const q = $derived(searchBox.q.trim());
  const groups = $derived(find && q ? find(q) : []);
  const shown = $derived(groups.map((g) => ({ ...g, total: g.hits.length, hits: all === g.id ? g.hits.slice(0, 100) : g.hits.slice(0, SHOWN[g.id]) })));
  const flat = $derived(shown.flatMap((g) => g.hits));

  const close = () => dialog?.close();
  function onKey(e: KeyboardEvent) {
    if (e.isComposing) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      if (!flat.length) return;
      e.preventDefault();
      at = (at + (e.key === 'ArrowDown' ? 1 : -1) + flat.length) % flat.length;
      requestAnimationFrame(() => list?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' }));
    } else if (e.key === 'Enter' && flat[at]) {
      e.preventDefault();
      const { href } = flat[at];
      close();
      void goto(href);
    }
  }
  /** The words that matched, for bold. */
  function parts(text: string): { t: string; hit: boolean }[] {
    const asked = q.toLowerCase().split(/\s+/);
    return text.split(/([\p{L}\p{N}]+)/u).filter(Boolean).map((t) => ({ t, hit: asked.some((w) => w && t.toLowerCase().startsWith(w)) }));
  }
</script>

{#snippet icon(g: GroupId, h: Hit)}
  {#if g !== 'playbooks' && h.item.icon}
    <img src={h.item.icon} alt="" width="28" height="28" class="size-7 shrink-0 rounded-md object-contain {h.item.type === 'connector' ? 'logo' : ''}" />
  {:else}
    <span class="grid size-7 shrink-0 place-items-center rounded-md bg-surface-2 text-muted">
      {#if g === 'actions'}<Zap size={15} aria-hidden="true" />{:else if h.item.type === 'playbook' || g === 'playbooks'}<Workflow size={15} aria-hidden="true" />{:else}<Package size={15} aria-hidden="true" />{/if}
    </span>
  {/if}
{/snippet}

<dialog
  bind:this={dialog}
  onclose={() => (searchBox.open = false)}
  onclick={(e) => e.target === dialog && close()}
  aria-label="Search the shelf"
  class="m-0 mx-auto h-dvh max-h-none w-full max-w-none bg-transparent p-0 text-fg backdrop:bg-black/50 sm:mt-[10vh] sm:h-auto sm:max-w-2xl"
>
  <div class="flex h-full flex-col overflow-hidden border-line bg-surface shadow-pop sm:h-auto sm:max-h-[75vh] sm:rounded-2xl sm:border">
    <div class="flex h-14 shrink-0 items-center gap-3 border-b border-line px-4">
      <Search size={19} class="shrink-0 text-faint" aria-hidden="true" />
      <input
        bind:this={input}
        bind:value={searchBox.q}
        onkeydown={onKey}
        type="text"
        role="combobox"
        aria-label="Search actions, connectors, widgets, packs and playbooks"
        aria-expanded={flat.length > 0}
        aria-controls="search-results"
        aria-activedescendant={flat[at] ? `hit-${flat[at].id}` : undefined}
        placeholder="What do you want to do?"
        autocomplete="off"
        enterkeyhint="go"
        class="h-full min-w-0 flex-1 bg-transparent text-base outline-none placeholder:text-faint"
      />
      <button type="button" onclick={close} class="grid size-9 shrink-0 place-items-center rounded-lg text-muted hover:bg-surface-2 hover:text-fg" aria-label="Close search"><X size={18} aria-hidden="true" /></button>
    </div>

    <div class="min-h-0 flex-1 overflow-y-auto overscroll-contain" bind:this={list}>
      {#if failed}
        <p class="px-4 py-8 text-center text-sm text-muted">Search could not be loaded. <button type="button" class="font-medium text-accent-text hover:underline" onclick={load}>Try again</button></p>
      {:else if !q}
        <div class="px-4 py-5 text-sm">
          <p class="text-muted">Search by what you want to do, or by product name.</p>
          <div class="mt-3 flex flex-wrap gap-2">
            {#each EXAMPLES as e (e)}
              <button type="button" onclick={() => { searchBox.q = e; input?.focus(); }} class="rounded-full border border-line px-3 py-1 text-muted hover:border-line-strong hover:text-fg">{e}</button>
            {/each}
          </div>
        </div>
      {:else if !find}
        <p class="px-4 py-8 text-center text-sm text-faint">Loading…</p>
      {:else if !groups.length}
        <p class="px-4 py-8 text-center text-sm text-muted">Nothing on the shelf matches “{q}”.</p>
      {/if}
      <div id="search-results" role="listbox" aria-label="Results">
        {#each shown as g (g.id)}
          <div role="group" aria-labelledby="group-{g.id}">
            <div class="flex items-center justify-between gap-3 px-4 pt-4 pb-1.5 text-xs text-faint">
              <span id="group-{g.id}" class="font-semibold">{g.label}</span>
              {#if g.total > g.hits.length && all !== g.id}
                <button type="button" onclick={() => { all = g.id; input?.focus(); }} class="shrink-0 font-medium text-accent-text hover:underline">Show all {g.total}</button>
              {/if}
            </div>
            {#each g.hits as h (h.id)}
              {@const on = flat[at]?.id === h.id}
              <a
                id="hit-{h.id}"
                href={h.href}
                role="option"
                aria-selected={on}
                tabindex="-1"
                onclick={close}
                onpointermove={() => (at = flat.findIndex((f) => f.id === h.id))}
                class="mx-2 flex items-center gap-3 rounded-lg px-2 py-2 {on ? 'bg-surface-2' : ''}"
              >
                {@render icon(g.id, h)}
                <span class="min-w-0 flex-1">
                  <span class="flex items-baseline gap-2">
                    <span class="min-w-0 truncate text-sm">{#each parts(h.title) as p, i (i)}{#if p.hit}<strong class="font-semibold text-accent-text">{p.t}</strong>{:else}{p.t}{/if}{/each}</span>
                    <span class="ml-auto shrink-0 max-w-[45%] truncate text-xs text-muted">{g.id === 'actions' ? h.item.name : g.id === 'items' ? TYPE_LABEL[h.item.type] : ''}</span>
                  </span>
                  <span class="block truncate text-xs text-faint">{h.detail}</span>
                </span>
              </a>
            {/each}
          </div>
        {/each}
      </div>
      <div class="h-3"></div>
    </div>
  </div>
</dialog>
