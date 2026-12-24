<script lang="ts">
  // One question per tile: what it needs, what goes in and out, whether anyone has seen it run.
  import type { ItemDetail, TestEntry } from '#lib/types';
  import { BUILTIN_CONNECTORS, plural, triggerPlain } from '#lib/format';
  import { allPlaybooks, outcomes, startFields } from '#lib/glance';
  import BadgeCheck from '@lucide/svelte/icons/badge-check';

  let { item, labels, icons, best, older }: { item: ItemDetail; labels: Map<string, string>; icons: Record<string, string>; best?: TestEntry; older?: TestEntry } = $props();

  const MAX = 4;
  const needs = $derived(item.dependencies.connectors.filter((c) => !BUILTIN_CONNECTORS.has(c.name)));
  const modules = $derived(item.dependencies.modules.filter((m) => !m.stock).map((m) => m.name));
  const required = $derived((item.configuration ?? []).filter((c) => c.required).map((c) => c.title));
  const all = $derived(allPlaybooks(item));
  const only = $derived(all.length === 1 ? all[0].playbook : null);
  const fields = $derived(only ? startFields(only.nodes) : []);
  const ends = $derived(only ? [...new Set(only.nodes.flatMap(outcomes))] : []);
  const starts = $derived.by(() => {
    const n = new Map<string, number>();
    for (const p of all) n.set(triggerPlain(p.playbook.trigger), (n.get(triggerPlain(p.playbook.trigger)) ?? 0) + 1);
    return [...n].sort((a, b) => b[1] - a[1]);
  });
  const isConnector = $derived(item.type === 'connector');
</script>

{#snippet chips(list: string[], tone = 'bg-surface-2 text-muted')}
  <ul class="flex flex-wrap gap-1.5">{#each list as t (t)}<li class="rounded-md px-2 py-0.5 text-sm {tone}">{t}</li>{/each}</ul>
{/snippet}

<dl class="grid grid-cols-1 gap-px overflow-hidden rounded-2xl border border-line bg-line sm:grid-cols-2 lg:grid-cols-4 [&>div]:min-w-0 [&>div]:bg-surface [&>div]:p-4 [&_dt]:mb-2 [&_dt]:text-sm [&_dt]:text-faint">
  <div>
    <dt>{isConnector ? 'To connect' : 'Needs'}</dt>
    <dd class="text-sm">
      {#if isConnector}
        {#if required.length}{@render chips(required.slice(0, 6))}{#if required.length > 6}<p class="mt-1.5 text-faint">and {required.length - 6} more</p>{/if}{:else}<p class="text-muted">No required settings</p>{/if}
      {:else}
        <ul class="space-y-2">
          {#each needs.slice(0, needs.length > MAX + 1 ? MAX : needs.length) as c (c.name)}
            {@const shelf = item.page.onShelf[c.name]}
            <li class="flex items-center gap-2">
              {#if icons[c.name]}<img src={icons[c.name]} alt="" width="20" height="20" class="size-5 shrink-0 rounded bg-white object-contain" />{/if}
              <span class="min-w-0 flex-1 truncate" title={labels.get(c.name) ?? c.label}>{#if shelf}<a href="/items/{shelf.slug}" class="font-medium text-accent-text hover:underline">{labels.get(c.name) ?? c.label}</a>{:else}{labels.get(c.name) ?? c.label}{/if}</span>
              <span class="shrink-0 text-xs {c.hub === 'missing' && !shelf ? 'font-medium text-warn' : 'text-faint'}">{shelf ? 'On this site' : c.hub === 'missing' ? 'Custom' : 'Content Hub'}</span>
            </li>
          {/each}
        </ul>
        {#if needs.length > MAX + 1}<a href="#dependencies" class="mt-2 inline-block font-medium text-accent-text hover:underline">{needs.length - MAX} more</a>{/if}
        {#if modules.length}<p class="text-muted {needs.length ? 'mt-2' : ''}">{modules.length === 1 ? 'Module' : 'Modules'} {modules.slice(0, 3).join(', ')}{#if modules.length > 3}&nbsp;and {modules.length - 3} more{/if}</p>{/if}
        {#if !needs.length && !modules.length}<p class="text-muted">Nothing else to install</p>{/if}
      {/if}
    </dd>
  </div>

  {#if item.type === 'widget'}
    <div><dt>Goes on</dt><dd>{#if item.widget?.pages.length}{@render chips(item.widget.pages)}{:else}<p class="text-sm text-muted">Any page with widgets</p>{/if}</dd></div>
    <div><dt>Works with FortiSOAR</dt><dd>{#if item.widget?.compatibility.length}{@render chips(item.widget.compatibility)}{:else}<p class="text-sm text-muted">Not stated</p>{/if}</dd></div>
  {:else if only && !isConnector}
    <div><dt>{fields.length ? 'You fill in' : 'Starts'}</dt><dd>{#if fields.length}{@render chips(fields)}{:else}<p class="text-sm">{triggerPlain(only.trigger)}</p>{/if}</dd></div>
    <div><dt>{ends.length ? 'Ends as' : 'Size'}</dt><dd>{#if ends.length}{@render chips(ends, 'bg-ok-soft text-ok')}{:else}<p class="text-sm">{plural(only.nodes.length, 'step')}</p>{/if}</dd></div>
  {:else}
    <div>
      <dt>{isConnector ? 'Comes with' : 'Inside'}</dt>
      <dd class="text-sm">{#if all.length}<a href="#playbooks" class="font-medium text-accent-text hover:underline">{plural(all.length, 'playbook')}</a><p class="mt-1 text-muted">{plural(item.stepCount, 'step')} in all</p>{:else}<p class="text-muted">No playbooks yet</p>{/if}</dd>
    </div>
    {#if isConnector}
      <div><dt>Good for</dt><dd>{#if item.page.useCases.length}<ul class="flex flex-wrap gap-1.5">{#each item.page.useCases as u (u.id)}<li><a href="/browse?uc={u.id}" class="block rounded-md bg-surface-2 px-2 py-0.5 text-sm text-muted hover:text-fg">{u.label}</a></li>{/each}</ul>{:else}<p class="text-sm text-muted">Not stated</p>{/if}</dd></div>
    {:else}
      <div><dt>Starts</dt><dd class="space-y-1 text-sm">{#each starts.slice(0, 4) as [t, n] (t)}<p><span class="tabular-nums">{n}</span> <span class="text-muted">{t.toLowerCase().replace('api', 'API')}</span></p>{/each}</dd></div>
    {/if}
  {/if}

  <div id="tested" class="scroll-mt-20">
    {#if item.type === 'widget'}
      <dt>Pictures</dt>
      <dd class="text-sm">{#if item.screenshots?.length}{item.screenshots.length} above, click one to enlarge{:else}<span class="text-muted">None yet</span>{/if}</dd>
    {:else}
    <dt>Seen running</dt>
    <dd class="text-sm">
      {#if best}
        <p class="flex items-start gap-1.5 font-medium {best.result === 'ran' ? 'text-ok' : ''}">{#if best.result === 'ran'}<BadgeCheck size={17} class="mt-px shrink-0" aria-hidden="true" />{/if}{best.result === 'ran' ? 'Ran' : 'Imports cleanly'} on FortiSOAR {best.platform}</p>
        {#if best.playbooks.length > 1}<p class="mt-1 text-muted">{plural(best.playbooks.length, 'playbook')} run</p>{/if}
      {:else if older}<p class="text-muted">An earlier file {older.result === 'ran' ? 'ran' : 'imported cleanly'} on FortiSOAR {older.platform}, the current one is not verified yet</p>
      {:else}<p class="text-muted">Not verified yet</p>{/if}
      <a href="/guide#tested" class="mt-1 inline-block text-xs text-accent-text hover:underline">How we verify</a>
    </dd>
    {/if}
  </div>
</dl>
