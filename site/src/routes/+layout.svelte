<script lang="ts">
  import '@fontsource-variable/inter';
  import '@fontsource/jetbrains-mono/400.css';
  import '@fontsource/jetbrains-mono/500.css';
  import '../app.css';
  import { onMount } from 'svelte';
  import { page } from '$app/state';
  import { SITE } from '#lib/config';
  import { searchBox } from '#lib/searchBox.svelte';
  import { theme } from '#lib/theme.svelte';
  import Header from '#lib/components/Header.svelte';
  import Footer from '#lib/components/Footer.svelte';

  let { children } = $props();

  onMount(() => theme.init());

  // Cmd/Ctrl+K and "/" open the search; on browse, "/" goes to that page's own box, which filters the list.
  function onKey(e: KeyboardEvent) {
    const k = e.key.toLowerCase() === 'k' && (e.metaKey || e.ctrlKey) && !e.altKey && !e.shiftKey;
    if (!k) {
      if (e.key !== '/' || e.metaKey || e.ctrlKey || e.altKey) return;
      const t = e.target as HTMLElement | null;
      if (t && (t.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName))) return;
    }
    if (document.querySelector('dialog[open]')) return;
    e.preventDefault();
    const box = k ? null : document.querySelector<HTMLInputElement>('[data-search]');
    if (box) box.focus();
    else searchBox.show();
  }

  // The dialog's code loads the first time it is opened.
  let used = $state(false);
  $effect(() => {
    if (searchBox.open) used = true;
  });
</script>

<svelte:window onkeydown={onKey} />
<svelte:head>
  <meta name="description" content={SITE.description} />
  <meta property="og:site_name" content={SITE.name} />
  <meta name="theme-color" content={theme.palette === 'classic' ? '#0f766e' : '#f06292'} />
</svelte:head>

<a
  href="#main"
  class="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-lg focus:bg-surface focus:px-3 focus:py-2 focus:shadow-pop"
  >Skip to content</a
>
<Header />
<main id="main" class="min-h-[60vh]" data-path={page.url.pathname}>
  {@render children()}
</main>
<Footer />
{#if used}
  {#await import('#lib/components/SearchDialog.svelte') then { default: SearchDialog }}<SearchDialog />{/await}
{/if}
