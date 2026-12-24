<script lang="ts">
  import { fade } from 'svelte/transition';
  import { goto } from '$app/navigation';
  import type { Featured, FeaturedItem, NodeFamily, Showcase, UseCase } from '#lib/types';
  import { BUILTIN_CONNECTORS, FAMILY_KEY, TYPE_LABEL, plural, triggerPlain } from '#lib/format';
  import { actionGroups } from '#lib/glance';
  import TypePill from './TypePill.svelte';
  import GraphPreview from './GraphPreview.svelte';
  import { HOME_PREVIEW } from '#lib/graphPresets';
  import HubBadge from './HubBadge.svelte';
  import ArrowRight from '@lucide/svelte/icons/arrow-right';
  import Zap from '@lucide/svelte/icons/zap';
  import Plug from '@lucide/svelte/icons/plug';
  import Pause from '@lucide/svelte/icons/pause';
  import Play from '@lucide/svelte/icons/play';

  let { featured, useCases = [] }: { featured: Featured; useCases?: UseCase[] } = $props();

  const ROTATE_MS = 7000;
  // Six slides: graphs with the widgets and the connector in between. Without those, graphs only.
  const GRAPHS = 3;
  type Slide = (FeaturedItem & { shows: 'graph' }) | (Showcase & { shows: 'card' });
  const items = $derived.by((): Slide[] => {
    const cards = (featured.showcase ?? []).map((s) => ({ ...s, shows: 'card' as const }));
    const graphs = featured.items.slice(0, cards.length ? GRAPHS : undefined).map((f) => ({ ...f, shows: 'graph' as const }));
    // Widget, connector, widget, so no two neighbours are alike.
    const order = [cards.find((c) => c.type === 'widget'), cards.find((c) => c.type === 'connector'), cards.filter((c) => c.type === 'widget')[1]].filter((c) => c !== undefined);
    return Array.from({ length: Math.max(graphs.length, order.length) }, (_, i) => [graphs[i], order[i]]).flat().filter((s) => s !== undefined);
  });
  let active = $state(0);
  const current = $derived(items[active]);
  const href = $derived(!current ? '/browse' : current.shows === 'graph' ? `/items/${current.slug}#playbooks/${current.key}` : `/items/${current.slug}`);
  const stepHref = $derived((id: string) => `${href}/${encodeURIComponent(id)}`);

  const ucLabel = $derived(new Map(useCases.map((u) => [u.id, u.label])));
  const connectorName = (c: string) => featured.connectorLabels[c] ?? c;
  // Families in the order the key lists them, limited to what this graph uses.
  const FAMILY_ORDER: NodeFamily[] = ['trigger', 'connector', 'decision', 'record', 'code', 'human', 'reference', 'utility', 'end', 'other'];
  const families = $derived(
    current?.shows === 'graph' ? FAMILY_ORDER.filter((f) => current.playbook.nodes.some((n) => n.family === f)) : []
  );

  /** Connectors worth naming: built-ins dropped, the most-used steps first. */
  function keyConnectors(i: number): string[] {
    const f = items[i];
    if (f?.shows !== 'graph') return [];
    const uses = (c: string) => f.playbook.nodes.filter((n) => n.connector === c).length;
    return f.connectors.filter((c) => !BUILTIN_CONNECTORS.has(c)).sort((a, b) => uses(b) - uses(a));
  }
  const shownConnectors = $derived(keyConnectors(active));

  /** "Phishing response · Microsoft Graph Mail · 12 steps": what a visitor picks by. */
  function subtitle(i: number): string {
    const f = items[i];
    if (f.shows === 'card') return [TYPE_LABEL[f.type], f.type === 'widget' ? plural(f.shots.length, 'picture') : plural(f.actions.length, 'action')].join(' · ');
    const uc = f.useCases.map((u) => ucLabel.get(u)).find(Boolean);
    const first = keyConnectors(i)[0];
    return [TYPE_LABEL[f.type], uc, first && connectorName(first), `${f.playbook.nodes.length} steps`].filter(Boolean).join(' · ');
  }

  // The stage isn't one big link (steps are links of their own); a click on
  // its empty space still opens the playbook. Keyboard users have the title
  // and footer links.
  function openFromStage(e: MouseEvent) {
    if ((e.target as Element).closest('a, button')) return;
    goto(href);
  }

  // Rotation pauses while the pointer or keyboard focus is inside, while the tab
  // is hidden, and when the visitor pressed pause. Reduced motion keeps the
  // rotation (the Pause button is the control for that) but drops the fade and
  // the progress animation.
  let hovering = $state(false);
  let focused = $state(false);
  let userPaused = $state(false);
  let hidden = $state(false);
  let reduced = $state(false);
  const paused = $derived(hovering || focused || userPaused || hidden);

  $effect(() => {
    const mq = matchMedia('(prefers-reduced-motion: reduce)');
    reduced = mq.matches;
    const onMq = () => (reduced = mq.matches);
    const onVis = () => (hidden = document.hidden);
    mq.addEventListener('change', onMq);
    document.addEventListener('visibilitychange', onVis);
    return () => {
      mq.removeEventListener('change', onMq);
      document.removeEventListener('visibilitychange', onVis);
    };
  });

  // Pausing keeps the time already shown, so hovering doesn't restart the
  // slide; a new slide (rotation or a manual pick) gets a full interval.
  let elapsed = 0;
  let shown = -1;
  $effect(() => {
    const a = active;
    if (a !== shown) {
      shown = a;
      elapsed = 0;
    }
    if (paused || items.length < 2) return;
    const start = performance.now();
    const t = setTimeout(() => (active = (a + 1) % items.length), Math.max(0, ROTATE_MS - elapsed));
    return () => {
      clearTimeout(t);
      if (shown === a) elapsed += performance.now() - start;
    };
  });
</script>

{#if current}
  <section
    class="mx-auto max-w-7xl px-4 pt-20 sm:px-6"
    aria-roledescription="carousel"
    aria-label="Featured items"
    onmouseenter={() => (hovering = true)}
    onmouseleave={() => (hovering = false)}
    onfocusin={(e) => (focused = (e.target as Element).matches(':focus-visible'))}
    onfocusout={() => (focused = false)}
  >
    <div class="flex items-end justify-between gap-4">
      <div>
        <h2 class="text-2xl font-semibold tracking-tight">Look inside</h2>
        <p class="mt-1 text-muted">Playbooks open as graphs, widgets show their pictures, connectors list their actions.</p>
      </div>
      {#if items.length > 1}
        <button
          type="button"
          onclick={() => (userPaused = !userPaused)}
          class="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line px-2.5 text-xs font-medium text-muted transition hover:border-line-strong hover:text-fg"
          aria-label={userPaused ? 'Resume rotation' : 'Pause rotation'}
        >
          {#if userPaused}<Play size={13} aria-hidden="true" />Play{:else}<Pause size={13} aria-hidden="true" />Pause{/if}
        </button>
      {/if}
    </div>

    <div class="mt-8 grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,320px)_minmax(0,1fr)]">
      <!-- Picker: one row per featured playbook, with a progress bar on the active one. -->
      <div class="order-2 flex gap-2 overflow-x-auto pb-1 [scrollbar-width:none] lg:order-1 lg:flex-col lg:overflow-visible lg:pb-0" role="tablist" aria-label="Choose an item">
        {#each items as f, i (f.slug)}
          <button
            type="button"
            role="tab"
            aria-selected={i === active}
            onclick={() => (active = i)}
            class="relative w-64 shrink-0 overflow-hidden rounded-xl border p-3.5 text-left transition lg:w-auto {i === active
              ? 'border-line-strong bg-surface shadow-card'
              : 'border-transparent hover:border-line hover:bg-surface/60'}"
          >
            <span class="block truncate text-sm font-semibold {i === active ? 'text-fg' : 'text-muted'}">{f.title}</span>
            <span class="mt-0.5 block truncate text-xs text-faint">{subtitle(i)}</span>
            {#if i === active && items.length > 1 && !reduced}
              {#key active}
                <span class="absolute inset-x-0 bottom-0 h-0.5 bg-line" aria-hidden="true">
                  <span class="progress block h-full bg-accent" class:paused style="--ms: {ROTATE_MS}ms"></span>
                </span>
              {/key}
            {/if}
          </button>
        {/each}
      </div>

      <!-- Stage: each step links to itself on the item page; empty space opens the playbook. -->
      <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
      <div
        onclick={openFromStage}
        class="group relative order-1 cursor-pointer overflow-hidden rounded-2xl border border-line bg-surface shadow-card transition hover:border-line-strong hover:shadow-pop lg:order-2"
        aria-live={paused ? 'polite' : 'off'}
      >
        <div
          class="pointer-events-none absolute inset-0 [background-image:radial-gradient(var(--grid)_1px,transparent_1px)] [background-size:18px_18px]"
          aria-hidden="true"
        ></div>
        <div class="relative grid grid-cols-1">
          {#key active}
            <div class="col-start-1 row-start-1 min-w-0" in:fade={{ duration: reduced ? 0 : 300, delay: reduced ? 0 : 120 }} out:fade={{ duration: reduced ? 0 : 150 }}>
              <div class="border-b border-line bg-surface/80 px-5 py-3.5 backdrop-blur">
                <a {href} class="block truncate text-sm font-semibold hover:text-accent-text">{current.title}</a>
                <!-- One line, so every slide's header is the same height and the page doesn't jump. -->
                <div class="mt-2 flex items-center gap-1.5 overflow-hidden whitespace-nowrap text-xs">
                  {#if current.shows === 'card'}
                    <TypePill type={current.type} />
                    <span class="rounded-md bg-surface-2 px-2 py-0.5 text-muted">{current.type === 'widget' ? plural(current.shots.length, 'picture') : plural(current.actions.length, 'action')}</span>
                  {:else}
                  <span class="inline-flex shrink-0 items-center gap-1.5 rounded-md bg-surface-2 px-2 py-0.5 text-muted">
                    <Zap size={12} style="color: var(--fam-trigger)" aria-hidden="true" />{triggerPlain(current.playbook.trigger)}
                  </span>
                  {#if current.hubStatus}<span class="shrink-0"><HubBadge status={current.hubStatus} /></span>{/if}
                  {#each shownConnectors.slice(0, 2) as c (c)}
                    <span class="inline-flex min-w-0 items-center gap-1.5 rounded-md bg-surface-2 px-2 py-0.5 text-muted">
                      <Plug size={12} class="shrink-0" style="color: var(--fam-connector)" aria-hidden="true" /><span class="truncate">{connectorName(c)}</span>
                    </span>
                  {/each}
                  {#if shownConnectors.length > 2}
                    <span class="shrink-0 text-faint" title={shownConnectors.slice(2).map(connectorName).join(', ')}>+{shownConnectors.length - 2} more</span>
                  {/if}
                  {/if}
                </div>
              </div>
              {#if current.shows === 'card'}
                <div class="aspect-square w-full overflow-hidden p-4 sm:p-6">
                  {#if current.type === 'widget'}
                    <div class="flex h-full flex-col justify-center gap-3 sm:gap-4">
                      <img src={current.shots[0].path} alt="{current.title}, main view" width={current.shots[0].width} height={current.shots[0].height} loading="lazy" class="min-h-0 w-full shrink rounded-lg border border-line object-contain" />
                      <div class="grid shrink-0 grid-cols-2 gap-3 sm:gap-4">
                        {#each current.shots.slice(1) as s, i (s.path)}<img src={s.path} alt="{current.title}, picture {i + 2}" width={s.width} height={s.height} loading="lazy" class="aspect-[16/9] w-full rounded-lg border border-line object-cover object-top" />{/each}
                      </div>
                    </div>
                  {:else}
                    <div class="flex h-full flex-col">
                      <p class="flex items-center gap-3 pb-4">{#if current.icon}<img src={current.icon} alt="" width="48" height="48" loading="lazy" class="size-10 rounded-lg bg-white object-contain p-0.5 sm:size-12" />{/if}<span class="text-lg font-semibold sm:text-xl">What it can do</span></p>
                      <div class="grid min-h-0 grid-cols-2 gap-x-4 gap-y-5 overflow-hidden sm:grid-cols-3 sm:gap-x-6">
                        {#each actionGroups(current.actions) as g, gi (g.name)}
                          <div class="min-w-0 {gi > 3 ? 'hidden sm:block' : ''}">
                            <p class="flex justify-between border-b-2 pb-1 text-sm font-semibold" style="border-color: var(--fam-{g.family})">{g.name}<span class="font-normal text-faint">{g.actions.length}</span></p>
                            <ul class="mt-2 space-y-1.5 text-sm">
                              {#each g.actions.slice(0, 8) as a, i (a.operation)}<li class={i > 1 ? 'hidden sm:block' : ''}><a href="/items/{current.slug}#action/{encodeURIComponent(a.operation)}" class="block truncate rounded-md border border-line bg-surface px-2 py-1 hover:border-accent hover:text-accent-text">{a.title || a.operation}</a></li>{/each}
                            </ul>
                          </div>
                        {/each}
                      </div>
                    </div>
                  {/if}
                </div>
              {:else}
              <div class="relative aspect-square w-full p-4 sm:p-6">
                <GraphPreview
                  nodes={current.playbook.nodes}
                  edges={current.playbook.edges}
                  labels={featured.connectorLabels}
                  icons={featured.connectorIcons}
                  {stepHref}
                  aspect={HOME_PREVIEW.aspect}
                  layout={HOME_PREVIEW.layout}
                  look={HOME_PREVIEW.look}
                />
                <ul class="pointer-events-none absolute bottom-2 left-3 hidden flex-wrap gap-x-3 gap-y-1 text-[11px] text-faint sm:flex" aria-label="Step colours">
                  {#each families as f (f)}
                    <li class="inline-flex items-center gap-1.5">
                      <span class="size-2 rounded-full" style="background: var(--fam-{f})" aria-hidden="true"></span>{FAMILY_KEY[f]}
                    </li>
                  {/each}
                </ul>
              </div>
              {/if}
              <div class="flex items-center justify-between gap-4 border-t border-line bg-surface/80 px-5 py-3.5 backdrop-blur">
                <p class="line-clamp-1 min-w-0 text-sm text-muted">{current.summary}</p>
                <a {href} class="inline-flex shrink-0 items-center gap-1 text-sm font-medium text-accent-text">
                  Open {current.shows === 'graph' ? 'playbook' : TYPE_LABEL[current.type].toLowerCase()} <ArrowRight size={14} class="transition group-hover:translate-x-0.5" aria-hidden="true" />
                </a>
              </div>
            </div>
          {/key}
        </div>
      </div>
    </div>
  </section>
{/if}

<style>
  .progress {
    width: 0;
    animation: grow var(--ms) linear forwards;
  }
  .progress.paused {
    animation-play-state: paused;
    opacity: 0.6;
  }
  @keyframes grow {
    to {
      width: 100%;
    }
  }
</style>
