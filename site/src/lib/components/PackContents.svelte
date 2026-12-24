<script lang="ts">
  // The "Contents" tab of a solution pack: what installing it puts on a box, in plain terms.
  // Built from the pack's own info.json and content folders (pipeline: inside.py), so a person can
  // tell what the pack does to their system before downloading it.
  import type { ItemDetail } from '#lib/types';
  import { plural } from '#lib/format';
  import Workflow from '@lucide/svelte/icons/workflow';
  import Database from '@lucide/svelte/icons/database';
  import ShieldCheck from '@lucide/svelte/icons/shield-check';
  import Variable from '@lucide/svelte/icons/variable';
  import Plug from '@lucide/svelte/icons/plug';
  import Tag from '@lucide/svelte/icons/tag';
  import Boxes from '@lucide/svelte/icons/boxes';

  let { item, connectorLabels }: { item: ItemDetail; connectorLabels: Map<string, string> } = $props();

  const inside = $derived(item.inside);
  const fieldCount = $derived((inside?.modules ?? []).reduce((n, m) => n + m.fields.length, 0));
  const collections = $derived(item.collections ?? []);

  const stats = $derived(
    [
      { label: 'Playbooks', value: item.playbookCount, sub: plural(collections.length, 'collection') },
      { label: 'Modules', value: inside?.modules.length ?? 0, sub: plural(fieldCount, 'field') },
      { label: 'Roles', value: inside?.roles.length ?? 0, sub: null },
      { label: 'Variables to set', value: inside?.globalVariables.length ?? 0, sub: null },
      { label: 'Connectors', value: item.connectors.length, sub: null }
    ].filter((s) => s.value > 0)
  );

  const PERMS: [keyof NonNullable<typeof inside>['roles'][number]['permissions'][number], string][] = [
    ['create', 'Create'],
    ['read', 'Read'],
    ['update', 'Update'],
    ['delete', 'Delete'],
    ['execute', 'Run playbooks']
  ];
  const moduleName = (api: string) => inside?.modules.find((m: { apiName: string; name: string }) => m.apiName === api)?.name ?? api;
  const preview = (names: string[], n = 6) => names.slice(0, n).join(', ') + (names.length > n ? `, and ${names.length - n} more` : '');
</script>

<div class="space-y-10">
  <ul class="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5" aria-label="Contents at a glance">
    {#each stats as s (s.label)}
      <li class="rounded-xl border border-line bg-surface px-4 py-3">
        <p class="text-2xl font-semibold tabular-nums">{s.value}</p>
        <p class="text-xs text-muted">{s.label}</p>
        {#if s.sub}<p class="text-xs text-faint">{s.sub}</p>{/if}
      </li>
    {/each}
  </ul>

  {#if collections.length}
    <section aria-labelledby="c-playbooks">
      <h2 id="c-playbooks" class="flex items-center gap-2 text-base font-semibold"><Workflow size={16} class="text-accent-text" aria-hidden="true" />Playbook collections</h2>
      <p class="mt-1 text-sm text-muted">Everything arrives inactive. The <a href="#playbooks" class="font-medium text-accent-text hover:underline">Playbooks tab</a> shows each one step by step.</p>
      <ul class="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
        {#each collections as c, ci (ci)}
          <li class="rounded-xl border border-line bg-surface p-4">
            <p class="flex items-baseline justify-between gap-3">
              <span class="font-medium">{c.name}</span>
              <span class="shrink-0 text-xs tabular-nums text-faint">{plural(c.playbooks.length, 'playbook')}</span>
            </p>
            {#if c.description}<p class="mt-1 text-sm text-muted">{c.description}</p>{/if}
            <p class="mt-2 text-xs text-faint">{preview(c.playbooks.map((p) => p.name.replace(/^>\s*/, '')))}</p>
          </li>
        {/each}
      </ul>
    </section>
  {/if}

  {#if inside?.modules.length}
    <section aria-labelledby="c-modules">
      <h2 id="c-modules" class="flex items-center gap-2 text-base font-semibold"><Database size={16} class="text-accent-text" aria-hidden="true" />Data model</h2>
      <div class="mt-4 space-y-5">
        {#each inside.modules as m (m.apiName)}
          <div class="overflow-hidden rounded-xl border border-line bg-surface">
            <div class="flex flex-wrap items-center gap-2 border-b border-line px-4 py-3">
              <span class="font-medium">{m.name}</span>
              <code class="rounded bg-surface-2 px-1.5 py-0.5 text-xs text-muted">{m.apiName}</code>
              <span class="rounded-full px-2 py-0.5 text-xs {m.stock ? 'bg-info-soft text-info' : 'bg-ok-soft text-ok'}">{m.stock ? 'Adds fields to a built-in module' : 'New module'}</span>
              {#if m.unique.length}<span class="rounded-full bg-surface-2 px-2 py-0.5 text-xs text-muted">One record per {m.unique.join(', ')}</span>{/if}
            </div>
            <div class="overflow-x-auto">
              <table class="w-full min-w-[520px] text-sm">
                <thead class="text-left text-xs text-faint">
                  <tr><th class="px-4 py-2 font-medium">Field</th><th class="px-4 py-2 font-medium">Type</th><th class="px-4 py-2 font-medium">Notes</th></tr>
                </thead>
                <tbody class="divide-y divide-line">
                  {#each m.fields as f (f.name)}
                    <tr>
                      <td class="px-4 py-2"><span class="font-medium">{f.title || f.name}</span> <code class="ml-1 text-xs text-faint">{f.name}</code></td>
                      <td class="px-4 py-2 text-muted">{f.kind}</td>
                      <td class="px-4 py-2 text-muted">
                        {#if f.picklist}Choices from “{f.picklist}”{/if}
                        {#if f.links}Links to {f.links}{/if}
                        {#if f.unique}<span class="text-ok">Unique</span>{/if}
                        {#if f.required}Required{/if}
                      </td>
                    </tr>
                  {/each}
                </tbody>
              </table>
            </div>
          </div>
        {/each}
      </div>
    </section>
  {/if}

  {#if inside?.roles.length}
    <section aria-labelledby="c-roles">
      <h2 id="c-roles" class="flex items-center gap-2 text-base font-semibold"><ShieldCheck size={16} class="text-accent-text" aria-hidden="true" />Roles</h2>
      <div class="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
        {#each inside.roles as r (r.name)}
          <div class="rounded-xl border border-line bg-surface p-4">
            <p class="font-medium">{r.name}</p>
            {#if r.description}<p class="mt-1 text-sm text-muted">{r.description}</p>{/if}
            {#each r.permissions as p (p.module)}
              <p class="mt-3 text-xs text-faint">On {moduleName(p.module)}</p>
              <ul class="mt-1 flex flex-wrap gap-1.5">
                {#each PERMS as [k, label] (k)}
                  <li class="rounded-full px-2 py-0.5 text-xs {p[k] ? 'bg-ok-soft text-ok' : 'bg-surface-2 text-faint line-through'}">{label}</li>
                {/each}
              </ul>
            {/each}
          </div>
        {/each}
      </div>
    </section>
  {/if}

  {#if inside?.globalVariables.length}
    <section aria-labelledby="c-vars">
      <h2 id="c-vars" class="flex items-center gap-2 text-base font-semibold"><Variable size={16} class="text-accent-text" aria-hidden="true" />Global variables you set</h2>
      <p class="mt-1 text-sm text-muted">The pack creates these with the defaults below. Point them at your own FortiSOAR settings before you turn the playbooks on.</p>
      <div class="mt-4 overflow-x-auto rounded-xl border border-line bg-surface">
        <table class="w-full min-w-[480px] text-sm">
          <thead class="text-left text-xs text-faint"><tr><th class="px-4 py-2 font-medium">Variable</th><th class="px-4 py-2 font-medium">Default</th></tr></thead>
          <tbody class="divide-y divide-line">
            {#each inside.globalVariables as v (v.name)}
              <tr><td class="px-4 py-2"><code class="text-xs">{v.name}</code></td><td class="px-4 py-2 text-muted">{v.default || 'Set on your system'}</td></tr>
            {/each}
          </tbody>
        </table>
      </div>
    </section>
  {/if}

  {#if item.connectors.length}
    <section aria-labelledby="c-conn">
      <h2 id="c-conn" class="flex items-center gap-2 text-base font-semibold"><Plug size={16} class="text-accent-text" aria-hidden="true" />Connectors it uses</h2>
      <ul class="mt-4 flex flex-wrap gap-2">
        {#each item.connectors as c (c)}<li class="rounded-full border border-line bg-surface px-3 py-1 text-sm">{connectorLabels.get(c) ?? c}</li>{/each}
      </ul>
      <p class="mt-2 text-sm text-muted">Configure each one on your system. The <a href="#dependencies" class="font-medium text-accent-text hover:underline">Dependencies tab</a> lists versions.</p>
    </section>
  {/if}

  {#if inside?.others.length}
    <section aria-labelledby="c-other">
      <h2 id="c-other" class="flex items-center gap-2 text-base font-semibold"><Boxes size={16} class="text-accent-text" aria-hidden="true" />Also installed</h2>
      <ul class="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
        {#each inside.others as o (o.kind)}
          <li class="rounded-xl border border-line bg-surface p-4"><p class="font-medium">{o.kind} <span class="text-xs font-normal text-faint">{o.count}</span></p>{#if o.names.length}<p class="mt-1 text-sm text-muted">{preview(o.names, 8)}</p>{/if}</li>
        {/each}
      </ul>
    </section>
  {/if}

  {#if inside?.recordTags.length}
    <section aria-labelledby="c-tags">
      <h2 id="c-tags" class="flex items-center gap-2 text-base font-semibold"><Tag size={16} class="text-accent-text" aria-hidden="true" />Record tags</h2>
      <ul class="mt-4 flex flex-wrap gap-2">{#each inside.recordTags as t (t)}<li class="rounded-full bg-surface-2 px-3 py-1 text-sm text-muted">{t}</li>{/each}</ul>
    </section>
  {/if}
</div>
