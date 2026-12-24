<script lang="ts">
  // The playbooks of an item as small pictures of their flow. A card opens the playbook in its tab.
  import type { ItemDetail } from '#lib/types';
  import { plural, triggerPlain } from '#lib/format';
  import { allPlaybooks } from '#lib/glance';
  import FlowStrip from './FlowStrip.svelte';

  let { item, title, max = 10 }: { item: ItemDetail; title: string; max?: number } = $props();
  const all = $derived(allPlaybooks(item));
  // Playbooks a person starts come first; the ones other playbooks call are the inner workings.
  const sorted = $derived([...all].sort((a, b) => Number(a.playbook.trigger === 'Referenced') - Number(b.playbook.trigger === 'Referenced')));
</script>

<div class="flex items-center justify-between gap-3 px-4 pt-3.5 sm:px-5">
  <h2 class="font-semibold">{title} <span class="font-normal text-faint">· {plural(all.length, 'playbook')}</span></h2>
  {#if all.length > max}<a href="#playbooks" class="text-sm font-medium text-accent-text hover:underline">See all</a>{/if}
</div>
<ul class="grid grid-cols-2 gap-2.5 p-3 sm:grid-cols-3 sm:gap-3 sm:p-5 lg:grid-cols-5">
  {#each sorted.slice(0, max) as p (p.key)}
    <li>
      <a href="#playbooks/{p.key}" class="flex h-full flex-col rounded-xl border border-line bg-surface p-3 transition hover:border-accent" title={p.playbook.description || undefined}>
        <span class="block h-20"><FlowStrip nodes={p.playbook.nodes} edges={p.playbook.edges} mini /></span>
        <span class="mt-2 line-clamp-2 text-sm leading-snug font-medium break-words">{p.playbook.name}</span>
        <span class="mt-auto pt-1 text-xs text-faint">{triggerPlain(p.playbook.trigger)} · {plural(p.playbook.nodes.length, 'step')}</span>
      </a>
    </li>
  {/each}
</ul>
