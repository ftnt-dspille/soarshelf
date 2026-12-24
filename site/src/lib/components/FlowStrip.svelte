<script lang="ts">
  // A playbook drawn left to right in its main steps. `mini` is the small, silent version for cards;
  // the full one names each step and says what the picked one does.
  import { flowPicture, mainSteps, outcomes, startFields, type FlowEdge, type FlowNode } from '#lib/glance';

  let { nodes, edges, labels = new Map(), mini = false }: { nodes: FlowNode[]; edges: FlowEdge[]; labels?: Map<string, string>; mini?: boolean } = $props();

  let every = $state(false);
  let picked = $state<string | null>(null);
  const main = $derived(mainSteps(nodes, edges));
  const known = $derived(new Set(nodes.map((n) => n.id)));
  const whole = $derived({ nodes, edges: edges.filter((e) => e.source !== e.target && known.has(e.source) && known.has(e.target)) });
  const shown = $derived(mini || every ? whole : main);
  const pic = $derived(flowPicture(shown.nodes, shown.edges, !mini));
  const step = $derived(shown.nodes.find((n) => n.id === picked));

  const isEnd = (n: FlowNode) => outcomes(n).length > 0;
  const colour = (n: FlowNode) => `var(--fam-${isEnd(n) ? 'end' : n.family})`;
  const title = (n: FlowNode) => (isEnd(n) ? outcomes(n).join(' or ') : n.name);
  const SIGN: Partial<Record<FlowNode['family'], string>> = { trigger: '▶', decision: '?', human: '☺', code: '{ }', end: '✓' };

  /** Three short lines at most; the full name is in the tooltip and below the picture. */
  function lines(text: string): string[] {
    const out = [''];
    for (const w of text.split(/\s+/)) {
      const last = out[out.length - 1];
      if (last && (last + ' ' + w).length > 15) out.push(w);
      else out[out.length - 1] = (last + ' ' + w).trim();
    }
    return out.slice(0, 3).map((l, i) => (i === 2 && out.length > 3) || l.length > 17 ? l.slice(0, 15) + '…' : l);
  }

  function says(n: FlowNode): string {
    if (isEnd(n)) return `The playbook ends as ${outcomes(n).join(' or ')}.`;
    const fields = n.family === 'trigger' ? startFields([n]) : [];
    if (fields.length) return `${n.label}. You fill in ${fields.join(', ')}.`;
    if (n.family === 'decision') {
      const ways = edges.filter((e) => e.source === n.id).map((e) => (!e.label || e.label === 'Else' ? 'otherwise' : e.label));
      return `Picks a path: ${ways.join(', ')}.`;
    }
    if (n.connector) return `Calls ${labels.get(n.connector) ?? n.connector}: ${n.operationTitle ?? n.label}.`;
    return `${n.label}.`;
  }
</script>

{#if mini}
  <!-- A short playbook keeps small dots: the frame is never narrower than a medium one. -->
  {@const w = Math.max(pic.width, 260)}
  {@const h = Math.max(pic.height, 60)}
  <svg viewBox="{(pic.width - w) / 2} {(pic.height - h) / 2} {w} {h}" class="h-full w-full" preserveAspectRatio="xMidYMid meet" aria-hidden="true">
    {#each pic.edges as e, i (i)}<path d={e.d} fill="none" stroke="var(--faint)" stroke-opacity="0.65" stroke-width="1.8" />{/each}
    {#each pic.nodes as n (n.id)}<circle cx={n.x} cy={n.y} r="9" fill={colour(n)} />{/each}
  </svg>
{:else}
  <div class="flex flex-wrap items-center justify-between gap-3 px-4 pt-3.5 sm:px-5">
    <h2 class="font-semibold">What happens</h2>
    {#if main.nodes.length < nodes.length}
      <button type="button" class="text-sm font-medium text-accent-text hover:underline" onclick={() => { every = !every; picked = null; }}>{every ? 'Show the main steps' : `Show every step (${nodes.length})`}</button>
    {/if}
  </div>
  <div class="overflow-x-auto px-2 py-3">
    <svg viewBox="0 0 {pic.width} {pic.height}" class="mx-auto block" style="width: 100%; min-width: {Math.round(pic.width * 0.8)}px; max-width: {pic.width}px" role="group" aria-label="Playbook flow with {shown.nodes.length} steps">
      {#each pic.edges as e, i (i)}<path d={e.d} fill="none" stroke="var(--faint)" stroke-opacity="0.65" stroke-width="1.5" />{/each}
      {#each pic.nodes as n (n.id)}
        <!-- svelte-ignore a11y_click_events_have_key_events -->
        <g
          class="step cursor-pointer"
          class:on={n.id === picked}
          role="button"
          tabindex="0"
          aria-pressed={n.id === picked}
          aria-label={title(n)}
          onclick={() => (picked = n.id)}
          onkeydown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); picked = n.id; } }}
        >
          <title>{title(n)}</title>
          <rect x={n.x - 50} y={n.y - 22} width="100" height="82" fill="transparent" />
          {#if n.family === 'decision'}
            <rect class="dot" x={n.x - 13} y={n.y - 13} width="26" height="26" rx="5" transform="rotate(45 {n.x} {n.y})" fill={colour(n)} />
          {:else}
            <circle class="dot" cx={n.x} cy={n.y} r="17" fill={colour(n)} />
          {/if}
          <text x={n.x} y={n.y + 4.5} text-anchor="middle" font-size="13" font-weight="700" fill="var(--bg)" aria-hidden="true">{SIGN[isEnd(n) ? 'end' : n.family] ?? '↗'}</text>
          {#each lines(title(n)) as l, i (i)}
            <text x={n.x} y={n.y + 34 + i * 13} text-anchor="middle" font-size="12" font-weight={isEnd(n) ? 600 : 400} fill="var(--fg)" aria-hidden="true">{l}</text>
          {/each}
        </g>
      {/each}
    </svg>
  </div>
  <p class="border-t border-line bg-surface px-4 py-3 text-sm sm:px-5" aria-live="polite">
    {#if step}<strong class="font-semibold">{title(step)}</strong> <span class="text-muted">{says(step)}</span>{:else}<span class="text-muted">Click a step to see what it does.</span>{/if}
  </p>
{/if}

<style>
  .step:focus { outline: none; }
  .step .dot { stroke: transparent; stroke-width: 3; transition: stroke 0.15s; }
  .step:hover .dot, .step:focus-visible .dot, .step.on .dot { stroke: var(--ring); }
</style>
