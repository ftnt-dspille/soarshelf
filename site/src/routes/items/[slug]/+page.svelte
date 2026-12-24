<script lang="ts">
  import { tick } from 'svelte';
  import { browser } from '$app/env';
  import { afterNavigate } from '$app/navigation';
  import { SITE } from '#lib/config';
  import { connectorIcons, connectorLabels } from '#lib/data';
  import { CODE_TYPES, TYPE_LABEL, formatBytes, formatDate, lastChange, plural, testedHint } from '#lib/format';
  import type { ChangelogEntry, ItemDetail, SetupStep } from '#lib/types';
  import ParamList from '#lib/components/ParamList.svelte';
  import ChevronRight from '@lucide/svelte/icons/chevron-right';
  import TypePill from '#lib/components/TypePill.svelte';
  import HubBadge from '#lib/components/HubBadge.svelte';
  import TrustBadge from '#lib/components/TrustBadge.svelte';
  import CopyButton from '#lib/components/CopyButton.svelte';
  import Markdown from '#lib/components/Markdown.svelte';
  import ScreenshotCarousel from '#lib/components/ScreenshotCarousel.svelte';
  import CheckList from '#lib/components/CheckList.svelte';
  import PackContents from '#lib/components/PackContents.svelte';
  import ReportDialog from '#lib/components/ReportDialog.svelte';
  import Download from '@lucide/svelte/icons/download';
  import Code from '@lucide/svelte/icons/code';
  import TriangleAlert from '@lucide/svelte/icons/triangle-alert';
  import Info from '@lucide/svelte/icons/info';
  import Plug from '@lucide/svelte/icons/plug';
  import SlidersHorizontal from '@lucide/svelte/icons/sliders-horizontal';
  import Package from '@lucide/svelte/icons/package';
  import Database from '@lucide/svelte/icons/database';
  import Upload from '@lucide/svelte/icons/upload';
  import Zap from '@lucide/svelte/icons/zap';
  import LayoutDashboard from '@lucide/svelte/icons/layout-dashboard';
  import SquarePlus from '@lucide/svelte/icons/square-plus';
  import ExternalLink from '@lucide/svelte/icons/external-link';
  import BadgeCheck from '@lucide/svelte/icons/badge-check';
  import FlaskConical from '@lucide/svelte/icons/flask-conical';
  import GitFork from '@lucide/svelte/icons/git-fork';
  import Library from '@lucide/svelte/icons/library';
  import type { Component } from 'svelte';

  let { data } = $props();
  const item = $derived(data.item);
  // The best test of this version, and any of an older one (shown so it's clear what wasn't retested).
  const current = $derived((item.tests ?? []).filter((t) => t.current));
  const best = $derived(current.find((t) => t.result === 'ran') ?? current[0]);
  const older = $derived((item.tests ?? []).find((t) => !t.current));
  // Authors are GitHub accounts; only link a login GitHub could actually have.
  const githubUrl = $derived(
    /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$/.test(item.author.github) ? `https://github.com/${item.author.github}` : null
  );

  // Maintainers may update the item in place; they are listed after the author.
  const loginUrl = (login: string) =>
    /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$/.test(login) ? `https://github.com/${login}` : null;

  // Downloads always serve the current version, and only it: older files are not kept,
  // because an update may have replaced a version that had a problem. So before saving,
  // check the live version, and if it moved on since this page was opened, say so
  // instead of handing over a file that differs from what the page shows.
  let newer = $state<ItemDetail | null>(null);
  let gone = $state(false);
  let checking = $state(false);
  $effect(() => {
    void item.slug;
    newer = null;
    gone = false;
  });

  function save(d: NonNullable<ItemDetail['download']>) {
    const a = document.createElement('a');
    a.href = d.path;
    a.download = d.filename;
    document.body.append(a);
    a.click();
    a.remove();
  }

  async function download(e: MouseEvent) {
    if (!item.download || checking) return;
    e.preventDefault();
    checking = true;
    let latest: ItemDetail | null = null;
    try {
      const res = await fetch(`/data/items/${item.slug}.json`, { cache: 'no-store' });
      if (res.status === 404) gone = true;
      else if (res.ok) {
        const body = (await res.json()) as ItemDetail;
        // Only trust a reply that is this item with a download of its own.
        if (body?.slug === item.slug && body.download?.path?.startsWith('/downloads/')) latest = body;
      }
    } catch {
      // Offline or blocked: fall back to the file this page lists.
    } finally {
      checking = false;
    }
    if (gone) return;
    if (latest && latest.version !== item.version) {
      newer = latest;
      return;
    }
    save(item.download);
  }
  const labels = $derived(connectorLabels(item.page));
  const icons = $derived(connectorIcons(item.page));
  const useCases = $derived(item.page.useCases);

  type Tab = 'overview' | 'contents' | 'playbooks' | 'setup' | 'dependencies' | 'checks';
  const issues = $derived(item.checks.filter((c) => c.severity === 'warn' || c.severity === 'block').length);
  const playbookTotal = $derived(item.collections.reduce((n, c) => n + c.playbooks.length, 0));
  const tabs = $derived(
    [
      { id: 'overview' as Tab, label: 'Overview', badge: null },
      item.inside ? { id: 'contents' as Tab, label: 'Contents', badge: null } : null,
      playbookTotal ? { id: 'playbooks' as Tab, label: 'Playbooks', badge: String(playbookTotal) } : null,
      { id: 'setup' as Tab, label: 'Setup', badge: String(item.setup.length) },
      { id: 'dependencies' as Tab, label: 'Dependencies', badge: null },
      { id: 'checks' as Tab, label: 'Checks', badge: issues ? String(issues) : null }
    ].filter((t) => t !== null)
  );

  // The viewer is about half of this page's code, so it loads with the Playbooks tab (or when a pointer nears it).
  const loadViewer = () => import('#lib/components/PlaybookViewer.svelte');

  let tab = $state<Tab>('overview');
  // Which playbook the viewer opens on; set by links like #playbooks/0:2 (collection:playbook).
  let pbKey = $state<string | null>(null);
  // And which step it selects: #playbooks/0:2/<step id>.
  let stepId = $state<string | null>(null);
  let done = $state<Record<number, boolean>>({});

  // Tab ↔ #hash so a tab can be linked directly.
  function fromHash() {
    const [h, key, step] = location.hash.slice(1).split('/') as [Tab | 'action', string | undefined, string | undefined];
    if (tabs.some((t) => t.id === h)) tab = h as Tab;
    // #action/<operation>: one operation of a connector, opened in its list (the site search links here).
    openOp = (h === 'action' && item.operations?.find((o) => encodeURIComponent(o.operation) === key)?.operation) || null;
    if (openOp) {
      tab = 'overview';
      opFilter = '';
      const id = `action-${openOp}`;
      void tick().then(() => document.getElementById(id)?.scrollIntoView({ block: 'center' }));
    }
    if (h === 'playbooks' && key && /^\d+:\d+$/.test(key)) {
      pbKey = key;
      const id = step ? decodeURIComponent(step) : '';
      stepId = /^[\w-]{1,80}$/.test(id) ? id : null;
      // A link to one step should land on the graph, not the page header.
      if (stepId) requestAnimationFrame(() => document.getElementById('panel')?.scrollIntoView({ block: 'start' }));
    }
  }
  // The search moves here without a hashchange event; a hash typed by hand comes without a navigation.
  afterNavigate(fromHash);
  $effect(() => {
    addEventListener('hashchange', fromHash);
    return () => removeEventListener('hashchange', fromHash);
  });
  function pick(t: Tab) {
    tab = t;
    history.replaceState(history.state, '', t === 'overview' ? location.pathname : `#${t}`);
  }
  // The open playbook and step, kept in the address bar so it can be copied as a link.
  function viewing(key: string, step: string | null) {
    pbKey = key;
    stepId = step;
    if (tab !== 'playbooks') return;
    const hash = `#playbooks/${key}${step ? `/${encodeURIComponent(step)}` : ''}`;
    if (location.hash !== hash) history.replaceState(history.state, '', hash);
  }
  function onTabKey(e: KeyboardEvent) {
    const i = tabs.findIndex((t) => t.id === tab);
    const n = e.key === 'ArrowRight' ? i + 1 : e.key === 'ArrowLeft' ? i - 1 : null;
    if (n === null) return;
    e.preventDefault();
    const next = tabs[(n + tabs.length) % tabs.length];
    pick(next.id);
    document.getElementById(`tab-${next.id}`)?.focus();
  }

  const missing = $derived(item.dependencies.connectors.filter((c) => c.hub === 'missing'));
  /** The widget that installs items from this site. */
  const UPDATER = 'soarshelf-updater';
  // Of those, the ones published here (the page links to them) and the ones a visitor has to find elsewhere.
  const onShelf = $derived(missing.flatMap((c) => item.page.onShelf[c.name] ?? []));
  const elsewhere = $derived(missing.filter((c) => !item.page.onShelf[c.name]));
  const ext = $derived(item.download?.filename.split('.').pop()?.toUpperCase() ?? '');
  // Connectors and widgets: the site lists their manifest; the code lives at the source.
  const isCode = $derived(CODE_TYPES.has(item.type));
  const source = $derived(item.source && /^https:\/\//.test(item.source) ? item.source : null);
  // A GitHub source repo keeps the full release notes: link them under the changelog.
  const releasesUrl = $derived(source && /^https:\/\/github\.com\/[^/]+\/[^/]+\/?$/.test(source) ? source.replace(/\/$/, '') + '/releases' : null);
  // An enhanced fork's added operations, keyed for the Operations list markers.
  const forkAdded = $derived(new Set((item.enhanced?.added ?? []).map((a) => a.name)));

  const STEP_ICON: Record<SetupStep['kind'], Component> = {
    'install-connector': Plug,
    'configure-connector': SlidersHorizontal,
    'install-widget': LayoutDashboard,
    'place-widget': SquarePlus,
    'install-pack': Package,
    'custom-module': Database,
    import: Upload,
    activate: Zap,
    note: Info
  };

  const HUB_DEP: Record<string, { label: string; tone: string }> = {
    available: { label: 'On Content Hub', tone: 'text-ok bg-ok-soft' },
    'version-mismatch': { label: 'Version differs', tone: 'text-info bg-info-soft' },
    missing: { label: 'Not on Content Hub', tone: 'text-warn bg-warn-soft' }
  };

  let opFilter = $state('');
  let openOp = $state<string | null>(null);
  // An enhanced fork can add dozens of operations: show a handful as chips, the rest on request.
  const FORK_CHIPS = 10;
  let showAllAdded = $state(false);
  $effect(() => {
    void item.slug;
    opFilter = '';
    showAllOps = false;
    showAllAdded = false;
  });
  // A long operation list starts collapsed to its first few rows; a filter or the toggle opens it all.
  const OPS_COLLAPSED = 12;
  let showAllOps = $state(false);
  const shownOps = $derived.by(() => {
    const q = opFilter.trim().toLowerCase();
    const ops = item.operations ?? [];
    if (!q) return showAllOps || openOp ? ops : ops.slice(0, OPS_COLLAPSED);
    return ops.filter((o) =>
      [o.title, o.operation, o.description, ...(o.parameters ?? []).map((p) => p.title)].some((s) => s?.toLowerCase().includes(q))
    );
  });
  // Marking every row "fork addition" is noise when most of the list is new; the fork box above lists them.
  const markForkRows = $derived(forkAdded.size * 2 <= (item.operations?.length ?? 0));
</script>

<svelte:head>
  <title>{item.title} · {SITE.name}</title>
  <meta name="description" content={item.summary} />
  <meta property="og:title" content={item.title} />
  <meta property="og:description" content={item.summary} />
  <meta property="og:type" content="website" />
  <meta property="og:url" content="{SITE.url}/items/{item.slug}" />
  <meta property="og:image" content="{SITE.url}/preview/{item.slug}.png" />
  <meta property="og:image:width" content="1200" />
  <meta property="og:image:height" content="630" />
  <meta name="twitter:card" content="summary_large_image" />
</svelte:head>


<div class="border-b border-line">
  <div class="mx-auto max-w-7xl px-4 pt-8 pb-8 sm:px-6">
    <nav class="flex items-center gap-1.5 text-sm text-faint" aria-label="Breadcrumb">
      <a href="/browse" class="hover:text-fg">Browse</a><span aria-hidden="true">/</span>
      <a href="/browse?type={item.type}" class="hover:text-fg">{TYPE_LABEL[item.type]}s</a>
    </nav>

    <div class="mt-5 grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_320px] lg:items-start">
      <div class="min-w-0">
        <div class="flex flex-wrap items-center gap-2">
          <TypePill type={item.type} />
          {#if item.tested?.result === 'ran'}
            <a href="#tested" class="inline-flex items-center gap-1 rounded-md bg-accent-soft px-2 py-0.5 text-xs font-medium text-accent-text hover:underline" title={testedHint(item.tested)}><BadgeCheck size={13} aria-hidden="true" />Verified on {item.tested.platform}</a>
          {/if}
          <HubBadge status={item.hubStatus} />
          {#if item.hasCode}
            <span class="inline-flex items-center gap-1 rounded-md bg-surface-2 px-2 py-0.5 text-xs font-medium text-muted"><Code size={13} aria-hidden="true" />Contains code</span>
          {/if}
        </div>
        {#if item.displayName && item.displayName !== item.title}
          <p class="mt-4 flex items-center gap-2.5 text-lg font-semibold tracking-tight text-accent-text">{#if (item.type === 'widget' || item.type === 'connector') && item.icon}<img style:view-transition-name="item-logo" src={item.icon} alt="" width="32" height="32" class="size-8 shrink-0 rounded-[7px] object-contain" />{/if}{item.displayName}</p>
          <h1 style:view-transition-name="item-title" class="mt-1 text-3xl font-semibold tracking-tight text-balance sm:text-4xl">{item.title}</h1>
        {:else}
          <h1 style:view-transition-name="item-title" class="mt-4 flex items-center gap-3 text-3xl font-semibold tracking-tight text-balance sm:text-4xl">{#if (item.type === 'widget' || item.type === 'connector') && item.icon}<img style:view-transition-name="item-logo" src={item.icon} alt="" width="40" height="40" class="size-10 shrink-0 rounded-[9px] object-contain" />{/if}{item.title}</h1>
        {/if}
        <p class="mt-3 max-w-2xl text-base text-muted sm:text-lg">{item.summary}</p>
        <div class="mt-5 flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-muted">
          <span class="inline-flex items-center gap-2">{#if githubUrl}<a href={githubUrl} target="_blank" rel="noopener noreferrer nofollow" class="font-medium text-fg hover:text-accent-text hover:underline" title="{item.author.github} on GitHub">@{item.author.github}</a>{:else}<span class="font-medium text-fg">@{item.author.github}</span>{/if}<TrustBadge trust={item.author.trust} /></span>
          {#if item.maintainers?.length}
            <span class="inline-flex flex-wrap items-center gap-x-3 gap-y-1">Maintained by {#each item.maintainers as m, i}{#if i}<span aria-hidden="true">,</span>{/if}<span class="inline-flex items-center gap-1.5">{#if loginUrl(m.github)}<a href={loginUrl(m.github)} target="_blank" rel="noopener noreferrer nofollow" class="font-medium text-fg hover:text-accent-text hover:underline">@{m.github}</a>{:else}<span class="font-medium text-fg">@{m.github}</span>{/if}<TrustBadge trust={m.trust} /></span>{/each}</span>
          {/if}
          <span>v{item.version}</span>
          {#if item.minVersion}<span>Platform {item.minVersion}+</span>{/if}
          <span>Published {formatDate(item.published)}</span>
          {#if lastChange(item).kind === 'updated'}<span>Updated {formatDate(lastChange(item).date)}</span>{/if}
        </div>
      </div>

      <div class="rounded-xl border border-line bg-surface p-5 shadow-card">
        {#if isCode && item.download}
          <a
            href={item.download.path}
            download={item.download.filename}
            onclick={download}
            aria-busy={checking}
            class="flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-accent text-sm font-medium text-accent-fg transition hover:bg-accent-hover"
          >
            <Download size={17} aria-hidden="true" />Download .tgz · {formatBytes(item.download.bytes)}
          </a>
          <p class="mt-3 truncate font-mono text-xs text-faint" title={item.download.filename}>{item.download.filename}</p>
          <div class="mt-1 flex items-center gap-1">
            <span class="min-w-0 flex-1 truncate font-mono text-xs text-faint" title="SHA-256 {item.download.sha256}">sha256:{item.download.sha256}</span>
            <CopyButton value={item.download.sha256} label="Copy SHA-256" />
          </div>
          {#if source}
            <a href={source} target="_blank" rel="noopener noreferrer nofollow" class="mt-3 inline-flex items-center gap-1.5 text-xs font-medium text-accent-text hover:underline">
              <ExternalLink size={13} aria-hidden="true" />Source repository
            </a>
          {/if}
          <p class="mt-3 border-t border-line pt-3 text-xs leading-relaxed text-muted">
            Community code that runs on your platform. A maintainer reviewed this exact source; the download is rebuilt from it.
            Follow the
            <button type="button" class="font-medium text-accent-text hover:underline" onclick={() => pick('setup')}>setup steps</button> to install it.
          </p>
        {:else if isCode}
          {#if source}
            <a
              href={source}
              target="_blank"
              rel="noopener noreferrer nofollow"
              class="flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-accent text-sm font-medium text-accent-fg transition hover:bg-accent-hover"
            >
              <ExternalLink size={17} aria-hidden="true" />View source
            </a>
            <p class="mt-3 truncate font-mono text-xs text-faint" title={source}>{source.replace(/^https:\/\//, '')}</p>
          {/if}
          <p class="mt-3 border-t border-line pt-3 text-xs leading-relaxed text-muted">
            {TYPE_LABEL[item.type]} code runs on your platform and is <strong class="font-medium text-fg">not hosted here</strong>. Review it at the
            source, then follow the
            <button type="button" class="font-medium text-accent-text hover:underline" onclick={() => pick('setup')}>setup steps</button>.
          </p>
        {:else if item.download}
          <a
            href={item.download.path}
            download={item.download.filename}
            onclick={download}
            aria-busy={checking}
            class="flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-accent text-sm font-medium text-accent-fg transition hover:bg-accent-hover"
          >
            <Download size={17} aria-hidden="true" />Download {ext} · {formatBytes(item.download.bytes)}
          </a>
          <p class="mt-3 truncate font-mono text-xs text-faint" title={item.download.filename}>{item.download.filename}</p>
          <div class="mt-1 flex items-center gap-1">
            <span class="min-w-0 flex-1 truncate font-mono text-xs text-faint" title="SHA-256 {item.download.sha256}">sha256:{item.download.sha256}</span>
            <CopyButton value={item.download.sha256} label="Copy SHA-256" />
          </div>
          <p class="mt-3 border-t border-line pt-3 text-xs leading-relaxed text-muted">
            Sanitized by the pipeline and shipped <strong class="font-medium text-fg">inactive</strong>. Follow the
            <button type="button" class="font-medium text-accent-text hover:underline" onclick={() => pick('setup')}>setup steps</button> before turning it on.
          </p>
        {/if}
        {#if newer}
          <div role="status" class="mt-3 rounded-lg bg-info-soft p-3 text-xs leading-relaxed text-fg">
            <p>
              <strong class="font-semibold">v{newer.version}</strong> was published after you opened this page{#if newer.lastChange?.notes}:
                <span class="text-muted">{newer.lastChange.notes}</span>{:else}.{/if}
            </p>
            <p class="mt-1 text-muted">Only the latest version is available. v{item.version} is no longer offered.</p>
            <div class="mt-2 flex flex-wrap gap-x-4 gap-y-1">
              {#if newer.download}
                <button type="button" class="font-medium text-accent-text hover:underline" onclick={() => newer?.download && save(newer.download)}>Download v{newer.version}</button>
              {/if}
              <button type="button" class="font-medium text-accent-text hover:underline" onclick={() => location.reload()}>Reload this page</button>
            </div>
          </div>
        {:else if gone}
          <p role="status" class="mt-3 rounded-lg bg-surface-2 p-3 text-xs text-muted">This item was removed after you opened the page, so it can no longer be downloaded.</p>
        {/if}
      </div>
    </div>
  </div>

  <div class="mx-auto max-w-7xl px-4 sm:px-6">
    <div role="tablist" aria-label="Item sections" tabindex="-1" class="-mb-px flex gap-1 overflow-x-auto [scrollbar-width:none]" onkeydown={onTabKey}>
      {#each tabs as t (t.id)}
        <button
          type="button"
          role="tab"
          id="tab-{t.id}"
          aria-selected={tab === t.id}
          aria-controls="panel"
          tabindex={tab === t.id ? 0 : -1}
          onclick={() => pick(t.id)}
          onpointerenter={t.id === 'playbooks' ? () => void loadViewer().catch(() => {}) : undefined}
          class="inline-flex shrink-0 items-center gap-2 border-b-2 px-3 py-3 text-sm font-medium transition {tab === t.id
            ? 'border-accent text-fg'
            : 'border-transparent text-muted hover:text-fg'}"
        >
          {t.label}
          {#if t.badge}
            <span class="rounded-full px-1.5 text-[11px] tabular-nums {t.id === 'checks' ? 'bg-warn-soft text-warn' : 'bg-surface-2 text-muted'}">{t.badge}</span>
          {/if}
        </button>
      {/each}
    </div>
  </div>
</div>

{#snippet viewerNote(text: string)}
  <div class="grid h-[540px] place-items-center rounded-xl border border-line bg-surface text-sm text-faint">{text}</div>
{/snippet}

<div id="panel" role="tabpanel" aria-labelledby="tab-{tab}" class="mx-auto max-w-7xl scroll-mt-16 px-4 pt-8 sm:px-6">
  {#if tab === 'overview'}
    <div class="grid grid-cols-1 gap-10 lg:grid-cols-[minmax(0,1fr)_320px]">
      <div class="min-w-0 space-y-6">
        {#if onShelf.length}
          <div class="flex gap-3 rounded-xl border border-info/30 bg-info-soft p-4">
            <Plug size={18} class="mt-0.5 shrink-0 text-info" aria-hidden="true" />
            <div class="text-sm">
              <p class="font-semibold text-info">Needs {onShelf.length === 1 ? 'a connector' : `${onShelf.length} connectors`} from {SITE.name}</p>
              <p class="mt-1 text-muted">
                Not on the Content Hub, but published here. Install first:
                {#each onShelf as s, i (s.slug)}<a href="/items/{s.slug}" class="font-medium text-accent-text hover:underline">{s.title}</a>{i < onShelf.length - 1 ? ', ' : '.'}{/each}
              </p>
            </div>
          </div>
        {/if}
        {#if elsewhere.length}
          <div class="flex gap-3 rounded-xl border border-warn/30 bg-warn-soft p-4">
            <TriangleAlert size={18} class="mt-0.5 shrink-0 text-warn" aria-hidden="true" />
            <div class="text-sm">
              <p class="font-semibold text-warn">Needs a connector that isn't on the Content Hub</p>
              <p class="mt-1 text-muted">
                {#each elsewhere as m, i (m.name)}<code class="font-mono text-fg">{m.name}</code>{i < elsewhere.length - 1 ? ', ' : ''}{/each}
                - you'll need to obtain this custom connector (or build an equivalent) before it will run.
              </p>
            </div>
          </div>
        {/if}
        {#if item.enhanced}
          {@const en = item.enhanced}
          <div class="rounded-xl border border-line bg-surface-2/40 p-5">
            <h2 class="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-faint">
              <GitFork size={13} aria-hidden="true" />Fork of a Content Hub connector
            </h2>
            <p class="mt-2.5 text-sm text-fg">
              An enhanced copy of <strong>{en.label}</strong>
              <code class="rounded bg-surface px-1 py-0.5 font-mono text-xs text-muted">{en.connector}</code>
              {#if en.hubVersion}<span class="text-muted">v{en.hubVersion}</span>{/if}{#if en.url}
                <a href={en.url} target="_blank" rel="noopener noreferrer nofollow" class="ml-1 inline-flex items-center gap-1 font-medium text-accent-text hover:underline">Original's documentation<ExternalLink size={11} aria-hidden="true" /></a>
              {/if}
            </p>
            {#if en.added.length}
              <p class="mt-3 text-xs text-faint">Operations this fork adds over the original <span class="font-normal">{en.added.length} of {en.added.length + en.hubCount - en.removed.length} total</span></p>
              <ul class="mt-1.5 flex flex-wrap gap-1.5">
                {#each showAllAdded ? en.added : en.added.slice(0, FORK_CHIPS) as a (a.name)}
                  <li class="rounded-md bg-accent-soft px-2 py-0.5 text-xs text-accent-text" title="In this fork, not in the Content Hub original">{a.title || a.name}</li>
                {/each}
                {#if en.added.length > FORK_CHIPS}
                  <li>
                    <button type="button" class="rounded-md border border-line px-2 py-0.5 text-xs font-medium text-accent-text hover:bg-surface" aria-expanded={showAllAdded} onclick={() => (showAllAdded = !showAllAdded)}>
                      {showAllAdded ? 'Show fewer' : `Show all ${en.added.length}`}
                    </button>
                  </li>
                {/if}
              </ul>
            {/if}
            {#if en.removed.length}
              <p class="mt-3 text-xs text-faint">Operations the original has but this fork drops</p>
              <ul class="mt-1.5 flex flex-wrap gap-1.5">
                {#each en.removed as r (r)}
                  <li class="rounded-md bg-warn-soft px-2 py-0.5 font-mono text-xs text-warn">{r}</li>
                {/each}
              </ul>
            {/if}
            {#if !en.added.length && !en.removed.length}
              <p class="mt-3 text-sm text-muted">The operation list matches the Content Hub original exactly, so anything this fork changes lives below the operation level.</p>
            {/if}
            {#if en.changes}
              <p class="mt-3 border-t border-line pt-3 text-sm text-muted"><span class="font-medium text-fg">What the author changed:</span> {en.changes}</p>
            {/if}
            <p class="mt-3 text-xs leading-relaxed text-faint">
              {#if en.sameName}
                Keeps the original's machine name, so importing this <em>upgrades</em> the Content Hub connector in place and existing configurations survive.
              {:else}
                Installs under its own machine name alongside the original: playbook steps that call the Content Hub original keep using it until you switch them to this fork.
              {/if}
              Differences are re-measured against the current Content Hub index at every site build, so this stays truthful as the original moves.
            </p>
          </div>
        {/if}
        {#if item.screenshots?.length}
          <ScreenshotCarousel shots={item.screenshots} />
        {/if}
        <Markdown source={item.description} />
        {#if item.widget}
          <div class="rounded-xl border border-line p-5">
            <h2 class="text-sm font-semibold">{item.widget.title}</h2>
            {#if item.widget.subTitle}<p class="mt-1 text-sm text-muted">{item.widget.subTitle}</p>{/if}
            <dl class="mt-4 grid grid-cols-1 gap-4 text-sm sm:grid-cols-2">
              {#if item.widget.pages.length}
                <div>
                  <dt class="text-xs text-faint">Works on</dt>
                  <dd class="mt-1.5 flex flex-wrap gap-1.5">{#each item.widget.pages as pg (pg)}<span class="rounded-md bg-surface-2 px-2 py-0.5 text-xs text-muted">{pg}</span>{/each}</dd>
                </div>
              {/if}
              {#if item.widget.compatibility.length}
                <div>
                  <dt class="text-xs text-faint">Tested on platform</dt>
                  <dd class="mt-1.5 flex flex-wrap gap-1.5">{#each item.widget.compatibility as v (v)}<span class="rounded-md bg-surface-2 px-2 py-0.5 font-mono text-xs text-muted">{v}</span>{/each}</dd>
                </div>
              {/if}
              <div><dt class="text-xs text-faint">Widget name</dt><dd class="mt-1 font-mono text-xs">{item.widget.name}</dd></div>
              <div><dt class="text-xs text-faint">Version</dt><dd class="mt-1 font-mono text-xs">{item.widget.version}</dd></div>
            </dl>
          </div>
        {/if}
        {#if item.type === 'connector' && item.configuration?.length}
          <details class="group overflow-hidden rounded-xl border border-line">
            <summary class="flex cursor-pointer list-none items-center gap-2 px-5 py-3 hover:bg-surface-2 [&::-webkit-details-marker]:hidden">
              <ChevronRight size={14} class="shrink-0 text-faint transition group-open:rotate-90" aria-hidden="true" />
              <h2 class="text-sm font-semibold">Configuration <span class="font-normal text-faint">· {item.configuration.length} field{item.configuration.length === 1 ? '' : 's'}</span></h2>
              <span class="ml-auto hidden truncate text-xs text-faint sm:block">{item.configuration.map((f) => f.title).join(', ')}</span>
            </summary>
            <div class="border-t border-line px-5 py-4 text-sm"><ParamList params={item.configuration} /></div>
          </details>
        {/if}
        {#if item.type === 'connector' && item.operations?.length}
          <div class="overflow-hidden rounded-xl border border-line">
            <div class="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-3">
              <h2 class="text-sm font-semibold">Operations <span class="font-normal text-faint">· {item.operations.length}</span></h2>
              {#if item.operations.length > 6}
                <input
                  type="search"
                  bind:value={opFilter}
                  placeholder="Filter operations"
                  aria-label="Filter operations"
                  class="h-8 w-full rounded-lg border border-line bg-surface px-2.5 text-sm placeholder:text-faint sm:w-56"
                />
              {/if}
            </div>
            <ul class="divide-y divide-line">
              {#each shownOps as op (op.operation)}
                <li id="action-{op.operation}">
                  <details class="group" open={openOp === op.operation}>
                    <summary class="flex cursor-pointer list-none items-baseline gap-3 px-5 py-2.5 text-sm hover:bg-surface-2 [&::-webkit-details-marker]:hidden">
                      <ChevronRight size={14} class="shrink-0 translate-y-0.5 text-faint transition group-open:rotate-90" aria-hidden="true" />
                      <span class="min-w-0 flex-1 truncate">{op.title ?? op.operation}</span>
                      {#if markForkRows && forkAdded.has(op.operation)}<span class="shrink-0 rounded-md bg-accent-soft px-1.5 py-0.5 text-[11px] font-medium text-accent-text">fork addition</span>{/if}
                      {#if op.parameters?.length}<span class="shrink-0 text-xs text-faint">{op.parameters.length} param{op.parameters.length === 1 ? '' : 's'}</span>{/if}
                      <code class="hidden shrink-0 font-mono text-xs text-faint sm:inline">{op.operation}</code>
                    </summary>
                    <div class="space-y-4 border-t border-line bg-surface-2/40 px-5 py-4 text-sm">
                      <code class="font-mono text-xs text-faint sm:hidden">{op.operation}</code>
                      {#if op.description}<p class="text-muted">{op.description}</p>{/if}
                      {#if op.parameters?.length}
                        <ParamList params={op.parameters} />
                      {:else}
                        <p class="text-faint">No parameters.</p>
                      {/if}
                      {#if op.output?.length}
                        <div class="flex flex-wrap items-center gap-1 text-xs">
                          <span class="text-faint">Returns</span>
                          {#each op.output as k (k)}<code class="rounded bg-surface-2 px-1.5 py-0.5 font-mono text-muted">{k}</code>{/each}
                        </div>
                      {/if}
                    </div>
                  </details>
                </li>
              {:else}
                <li class="px-5 py-4 text-sm text-faint">No operation matches “{opFilter}”.</li>
              {/each}
            </ul>
            {#if !opFilter.trim() && item.operations.length > OPS_COLLAPSED}
              <button
                type="button"
                class="w-full border-t border-line px-5 py-2.5 text-sm font-medium text-accent-text hover:bg-surface-2"
                aria-expanded={showAllOps || !!openOp}
                onclick={() => {
                  showAllOps = !(showAllOps || openOp);
                  openOp = null;
                }}
              >
                {showAllOps || openOp ? 'Show fewer operations' : `Show all ${item.operations.length} operations`}
              </button>
            {/if}
          </div>
        {/if}
      </div>
      <aside class="space-y-6 text-sm">
        {#if item.type === 'playbook' || item.type === 'solution-pack' || item.type === 'connector'}
          <div id="tested" class="scroll-mt-20 rounded-xl border p-4 {best?.result === 'ran' ? 'border-accent/40 bg-accent-soft/40' : 'border-line'}">
            <h2 class="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-faint">
              <FlaskConical size={13} aria-hidden="true" />Verification
            </h2>
            {#if best}
              <p class="mt-2 flex items-start gap-1.5 font-medium {best.result === 'ran' ? 'text-accent-text' : 'text-fg'}">
                {#if best.result === 'ran'}<BadgeCheck size={16} class="mt-px shrink-0" aria-hidden="true" />{/if}
                {best.result === 'ran' ? 'Verified: ran end to end' : 'Imports cleanly'} on FortiSOAR {best.platform}
              </p>
              {#if best.notes}<p class="mt-1.5 text-muted">{best.notes}</p>{/if}
              {#if best.playbooks.length}
                <details class="mt-2">
                  <summary class="cursor-pointer text-xs text-accent-text">{best.playbooks.length === 1 ? 'Playbook run' : `${best.playbooks.length} playbooks run`}</summary>
                  <ul class="mt-1.5 list-disc space-y-0.5 pl-4 text-xs text-muted">
                    {#each best.playbooks as n (n)}<li>{n}</li>{/each}
                  </ul>
                </details>
              {/if}
              {#if best.result === 'imported'}
                <p class="mt-1.5 text-xs text-faint">Not run there: it needs integrations or records we don't test against.</p>
              {/if}
            {:else if older}
              <p class="mt-2 text-muted">v{older.version} {older.result === 'ran' ? 'ran end to end' : 'imported cleanly'} on FortiSOAR {older.platform}. The current file hasn't been verified yet.</p>
            {:else}
              <p class="mt-2 text-muted">Not verified yet.</p>
            {/if}
            <a href="/guide#tested" class="mt-2 inline-block text-xs text-accent-text hover:underline">How we verify</a>
          </div>
        {/if}
        {#if item.type === 'connector' && item.quality?.needsUseCasePlaybooks}
          {@const q = item.quality}
          <div class="rounded-xl border border-line p-4">
            <h2 class="text-xs font-semibold uppercase tracking-wider text-faint">Needs use-case playbooks</h2>
            <p class="mt-2 text-muted">
              {q.playbooks.useCase === 0
                ? 'No use-case playbooks yet: a use-case playbook chains several operations into one workflow.'
                : `${plural(q.playbooks.useCase, 'use-case playbook')} among the ${item.operations?.length ?? 0} operations — a use-case playbook chains several into one workflow.`}
            </p>
            <p class="mt-1.5 text-xs tabular-nums text-faint">Use case / wrapper / ingestion: {q.playbooks.useCase} / {q.playbooks.wrappers} / {q.playbooks.ingestion}</p>
            <a href="/guide#contributing" class="mt-2 inline-block text-xs text-accent-text hover:underline">Add one</a>
          </div>
        {/if}
        {#if item.page.inCollections.length}
          <div>
            <h2 class="text-xs font-semibold uppercase tracking-wider text-faint">In collections</h2>
            <ul class="mt-2.5 space-y-1.5">
              {#each item.page.inCollections as c (c.slug)}
                <li><a href="/collections/{c.slug}" class="inline-flex items-center gap-1.5 text-accent-text hover:underline"><Library size={13} aria-hidden="true" />{c.title}</a></li>
              {/each}
            </ul>
          </div>
        {/if}
        {#if item.connectors.length}
          <div>
            <h2 class="text-xs font-semibold uppercase tracking-wider text-faint">Connectors</h2>
            <div class="mt-2.5 flex flex-wrap gap-1.5">
              {#each item.connectors as c (c)}
                <a href="/browse?conn={c}" class="rounded-full border border-line px-2.5 py-1 text-xs text-muted hover:border-line-strong hover:text-fg">{labels.get(c) ?? c}</a>
              {/each}
            </div>
          </div>
        {/if}
        {#if item.triggers.length}
          <div>
            <h2 class="text-xs font-semibold uppercase tracking-wider text-faint">Triggers</h2>
            <div class="mt-2.5 flex flex-wrap gap-1.5">
              {#each item.triggers as t (t)}<span class="inline-flex items-center gap-1 rounded-md bg-surface-2 px-2 py-1 text-xs text-muted"><Zap size={12} style="color: var(--fam-trigger)" aria-hidden="true" />{t}</span>{/each}
            </div>
          </div>
        {/if}
        {#if useCases.length}
          <div>
            <h2 class="text-xs font-semibold uppercase tracking-wider text-faint">Use cases</h2>
            <ul class="mt-2.5 space-y-1.5">
              {#each useCases as u (u.id)}<li><a href="/browse?uc={u.id}" class="text-accent-text hover:underline">{u.label}</a></li>{/each}
            </ul>
          </div>
        {/if}
        {#if item.tags.length}
          <div>
            <h2 class="text-xs font-semibold uppercase tracking-wider text-faint">Tags</h2>
            <div class="mt-2.5 flex flex-wrap gap-1.5">
              {#each item.tags as t (t)}<a href="/browse?q={encodeURIComponent(t)}" class="rounded-md bg-surface-2 px-2 py-1 font-mono text-xs text-muted hover:text-fg">#{t}</a>{/each}
            </div>
          </div>
        {/if}
        <dl class="grid grid-cols-2 gap-3 rounded-xl border border-line p-4">
          {#if item.type === 'connector'}
            <div><dt class="text-xs text-faint">Operations</dt><dd class="mt-0.5 font-semibold tabular-nums">{item.operations?.length ?? 0}</dd></div>
            <div><dt class="text-xs text-faint">Version</dt><dd class="mt-0.5 font-semibold tabular-nums">{item.version}</dd></div>
          {:else if item.type === 'widget'}
            <div><dt class="text-xs text-faint">Pages</dt><dd class="mt-0.5 font-semibold tabular-nums">{item.widget?.pages.length ?? 0}</dd></div>
            <div><dt class="text-xs text-faint">Version</dt><dd class="mt-0.5 font-semibold tabular-nums">{item.version}</dd></div>
          {:else}
            <div><dt class="text-xs text-faint">Playbooks</dt><dd class="mt-0.5 font-semibold tabular-nums">{item.playbookCount}</dd></div>
            <div><dt class="text-xs text-faint">Steps</dt><dd class="mt-0.5 font-semibold tabular-nums">{item.stepCount}</dd></div>
          {/if}
          <div><dt class="text-xs text-faint">Checks</dt><dd class="mt-0.5 font-semibold tabular-nums">{item.checks.length}</dd></div>
          <div><dt class="text-xs text-faint">To review</dt><dd class="mt-0.5 font-semibold tabular-nums">{issues}</dd></div>
        </dl>
        {#if item.changelog?.length}
          <div>
            <h2 class="text-xs font-semibold uppercase tracking-wider text-faint">Changelog</h2>
            {#snippet entry(e: ChangelogEntry)}
              <li>
                <p class="flex items-baseline justify-between gap-2"><span class="font-mono text-xs font-semibold">v{e.version}</span>{#if e.date}<span class="text-xs text-faint">{formatDate(e.date)}</span>{/if}</p>
                <p class="mt-0.5 whitespace-pre-line text-muted">{e.notes}</p>
              </li>
            {/snippet}
            <ol class="mt-2.5 space-y-2.5 text-sm">
              {#each item.changelog.slice(0, 5) as e (e.version)}{@render entry(e)}{/each}
            </ol>
            {#if item.changelog.length > 5}
              <details class="mt-2.5 text-sm">
                <summary class="cursor-pointer text-xs text-accent-text">Older versions ({item.changelog.length - 5})</summary>
                <ol class="mt-2.5 space-y-2.5">
                  {#each item.changelog.slice(5) as e (e.version)}{@render entry(e)}{/each}
                </ol>
              </details>
            {/if}
            {#if releasesUrl}
              <a class="mt-2.5 inline-block text-xs text-accent-text hover:underline" href={releasesUrl} target="_blank" rel="noopener">Full release notes on GitHub</a>
            {/if}
          </div>
        {/if}
      </aside>
    </div>
  {:else if tab === 'contents' && item.inside}
    <PackContents {item} connectorLabels={labels} />
  {:else if tab === 'playbooks'}
    {#if browser}
      {#await loadViewer()}
        {@render viewerNote('Loading viewer…')}
      {:then { default: PlaybookViewer }}
        <PlaybookViewer collections={item.collections} {labels} {icons} initialKey={pbKey} initialStep={stepId} download={item.download} onview={viewing} />
      {:catch}
        {@render viewerNote('The viewer could not be loaded. Reload the page to try again.')}
      {/await}
    {:else}
      {@render viewerNote('Loading viewer…')}
    {/if}
  {:else if tab === 'setup'}
    <div class="max-w-3xl">
      {#if item.download && item.slug !== UPDATER}
        <p class="mb-5 flex gap-2.5 rounded-xl border border-info/30 bg-info-soft p-4 text-sm text-muted">
          <LayoutDashboard size={17} class="mt-0.5 shrink-0 text-info" aria-hidden="true" />
          <span>Skip the upload: the <a href="/items/{UPDATER}" class="font-medium text-accent-text hover:underline">Soarshelf Updates</a> widget installs and updates {SITE.name} items from inside FortiSOAR.</span>
        </p>
      {/if}
      <p class="text-muted">
        Work through these in order. New to importing? The <a href="/guide" class="font-medium text-accent-text hover:underline">setup guide</a> walks through each screen.
      </p>
      <ol class="mt-6 space-y-3">
        {#each item.setup as s, i (i)}
          {@const Icon = STEP_ICON[s.kind]}
          <li class="flex gap-4 rounded-xl border border-line bg-surface p-4 transition {done[i] ? 'opacity-60' : ''}">
            <label class="flex shrink-0 cursor-pointer items-start pt-0.5">
              <input type="checkbox" bind:checked={done[i]} class="size-4.5 accent-[var(--accent)]" aria-label="Mark step {i + 1} done" />
            </label>
            <div class="min-w-0 flex-1">
              <p class="flex items-center gap-2 text-sm font-semibold {done[i] ? 'line-through' : ''}">
                <span class="font-mono text-xs font-normal text-faint">{String(i + 1).padStart(2, '0')}</span>
                <Icon size={15} class="text-accent-text" aria-hidden="true" />{s.title}
              </p>
              <div class="mt-1 [&_.prose]:text-sm [&_.prose]:text-muted"><Markdown source={s.detail} /></div>
            </div>
          </li>
        {/each}
      </ol>
    </div>
  {:else if tab === 'dependencies'}
    <div class="space-y-10">
      <section>
        <h2 class="font-semibold">Connectors</h2>
        {#if item.dependencies.connectors.length}
          <div class="mt-4 overflow-x-auto rounded-xl border border-line">
            <table class="w-full min-w-[640px] text-sm">
              <thead class="bg-surface-2 text-left text-xs uppercase tracking-wider text-faint">
                <tr>
                  <th class="px-4 py-2.5 font-semibold">Connector</th>
                  <th class="px-4 py-2.5 font-semibold">Built with</th>
                  <th class="px-4 py-2.5 font-semibold">Content Hub</th>
                  <th class="px-4 py-2.5 font-semibold">Operations</th>
                  <th class="px-4 py-2.5 font-semibold">Status</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-line bg-surface">
                {#each item.dependencies.connectors as c (c.name)}
                  <tr class={c.hub === 'missing' ? 'bg-warn-soft/60' : ''}>
                    <td class="px-4 py-3"><span class="font-medium">{c.label}</span><span class="block font-mono text-xs text-faint">{c.name}</span></td>
                    <td class="px-4 py-3 font-mono text-xs">{c.version ?? '-'}</td>
                    <td class="px-4 py-3 font-mono text-xs">{c.hubVersion ?? '-'}</td>
                    <td class="px-4 py-3"><div class="flex flex-wrap gap-1">{#each c.operations as op (op)}<code class="rounded bg-surface-2 px-1.5 py-0.5 font-mono text-xs">{op}</code>{/each}</div></td>
                    <td class="px-4 py-3">
                      <span class="inline-flex rounded-md px-2 py-0.5 text-xs font-medium whitespace-nowrap {HUB_DEP[c.hub].tone}">{HUB_DEP[c.hub].label}</span>
                      {#if item.page.onShelf[c.name]}<p class="mt-1.5 max-w-[16rem] text-xs text-muted">Published here: <a href="/items/{item.page.onShelf[c.name].slug}" class="font-medium text-accent-text hover:underline">{item.page.onShelf[c.name].title}</a></p>{:else if c.hub === 'missing'}<p class="mt-1.5 max-w-[16rem] text-xs text-warn">Not on the Content Hub - you'll need to obtain this custom connector.</p>{/if}
                    </td>
                  </tr>
                {/each}
              </tbody>
            </table>
          </div>
        {:else}
          <p class="mt-2 text-sm text-muted">No connector dependencies.</p>
        {/if}
      </section>

      <div class="grid grid-cols-1 gap-10 md:grid-cols-2">
        <section>
          <h2 class="font-semibold">Solution packs</h2>
          {#if item.dependencies.solutionPacks.length}
            <ul class="mt-4 divide-y divide-line rounded-xl border border-line bg-surface">
              {#each item.dependencies.solutionPacks as p (p.name)}
                <li class="flex items-center justify-between gap-3 px-4 py-3 text-sm">
                  <span class="min-w-0 truncate"><span class="font-mono">{p.name}</span>{#if p.version}<span class="text-faint"> · {p.version}{p.minimum ? " or later" : ""}</span>{/if}</span>
                  <span class="rounded-md px-2 py-0.5 text-xs font-medium {HUB_DEP[p.hub].tone}">{HUB_DEP[p.hub].label}</span>
                </li>
              {/each}
            </ul>
          {:else}
            <p class="mt-2 text-sm text-muted">None.</p>
          {/if}
        </section>
        <section>
          <h2 class="font-semibold">Modules</h2>
          {#if item.dependencies.modules.length}
            <ul class="mt-4 divide-y divide-line rounded-xl border border-line bg-surface">
              {#each item.dependencies.modules as m (m.name)}
                <li class="flex items-center justify-between gap-3 px-4 py-3 text-sm">
                  <span class="font-mono">{m.name}</span>
                  <span class="rounded-md px-2 py-0.5 text-xs font-medium {m.stock ? 'bg-surface-2 text-muted' : 'bg-warn-soft text-warn'}">{m.stock ? 'Stock' : 'Custom'}</span>
                </li>
              {/each}
            </ul>
          {:else}
            <p class="mt-2 text-sm text-muted">None.</p>
          {/if}
        </section>
      </div>
    </div>
  {:else if tab === 'checks'}
    <div class="max-w-3xl"><CheckList checks={item.checks} /></div>
  {/if}
  <div class="mt-12"><ReportDialog slug={item.slug} /></div>
</div>
