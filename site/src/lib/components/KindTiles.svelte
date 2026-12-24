<script lang="ts">
  // The four kinds of item, each shown by what makes it recognisable: logos, a flow, a picture, a list.
  import type { Featured, SiteIndex } from '#lib/types';
  import { KINDS, plural } from '#lib/format';
  import { connectorIcons } from '#lib/data';
  import FlowStrip from './FlowStrip.svelte';

  let { index, featured }: { index: SiteIndex; featured: Featured } = $props();

  const LOGOS = 18;
  const icons = $derived(connectorIcons(index));
  // One logo per product: forks and versions of a connector often share it.
  const logos = $derived([
    ...new Map(
      index.items
        .filter((i) => i.type === 'connector')
        .map((i) => ({ src: icons[i.connectors[0]], name: i.displayName ?? i.title }))
        .filter((l) => l.src)
        .map((l) => [l.name.replace(/ v\d+$/, ''), l])
    ).values()
  ].slice(0, LOGOS));
  const packs = $derived(
    index.items.filter((i) => i.type === 'solution-pack' && i.playbookCount > 2).sort((a, b) => b.updated.localeCompare(a.updated)).slice(0, 4)
  );
  const flow = $derived(featured.items[0]?.playbook);
</script>

<section class="mx-auto max-w-7xl px-4 pt-12 sm:px-6" aria-label="Kinds of item">
  <ul class="grid grid-cols-1 gap-4 md:grid-cols-2">
    {#each KINDS as k (k.type)}
      <li>
        <a href="/browse?type={k.type}" class="group flex h-full flex-col rounded-2xl border border-line bg-surface p-5 shadow-card transition hover:-translate-y-0.5 hover:border-line-strong hover:shadow-pop">
          <span class="flex items-baseline justify-between gap-3">
            <span class="text-lg font-semibold tracking-tight group-hover:text-accent-text">{k.label}</span>
            <span class="text-sm text-faint tabular-nums">{index.counts[k.type] ?? 0}</span>
          </span>
          <span class="text-sm text-muted">{k.does}{#if k.type === 'connector'}, with {index.actions.toLocaleString('en-US')} actions{/if}</span>
          <span class="mt-4 grid h-48 place-items-center overflow-hidden rounded-xl bg-surface-2" aria-hidden="true">
            {#if k.type === 'connector'}
              <span class="grid w-full grid-cols-6 place-items-center gap-3 px-4">
                {#each logos as l (l.src)}<img src={l.src} alt="" width="40" height="40" loading="lazy" class="size-9 rounded-lg bg-white object-contain p-0.5 sm:size-10" />{/each}
              </span>
            {:else if k.type === 'playbook' && flow}
              <span class="block h-full w-full p-4"><FlowStrip nodes={flow.nodes} edges={flow.edges} mini /></span>
            {:else if k.type === 'widget' && featured.widget}
              <img src={featured.widget.path} alt="" width={featured.widget.width} height={featured.widget.height} loading="lazy" class="h-full w-full object-cover object-top" />
            {:else if k.type === 'solution-pack'}
              <span class="flex w-full flex-col gap-1.5 px-5">
                {#each packs as p (p.slug)}
                  <span class="flex items-baseline justify-between gap-3 rounded-lg border border-line bg-surface px-3 py-1.5 text-sm">
                    <span class="truncate">{p.title}</span><span class="shrink-0 text-xs text-faint">{plural(p.playbookCount, 'playbook')}</span>
                  </span>
                {/each}
              </span>
            {/if}
          </span>
        </a>
      </li>
    {/each}
  </ul>
</section>
