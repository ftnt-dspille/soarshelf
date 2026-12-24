<script lang="ts">
  import type { ItemSummary } from '#lib/types';
  import { BUILTIN_CONNECTORS, HUB_HINT, formatDate, lastChange, plural, testedHint } from '#lib/format';
  import TypePill from './TypePill.svelte';
  import TriangleAlert from '@lucide/svelte/icons/triangle-alert';
  import Code from '@lucide/svelte/icons/code';
  import BadgeCheck from '@lucide/svelte/icons/badge-check';
  import Workflow from '@lucide/svelte/icons/workflow';
  import GitFork from '@lucide/svelte/icons/git-fork';

  let {
    item,
    labels,
    icons = {},
    matched = null,
    showGaps = false
  }: {
    item: ItemSummary;
    labels: Map<string, string>;
    /** connector machine name -> icon URL, the same ones the playbook canvas shows. */
    icons?: Record<string, string>;
    matched?: { name: string; key: string } | null;
    /** Browse shows the grade report's gap count on each card, but only while the Needs-work filter is on. */
    showGaps?: boolean;
  } = $props();
  // Built-in connectors (utilities, code snippet) are in nearly every playbook, so the
  // card leads with the ones that tell you what it integrates with.
  const external = $derived(item.connectors.filter((c) => !BUILTIN_CONNECTORS.has(c)));
  const shown = $derived(external.slice(0, 2));
  const more = $derived(external.length - shown.length);
  const change = $derived(lastChange(item));
  // A connector item lists its own machine name first; that icon is its product's logo.
  // A widget carries its own icon (scripts/widget_icons.py).
  const ownIcon = $derived(item.type === 'connector' ? icons[item.connectors[0] ?? ''] : item.icon ?? undefined);
</script>

<a
  href="/items/{item.slug}{matched ? `#playbooks/${matched.key}` : ''}"
  data-card={item.slug}
  class="group flex h-full flex-col rounded-xl border border-line bg-surface p-5 shadow-card transition duration-200 hover:-translate-y-0.5 hover:border-line-strong hover:shadow-pop"
>
  <!-- One line: type on the left, status as icons on the right (labels on hover and for screen readers). -->
  <div class="flex items-center gap-2">
    <TypePill type={item.type} />
    {#if showGaps && item.gapCount}
      <span
        class="inline-flex shrink-0 items-center rounded-md bg-surface-2 px-2 py-0.5 text-xs font-medium text-muted"
        title="{item.gapCount} gap{item.gapCount === 1 ? '' : 's'} in this connector's grade report"
      >
        {item.gapCount} gap{item.gapCount === 1 ? '' : 's'}
      </span>
    {/if}
    {#if item.tested?.result === 'ran'}
      <span class="inline-flex shrink-0 items-center gap-1 rounded-md bg-accent-soft px-2 py-0.5 text-xs font-medium text-accent-text" title={testedHint(item.tested)}>
        <BadgeCheck size={13} aria-hidden="true" />Verified
      </span>
    {/if}
    <span class="ml-auto flex shrink-0 items-center gap-1.5">
      {#if item.hubStatus === 'needs-custom'}
        <span class="inline-flex items-center gap-1 whitespace-nowrap rounded-md bg-warn-soft px-2 py-0.5 text-xs font-medium text-warn" title="Custom connector: {HUB_HINT['needs-custom']}">
          <TriangleAlert size={13} aria-hidden="true" />Custom<span class="sr-only"> connector</span>
        </span>
      {/if}
      {#if item.hasCode}
        <span class="inline-flex items-center rounded-md bg-surface-2 px-1.5 py-0.5 text-muted" title="Contains code steps">
          <Code size={13} aria-hidden="true" /><span class="sr-only">Contains code steps</span>
        </span>
      {/if}
    </span>
  </div>

  {#if item.displayName}
    <!-- Connectors and widgets are looked for by name, so the name leads. -->
    <div class="mt-3.5 flex min-w-0 items-center gap-2.5">
      {#if ownIcon}
        <img data-glide="logo" src={ownIcon} alt="" width="32" height="32" loading="lazy" class="size-8 shrink-0 rounded-[7px] object-contain {item.type === 'connector' ? 'logo' : ''}" />
      {/if}
      <h3 data-glide="title" class="truncate text-base font-semibold tracking-tight text-fg group-hover:text-accent-text">
        {item.displayName}
      </h3>
    </div>
    {#if item.title !== item.displayName}<p class="mt-0.5 text-sm leading-snug text-fg">{item.title}</p>{/if}
  {:else}
    <h3 data-glide="title" class="mt-3.5 text-[15px] font-semibold leading-snug tracking-tight text-fg group-hover:text-accent-text">
      {item.title}
    </h3>
  {/if}
  <p class="mt-1.5 line-clamp-2 text-sm leading-relaxed text-muted">{item.summary}</p>
  {#if matched}
    <p class="mt-2.5 flex min-w-0 items-center gap-1.5 text-xs text-muted">
      <Workflow size={13} class="shrink-0 text-accent-text" aria-hidden="true" /><span class="shrink-0">Playbook:</span>
      <span class="truncate font-medium text-fg" title={matched.name}>{matched.name}</span>
    </p>
  {/if}

  {#if shown.length && !item.displayName}
    <div class="mt-4 flex min-w-0 items-center gap-1.5" title={external.map((c) => labels.get(c) ?? c).join(', ')}>
      {#each shown as c, i (c)}
        <!-- The first chip keeps its name; a long second one is cut short instead. -->
        <span
          class="inline-flex min-w-0 items-center gap-1 rounded-full border border-line px-2 py-0.5 text-xs text-muted {i === 0 && shown.length > 1 ? 'max-w-[65%] shrink-0' : 'min-w-0'}"
        >
          {#if icons[c]}<img src={icons[c]} alt="" width="16" height="16" loading="lazy" class="logo size-4 shrink-0 rounded-[4px] object-contain" />{/if}
          <span class="min-w-0 truncate">{labels.get(c) ?? c}</span>
        </span>
      {/each}
      {#if more > 0}<span class="shrink-0 rounded-full px-1.5 py-0.5 text-xs text-faint">+{more}</span>{/if}
    </div>
  {/if}

  <div class="mt-auto flex flex-wrap items-center justify-between gap-x-3 gap-y-1 pt-5 text-xs text-faint">
    <span class="flex min-w-0 items-center gap-2">
      {#if item.enhanced}
        <span
          class="inline-flex min-w-0 items-center gap-1 font-medium text-muted"
          title="Enhanced fork of the Content Hub connector {item.enhanced.label} v{item.enhanced.hubVersion}: adds {item.enhanced.addedCount} {item.enhanced.addedCount === 1 ? 'operation' : 'operations'} over the original"
        >
          <GitFork size={12} class="shrink-0 text-accent-text" aria-hidden="true" /><span class="truncate">Fork of {item.enhanced.label}</span>
        </span>
      {/if}
      {#if item.type === 'connector' || item.type === 'widget'}<span class="shrink-0">v{item.version}</span>{:else}{plural(item.playbookCount, 'playbook')} · {plural(item.stepCount, 'step')}{/if}
    </span>
    <span title={change.kind === 'updated' ? `v${change.version}${change.notes ? `: ${change.notes}` : ''}` : undefined}>@{item.author.github} · {change.kind === 'updated' ? 'updated ' : ''}{formatDate(change.date)}</span>
  </div>
</a>
