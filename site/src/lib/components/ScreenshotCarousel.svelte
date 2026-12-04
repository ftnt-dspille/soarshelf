<script lang="ts">
  import { onMount } from 'svelte';
  import ChevronLeft from '@lucide/svelte/icons/chevron-left';
  import ChevronRight from '@lucide/svelte/icons/chevron-right';

  type Shot = { path: string; name: string; width: number; height: number };
  let { shots, interval = 5000 }: { shots: Shot[]; interval?: number } = $props();

  let index = $state(0);
  let paused = $state(false);
  let reduceMotion = $state(false);

  /** "images/02-run-expanded.png" -> "Run expanded": the file name is the feature's name. */
  function caption(name: string): string {
    const base = name.split('/').pop() ?? name;
    const words = base.replace(/\.[a-z0-9]+$/i, '').replace(/^\d+[-_ ]*/, '').replace(/[-_]+/g, ' ').trim();
    return words ? words[0].toUpperCase() + words.slice(1) : base;
  }

  function go(i: number) {
    index = (i + shots.length) % shots.length;
  }

  onMount(() => {
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    reduceMotion = mq.matches;
    const onChange = (e: MediaQueryListEvent) => (reduceMotion = e.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  });

  // Advance on a timer unless the reader is looking (hover/focus), asked for less motion, or there is one picture.
  $effect(() => {
    if (paused || reduceMotion || shots.length < 2) return;
    const t = setTimeout(() => go(index + 1), interval);
    return () => clearTimeout(t);
  });

  function onKey(e: KeyboardEvent) {
    if (e.key === 'ArrowRight') { go(index + 1); e.preventDefault(); }
    else if (e.key === 'ArrowLeft') { go(index - 1); e.preventDefault(); }
  }
</script>

<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
<section
  class="overflow-hidden rounded-xl border border-line bg-surface-2"
  aria-roledescription="carousel"
  aria-label="Screenshots"
  tabindex="0"
  onmouseenter={() => (paused = true)}
  onmouseleave={() => (paused = false)}
  onfocusin={() => (paused = true)}
  onfocusout={() => (paused = false)}
  onkeydown={onKey}
>
  <div class="relative flex h-[min(70vh,620px)] items-center justify-center bg-black/40">
    {#each shots as shot, i (shot.path)}
      <a
        href={shot.path}
        target="_blank"
        rel="noopener"
        class="absolute inset-0 flex items-center justify-center p-2 transition-opacity duration-500 {i === index ? 'opacity-100' : 'pointer-events-none opacity-0'}"
        aria-hidden={i !== index}
        tabindex={i === index ? 0 : -1}
        title="Open full size"
      >
        <img
          src={shot.path}
          alt="Screenshot: {caption(shot.name)}"
          width={shot.width}
          height={shot.height}
          loading={i === 0 ? 'eager' : 'lazy'}
          class="max-h-full max-w-full object-contain"
        />
      </a>
    {/each}
    {#if shots.length > 1}
      <button type="button" class="absolute left-2 top-1/2 -translate-y-1/2 rounded-full bg-black/60 p-1.5 text-white hover:bg-black/80" aria-label="Previous screenshot" onclick={() => go(index - 1)}>
        <ChevronLeft size={20} />
      </button>
      <button type="button" class="absolute right-2 top-1/2 -translate-y-1/2 rounded-full bg-black/60 p-1.5 text-white hover:bg-black/80" aria-label="Next screenshot" onclick={() => go(index + 1)}>
        <ChevronRight size={20} />
      </button>
    {/if}
  </div>
  <div class="flex flex-wrap items-center justify-between gap-2 border-t border-line px-4 py-2.5">
    <p class="text-sm text-fg" aria-live="polite">
      <span class="text-faint">{index + 1}/{shots.length}</span>
      <span class="ml-2 font-medium">{caption(shots[index].name)}</span>
    </p>
    {#if shots.length > 1}
      <div class="flex flex-wrap gap-1.5">
        {#each shots as shot, i (shot.path)}
          <button
            type="button"
            class="h-2 w-2 rounded-full transition-colors {i === index ? 'bg-accent' : 'bg-line hover:bg-muted'}"
            aria-label="Show {caption(shot.name)}"
            aria-current={i === index}
            onclick={() => go(i)}
          ></button>
        {/each}
      </div>
    {/if}
  </div>
</section>
