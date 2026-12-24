<script lang="ts">
  // What a connector can do: its actions in columns by what they do, with the picked one opened below.
  import { tick } from 'svelte';
  import type { ConnectorOperation } from '#lib/types';
  import { actionGroups, isHelper } from '#lib/glance';
  import ParamList from './ParamList.svelte';

  let { operations, picked = $bindable(null), added = new Set() }: { operations: ConnectorOperation[]; picked?: string | null; added?: Set<string> } = $props();

  const FEW = 8;
  let filter = $state('');
  let open = $state<Record<string, boolean>>({});
  $effect(() => {
    void operations;
    filter = '';
    open = {};
  });
  const listed = $derived(operations.filter((o) => !isHelper(o)));
  const found = $derived.by(() => {
    const q = filter.trim().toLowerCase();
    if (!q) return listed;
    return listed.filter((o) => [o.title, o.operation, o.description, ...(o.parameters ?? []).map((p) => p.title)].some((s) => s?.toLowerCase().includes(q)));
  });
  const groups = $derived(actionGroups(found));
  const op = $derived(operations.find((o) => o.operation === picked));
  // Text typed in the filter or a link to an action must not hide its row behind "more".
  const shown = (g: (typeof groups)[number]) => (open[g.name] || filter.trim() || g.actions.length <= FEW + 1 ? g.actions : g.actions.filter((a, i) => i < FEW || a.operation === picked));

  let panel = $state<HTMLElement>();
  async function pick(name: string) {
    picked = picked === name ? null : name;
    await tick();
    if (picked) panel?.scrollIntoView({ block: 'nearest', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  }
</script>

<div class="flex flex-wrap items-center justify-between gap-3 px-4 pt-3.5 sm:px-5">
  <h2 class="font-semibold">What it can do <span class="font-normal text-faint">· {listed.length} actions</span></h2>
  {#if listed.length > 6}
    <input type="search" bind:value={filter} placeholder="Filter actions" aria-label="Filter actions" class="h-9 w-full rounded-lg border border-line bg-surface px-3 text-sm placeholder:text-faint sm:w-56" />
  {/if}
</div>
<div class="grid grid-cols-1 gap-x-5 gap-y-6 px-4 py-4 sm:grid-cols-[repeat(auto-fit,minmax(11rem,1fr))] sm:px-5">
  {#each groups as g (g.name)}
    <section style="--c: var(--fam-{g.family})">
      <h3 class="flex justify-between border-b-2 border-(--c) pb-1.5 text-sm font-semibold">{g.name}<span class="font-normal text-faint tabular-nums">{g.actions.length}</span></h3>
      <ul class="mt-2 flex flex-wrap gap-1.5 sm:block sm:space-y-1.5">
        {#each shown(g) as a (a.operation)}
          <li id="action-{a.operation}" class="scroll-mt-24">
            <button
              type="button"
              aria-pressed={a.operation === picked}
              onclick={() => pick(a.operation)}
              class="w-full rounded-lg border bg-surface px-2.5 py-1.5 text-left text-sm break-words transition hover:border-(--c) {a.operation === picked ? 'border-(--c) shadow-[inset_3px_0_var(--c)]' : 'border-line'}"
            >{a.title || a.operation}{#if added.has(a.operation)}<span class="ml-1.5 text-xs text-accent-text">added</span>{/if}</button>
          </li>
        {/each}
        {#if shown(g).length < g.actions.length || (open[g.name] && !filter.trim())}
          <li><button type="button" class="px-1 py-1 text-sm font-medium text-accent-text hover:underline" aria-expanded={!!open[g.name]} onclick={() => (open[g.name] = !open[g.name])}>{open[g.name] ? 'Show fewer' : `${g.actions.length - shown(g).length} more`}</button></li>
        {/if}
      </ul>
    </section>
  {:else}
    <p class="text-sm text-muted">No action matches “{filter}”.</p>
  {/each}
</div>
<div bind:this={panel} class="scroll-mb-4 border-t border-line bg-surface px-4 py-3 text-sm sm:px-5" aria-live="polite">
  {#if op}
    <p class="flex flex-wrap items-baseline gap-x-3"><strong class="text-base font-semibold">{op.title || op.operation}</strong><code class="font-mono text-xs text-faint">{op.operation}</code></p>
    {#if op.description}<p class="mt-1 max-w-3xl text-muted">{op.description}</p>{/if}
    <div class="mt-4 max-w-3xl">
      {#if op.parameters?.length}<ParamList params={op.parameters} />{:else}<p class="text-faint">Needs no input.</p>{/if}
    </div>
    {#if op.output?.length}
      <div class="mt-4 flex flex-wrap items-center gap-1 text-xs">
        <span class="text-faint">Returns</span>
        {#each op.output as k (k)}<code class="rounded bg-surface-2 px-1.5 py-0.5 font-mono text-muted">{k}</code>{/each}
      </div>
    {/if}
  {:else}
    <p class="text-muted">Click an action to see what it needs and returns.</p>
  {/if}
</div>
