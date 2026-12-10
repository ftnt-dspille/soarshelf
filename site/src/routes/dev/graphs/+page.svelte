<script lang="ts">
  // Dev-only lab: every playbook preview side by side, with the layout and line knobs, to pick
  // what the home page's "Look inside" should ship. Settings live in the URL so a look can be shared.
  import { page } from '$app/state';
  import { replaceState } from '$app/navigation';
  import GraphPreview from '#lib/components/GraphPreview.svelte';
  import { connectorIcons, connectorLabels, loadItem } from '#lib/data';
  import type { LayoutOpts } from '#lib/layout';
  import { DEFAULT_LOOK, type PreviewLook } from '#lib/previewLook';
  import { PREVIEW_PRESETS } from '#lib/graphPresets';
  import type { PreviewEdge, PreviewNode } from '#lib/previewLayout';

  let { data } = $props();

  interface Entry {
    title: string;
    nodes: PreviewNode[];
    edges: PreviewEdge[];
  }

  const q = page.url.searchParams;
  const num = (k: string, d: number) => (q.has(k) ? Number(q.get(k)) : d);
  let wrap = $state<NonNullable<LayoutOpts['wrap']>>((q.get('wrap') as LayoutOpts['wrap']) ?? 'auto');
  let maxCols = $state(num('cols', 6));
  let wrapBar = $state(num('bar', 1.25));
  let loose = $state(q.get('loose') !== '0');
  let sideways = $state(q.get('lr') !== '0');
  let spread = $state(q.get('spread') !== '0');
  let flow = $state<PreviewLook['flow']>((q.get('flow') as PreviewLook['flow']) ?? DEFAULT_LOOK.flow);
  let routed = $state<PreviewLook['routed']>((q.get('routed') as PreviewLook['routed']) ?? DEFAULT_LOOK.routed);
  let quietOpacity = $state(num('qop', DEFAULT_LOOK.quietOpacity));
  let wireWidth = $state(num('ww', DEFAULT_LOOK.wireWidth));
  let labels = $state(q.get('labels') !== '0');
  let aspect = $state(num('aspect', 1.6));
  let cardW = $state(num('w', 896));
  let source = $state<'featured' | 'all'>(q.get('src') === 'all' ? 'all' : 'featured');
  let filter = $state(q.get('q') ?? '');

  const layout = $derived<LayoutOpts>({ wrap, maxCols, wrapBar, loose, sideways, spread });
  const look = $derived<PreviewLook>({ flow, routed, quietOpacity, wireWidth, labels });

  $effect(() => {
    const p = new URLSearchParams({
      wrap, cols: String(maxCols), bar: String(wrapBar), loose: loose ? '1' : '0', lr: sideways ? '1' : '0',
      spread: spread ? '1' : '0', flow, routed, qop: String(quietOpacity), ww: String(wireWidth),
      preset, labels: labels ? '1' : '0', aspect: String(aspect), w: String(cardW), src: source, q: filter
    });
    replaceState(`?${p}`, {});
  });

  const labelsMap = $derived(Object.fromEntries(connectorLabels(data.index)));
  const icons = $derived(connectorIcons(data.index));

  const featured = $derived<Entry[]>(
    data.featured.items.map((f) => ({ title: f.title, nodes: f.playbook.nodes as PreviewNode[], edges: f.playbook.edges as PreviewEdge[] }))
  );

  let all = $state<Entry[] | null>(null);
  let loading = $state(false);
  async function loadAll() {
    if (all || loading) return;
    loading = true;
    const slugs = data.index.items.filter((i) => i.type !== 'connector' && i.type !== 'widget').map((i) => i.slug);
    const out: Entry[] = [];
    for (const slug of slugs) {
      try {
        const item = await loadItem(fetch, slug);
        for (const c of item.collections ?? [])
          for (const pb of c.playbooks)
            if (pb.nodes.length >= 4) out.push({ title: `${item.title} / ${pb.name}`, nodes: pb.nodes as PreviewNode[], edges: pb.edges as PreviewEdge[] });
      } catch {
        // An item without a detail file has nothing to draw.
      }
    }
    out.sort((a, b) => b.nodes.length - a.nodes.length);
    all = out;
    loading = false;
  }
  $effect(() => {
    if (source === 'all') loadAll();
  });

  const shown = $derived(
    (source === 'all' ? (all ?? []) : featured).filter((e) => !filter || e.title.toLowerCase().includes(filter.toLowerCase()))
  );

  let preset = $state(q.get('preset') ?? 'square');
  function applyPreset(k: string) {
    const p = PREVIEW_PRESETS[k];
    if (!p) return;
    preset = k;
    wrap = p.layout.wrap ?? 'auto'; maxCols = p.layout.maxCols ?? 6; wrapBar = p.layout.wrapBar ?? 1.25;
    loose = p.layout.loose ?? true; sideways = p.layout.sideways ?? true; spread = p.layout.spread ?? true;
    ({ flow, routed, quietOpacity, wireWidth, labels } = p.look);
    aspect = p.aspect;
  }
  if (!q.has('wrap')) applyPreset(preset);

  function reset() {
    applyPreset('square');
  }
</script>

<svelte:head><title>Graph lab</title><meta name="robots" content="noindex" /></svelte:head>

{#if !import.meta.env.DEV}
  <p class="p-8 text-muted">The graph lab only runs in the dev server (<code>pnpm dev</code>, then /dev/graphs).</p>
{:else}
  <div class="mx-auto max-w-[1800px] px-6 py-6">
    <h1 class="text-xl font-semibold">Graph lab</h1>
    <p class="mb-4 text-sm text-muted">The home page's playbook preview with every knob. The URL keeps the settings; "Defaults" is what ships (the square preset).</p>

    <label class="mb-3 flex items-center gap-3 text-sm font-semibold">Preset
      <select value={preset} onchange={(e) => applyPreset(e.currentTarget.value)} class="min-w-[28rem] rounded border border-line bg-surface-2 px-2 py-1 font-normal">
        {#each Object.entries(PREVIEW_PRESETS) as [k, p] (k)}<option value={k}>{p.title}</option>{/each}
      </select>
      <span class="font-normal text-faint">then fine-tune below. Open a playbook page in the dev server for the detail-view presets (picker over the canvas).</span>
    </label>
    <div class="sticky top-0 z-10 mb-6 grid gap-x-6 gap-y-3 rounded-xl border border-line bg-surface/95 p-4 text-sm backdrop-blur sm:grid-cols-2 lg:grid-cols-4">
      <fieldset class="space-y-2">
        <legend class="mb-1 font-semibold">Layout</legend>
        <label class="flex items-center justify-between gap-2">Columns
          <select bind:value={wrap} class="rounded border border-line bg-surface-2 px-2 py-1">
            <option value="auto">auto (ships)</option>
            <option value="strict">strict: one line per break</option>
            <option value="off">off: never split</option>
          </select>
        </label>
        <div class="flex items-center justify-between gap-2">Max columns <span>{maxCols}</span></div>
        <input type="range" min="2" max="6" bind:value={maxCols} class="w-full" />
        <div class="flex items-center justify-between gap-2">Split must be larger by <span>{Math.round((wrapBar - 1) * 100)}%</span></div>
        <input type="range" min="1" max="2.5" step="0.05" bind:value={wrapBar} class="w-full" />
      </fieldset>
      <fieldset class="space-y-2">
        <legend class="mb-1 font-semibold">Layout choices</legend>
        <label class="flex items-center gap-2"><input type="checkbox" bind:checked={loose} />Breaks two lines cross</label>
        <label class="flex items-center gap-2"><input type="checkbox" bind:checked={sideways} />Left-to-right allowed</label>
        <label class="flex items-center gap-2"><input type="checkbox" bind:checked={spread} />Spread branches</label>
        <div class="flex items-center justify-between gap-2">Frame aspect <span>{aspect.toFixed(2)}</span></div>
        <input type="range" min="0.8" max="2.4" step="0.05" bind:value={aspect} class="w-full" />
      </fieldset>
      <fieldset class="space-y-2">
        <legend class="mb-1 font-semibold">Lines</legend>
        <label class="flex items-center justify-between gap-2">Column and side lines
          <select bind:value={routed} class="rounded border border-line bg-surface-2 px-2 py-1">
            <option value="same">like the rest (ships)</option>
            <option value="faint">faint, solid</option>
            <option value="dashed">faint, dashed</option>
            <option value="hidden">hidden</option>
          </select>
        </label>
        <div class="flex items-center justify-between gap-2">Faint opacity <span>{quietOpacity}</span></div>
        <input type="range" min="0" max="1" step="0.05" bind:value={quietOpacity} class="w-full" />
        <label class="flex items-center justify-between gap-2">Moving dots
          <select bind:value={flow} class="rounded border border-line bg-surface-2 px-2 py-1">
            <option value="all">every line (ships)</option>
            <option value="main">main flow only</option>
            <option value="off">off</option>
          </select>
        </label>
        <div class="flex items-center justify-between gap-2">Line width <span>{wireWidth}</span></div>
        <input type="range" min="1" max="4" step="0.5" bind:value={wireWidth} class="w-full" />
        <label class="flex items-center gap-2"><input type="checkbox" bind:checked={labels} />Branch labels</label>
      </fieldset>
      <fieldset class="space-y-2">
        <legend class="mb-1 font-semibold">Show</legend>
        <label class="flex items-center justify-between gap-2">Playbooks
          <select bind:value={source} class="rounded border border-line bg-surface-2 px-2 py-1">
            <option value="featured">home page ({featured.length})</option>
            <option value="all">all, largest first{all ? ` (${all.length})` : ''}</option>
          </select>
        </label>
        <input placeholder="Filter by name" bind:value={filter} class="w-full rounded border border-line bg-surface-2 px-2 py-1" />
        <label class="flex items-center justify-between gap-2">Size on the page
          <select bind:value={cardW} class="rounded border border-line bg-surface-2 px-2 py-1">
            <option value={896}>desktop, 1280px+ wide (896px)</option>
            <option value={640}>small laptop, 1024px (640px)</option>
            <option value={358}>phone, 390px (358px)</option>
          </select>
        </label>
        <button onclick={reset} class="rounded border border-line px-3 py-1 hover:bg-surface-2">Defaults</button>
      </fieldset>
    </div>

    {#if loading}<p class="mb-4 text-muted">Loading every playbook...</p>{/if}
    <!-- Each card is drawn at the home page's real size: same width, padding and dotted ground. -->
    <div class="flex flex-wrap gap-6">
      {#each shown as e (e.title)}
        <figure class="relative shrink-0 overflow-hidden rounded-2xl border border-line bg-surface shadow-card" style="width: {cardW}px">
          <div class="pointer-events-none absolute inset-0 [background-image:radial-gradient(var(--grid)_1px,transparent_1px)] [background-size:18px_18px]"></div>
          <figcaption class="relative truncate border-b border-line bg-surface/80 px-5 py-3.5 text-sm font-semibold" title={e.title}>{e.title} <span class="font-normal text-faint">· {e.nodes.length} steps</span></figcaption>
          <div class="relative w-full {cardW < 640 ? 'p-4' : 'p-6'}" style="aspect-ratio: {aspect}">
            <GraphPreview nodes={e.nodes} edges={e.edges} labels={labelsMap} {icons} {aspect} {layout} {look} />
          </div>
        </figure>
      {/each}
    </div>
  </div>
{/if}
