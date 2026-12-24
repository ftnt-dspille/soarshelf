<script lang="ts">
  import { onMount } from 'svelte';
  import ChevronLeft from '@lucide/svelte/icons/chevron-left';
  import ChevronRight from '@lucide/svelte/icons/chevron-right';
  import X from '@lucide/svelte/icons/x';

  type Shot = { path: string; name: string; width: number; height: number };
  let { shots, interval = 5000 }: { shots: Shot[]; interval?: number } = $props();

  let index = $state(0);
  let paused = $state(false);
  let reduceMotion = $state(false);
  let spotlight: HTMLDialogElement | undefined = $state();
  let spotlightOpen = $state(false);

  /** Show the picture large over the page (a modal dialog), instead of following the link to the file. */
  function openSpotlight(i: number, e?: Event) {
    e?.preventDefault();
    index = i;
    spotlight?.showModal();
    spotlightOpen = true;
  }
  function closeSpotlight() {
    spotlight?.close();
  }

  /** "images/02-run-expanded.png" -> "Run expanded": the file name is the feature's name. */
  function caption(name: string): string {
    const base = name.split('/').pop() ?? name;
    const words = base.replace(/\.[a-z0-9]+$/i, '').replace(/^\d+[-_ ]*/, '').replace(/[-_]+/g, ' ').trim();
    return words ? words[0].toUpperCase() + words.slice(1) : base;
  }

  // The frame fits the first picture, so a wide one isn't lost between bars. Very flat ones get some height.
  const frame = $derived(Math.min(shots[0].width / shots[0].height, 2.4));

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
    if (paused || spotlightOpen || reduceMotion || shots.length < 2) return;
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
  <div class="relative flex max-h-[min(70vh,620px)] min-h-56 w-full items-center justify-center bg-surface-2" style="aspect-ratio: {frame}">
    {#each shots as shot, i (shot.path)}
      <a
        href={shot.path}
        target="_blank"
        rel="noopener"
        class="absolute inset-0 flex items-center justify-center p-2 transition-opacity duration-500 {i === index ? 'opacity-100' : 'pointer-events-none opacity-0'}"
        aria-hidden={i !== index}
        tabindex={i === index ? 0 : -1}
        title="View larger"
        onclick={(e) => openSpotlight(i, e)}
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
            class="h-2 w-2 rounded-full transition-colors {i === index ? 'bg-accent' : 'bg-faint/50 hover:bg-muted'}"
            aria-label="Show {caption(shot.name)}"
            aria-current={i === index}
            onclick={() => go(i)}
          ></button>
        {/each}
      </div>
    {/if}
  </div>
</section>

<!-- Spotlight: the picture at full size over a dimmed page. Esc, the close button or a click outside closes it. -->
<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
<dialog
  bind:this={spotlight}
  class="spotlight m-auto max-h-none max-w-none bg-transparent p-0 backdrop:bg-black/90 backdrop:backdrop-blur-sm"
  aria-label="Screenshot: {caption(shots[index].name)}"
  onclose={() => (spotlightOpen = false)}
  onclick={(e) => { if (e.target === e.currentTarget) closeSpotlight(); }}
  onkeydown={(e) => { if (e.key === 'ArrowRight') go(index + 1); else if (e.key === 'ArrowLeft') go(index - 1); }}
>
  {#if spotlightOpen}
    <figure class="flex flex-col items-center gap-3">
      <img
        src={shots[index].path}
        alt="Screenshot: {caption(shots[index].name)}"
        width={shots[index].width}
        height={shots[index].height}
        class="max-h-[85vh] max-w-[94vw] rounded-lg object-contain shadow-2xl"
      />
      <figcaption class="flex items-center gap-3 text-sm text-white">
        <span class="text-white/60">{index + 1}/{shots.length}</span>
        <span class="font-medium">{caption(shots[index].name)}</span>
        <a href={shots[index].path} target="_blank" rel="noopener" class="text-xs text-white/70 underline hover:text-white">Open image</a>
      </figcaption>
    </figure>
    {#if shots.length > 1}
      <button type="button" class="fixed left-4 top-1/2 -translate-y-1/2 rounded-full bg-white/15 p-2 text-white hover:bg-white/30" aria-label="Previous screenshot" onclick={() => go(index - 1)}>
        <ChevronLeft size={24} />
      </button>
      <button type="button" class="fixed right-4 top-1/2 -translate-y-1/2 rounded-full bg-white/15 p-2 text-white hover:bg-white/30" aria-label="Next screenshot" onclick={() => go(index + 1)}>
        <ChevronRight size={24} />
      </button>
    {/if}
    <button type="button" class="fixed right-4 top-4 rounded-full bg-white/15 p-2 text-white hover:bg-white/30" aria-label="Close" onclick={closeSpotlight}>
      <X size={22} />
    </button>
  {/if}
</dialog>
