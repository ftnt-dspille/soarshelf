# Data contract: pipeline → site

The pipeline (`pipeline/`, Python) is the only thing that reads uploaded files.
It writes plain JSON into `site/static/data/` and sanitized downloads into
`site/static/downloads/`. The site (`site/`, SvelteKit, static) only ever reads
these files. Nothing the site serves is a raw upload.

All types below are mirrored in `site/src/lib/types.ts`.

## `data/index.json`

```ts
interface SiteIndex {
  generated: string;               // ISO timestamp
  hubSnapshot: string;             // ISO date of the Content Hub index used
  counts: { playbook: number; 'solution-pack': number; connector: number; widget: number };
  actions: number;                 // connector actions the search can find (search.json)
  useCases: UseCase[];             // fixed taxonomy, in display order
  connectors: ConnectorFacet[];    // every connector referenced by any item
  items: ItemSummary[];
}

interface UseCase { id: string; label: string; description: string; icon: string }

interface ConnectorFacet {
  name: string;                    // machine name, e.g. "virustotal"
  label: string;                   // display label
  category: string | null;         // Content Hub category, if known
  onHub: boolean;
  count: number;                   // items using it
  icon?: string | null;            // the connector's icon: hand-sourced first
                                   // (pipeline/data/icons-local), then its package on this
                                   // site, then downloaded from its Content Hub listing by
                                   // `soarshelf hub-icons`; shown on the browse page and
                                   // in the playbook canvas
}

type ItemType = 'playbook' | 'solution-pack' | 'connector' | 'widget';
type HubStatus = 'complete' | 'needs-custom' | 'version-mismatch' | 'none';   // about the connectors an item USES; 'none' = uses none (no badge)
type Trust = 'new' | 'contributor' | 'trusted' | 'maintainer';

// Fork of a Content Hub connector, declared in meta.yaml `enhances` (connectors only).
// Card shape carries just enough to badge it; `enhanced` in ItemDetail is the full story.
interface ForkBadge {
  connector: string;              // hub original's machine name, e.g. "aws"
  label: string;                  // hub original's display name
  hubVersion: string;             // hub original's version in the build's snapshot
  addedCount: number;             // operations the fork adds over the original
}

interface EnhancedFork extends ForkBadge {   // ItemDetail only
  baseVersion: string | null;      // hub version it was branched from, when the author recorded it
  sameName: boolean;               // kept the original's machine name: installs as an in-place upgrade
  added: { name: string; title: string }[];   // operations the original doesn't have
  removed: string[];               // operations the original has but this fork drops
  hubCount: number;                // operations in the hub original
  url: string | null;              // the original's documentation (docs.fortinet.com), from the hub snapshot
  changes: string | null;          // the author's note on what the fork changes
}

interface ItemSummary {
  slug: string;
  type: ItemType;
  title: string;
  summary: string;                 // one line, plain text
  useCases: string[];              // UseCase.id[]
  tags: string[];
  connectors: string[];            // connector machine names
  triggers: string[];              // e.g. "On Create", "Manual", "Referenced"
  playbookCount: number;
  stepCount: number;
  hubStatus: HubStatus;
  hasCode: boolean;                // contains code-snippet / code-runner steps
  author: { github: string; trust: Trust };
  version: string;
  minVersion: string | null;       // minimum SOAR platform version
  published: string;               // ISO date
  updated: string;                // ISO date
  tested: Tested | null;           // best live test of THIS version; null if none
  /** Connectors only, when the item is an enhanced fork of a Content Hub connector. */
  enhanced?: ForkBadge | null;
  gapCount?: number;               // connectors only: gaps the grade report lists (0 when none);
                                   // absent on older builds and for every other type
}

// From meta.yaml `tested`, written by `soarshelf test-live --record`.
// ran: the listed playbooks ran to completion with the expected result. imported: the download imported cleanly.
interface Tested { platform: string; result: 'ran' | 'imported' }
interface TestEntry extends Tested {
  version: string;                 // item version that was tested
  playbooks: string[];             // what ran (empty for imported)
  notes: string;                   // public note: inputs used and what came back; never hosts or dates
  current: boolean;                // same version AND same download sha256 as this build
}
// meta.yaml entries also carry `sha256` of the download that was tested. A record only
// vouches (tested != null) while that hash matches the file the build serves.
```

## `data/items/<slug>.json`

`ItemDetail` also carries `tests: TestEntry[]`, every live test, newest platform first,
including tests of older versions.

```ts
interface ItemDetail extends ItemSummary {
  page: {                          // what the item page shows from the rest of the catalogue
    connectors: { name: string; label: string; icon: string | null }[];  // the ones it uses
    useCases: { id: string; label: string }[];
    inCollections: { slug: string; title: string }[];
    onShelf: Record<string, { slug: string; title: string }>;  // connectors the Content Hub lacks that are published here, by machine name
  };
  maintainers: { github: string; trust: Trust }[];   // meta.yaml maintainers, with their tiers
  description: string;             // markdown, rendered with DOMPurify
  setup: SetupStep[];              // ordered, generated by the pipeline
  dependencies: {
    connectors: ConnectorDep[];
    solutionPacks: PackDep[];
    modules: ModuleDep[];
  };
  checks: CheckResult[];           // every check that ran, incl. passes
  collections: Collection[];       // graph for the viewer
  inside?: PackInside | null;      // solution packs: modules and fields, roles, global variables, record tags, other contents (pipeline/inside.py)
  download: { path: string; filename: string; sha256: string; bytes: number };
  source: string | null;           // repository; required for connectors and widgets
  operations: ConnectorOperation[];  // connectors only
  configuration: ConnectorParam[] | null;  // connectors only: configuration fields
  widget: WidgetInfo | null;       // widgets only: name, title, subTitle, version,
                                   // description, publisher, pages[], compatibility[]
  enhanced: EnhancedFork | null;   // connectors only: hub original it forks + the operation-level diff
  changelog: { version: string; date: string; notes: string }[];  // newest first; from
                                   // meta.yaml `changelog`, empty until the first update
  quality?: QualityGaps | null;    // connectors only: the grade report's gaps and packaged-playbook
                                   // counts, computed by the pipeline's grader (`soarshelf grade`)
}
// The grader computes `quality` from the connector's own package and meta.yaml at build
// time (pipeline/src/soarshelf/grade.py), so the site shows the report's findings without
// parsing docs/connector-grades.md. `needsUseCasePlaybooks` is true for exactly the three
// playbook gaps (only ingestion playbooks, no use-case playbooks, or fewer than three
// use-case playbooks for 20+ operations); the item page shows its "Needs use-case
// playbooks" note when it is. `gapCount` in ItemSummary feeds the browse "Needs work"
// filter and the per-card gap count.

interface QualityGaps {
  gaps: string[];                  // e.g. "no use-case playbooks (wrappers/ingestion only)",
                                   // "output schemas missing", "not live-verified"
  playbooks: { useCase: number; wrappers: number; ingestion: number };  // packaged samples
  needsUseCasePlaybooks: boolean;
}
// The fork diff is re-measured against the hub snapshot at every build, not stored from
// the fork point: when the vendor later absorbs a fork's additions upstream, `added`
// drains on its own and the item page says so. `enhances.version` in meta.yaml records
// which hub version the author branched from; it never pins the diff.
// Connectors and widgets are code. Uploaded as a .tgz, their source is committed
// under package/ and the download is a .tgz rebuilt from it (screenshots[] holds
// re-encoded images from the package). Listed by manifest only, download is null
// and the item links to `source`. displayName is the manifest's label/title.

// Reference steps: a `workflowReference` to a playbook shipped by another item
// resolves through the build-time playbook registry (pipeline/src/soarshelf/refs.py,
// built from all content/ payloads). The child playbook's connectors are pulled into
// the referencing item's dependency rows with `via` set to the child item's slug, and
// a `deps.reference-resolved` INFO records the link; references that resolve nowhere
// keep the `deps.missing-reference` WARN. meta.yaml also accepts a `connectors:` list
// (machine names) for dependencies the steps cannot show — rows carry `declared: true`
// and count toward hub status, facets, icons and the setup guide.
// meta.yaml `solution_packs: [{name, min_version}]` declares official packs the item needs.
// A reference to one of their playbooks (uuids from pipeline/data/solution-pack-playbooks.json,
// written by `soarshelf pack-playbooks`) is covered: a `deps.pack-playbook` INFO instead of the
// missing-reference WARN. Each declared pack appears in `dependencies.solutionPacks` with
// `version` set to the minimum and `minimum: true`; the setup guide says "use version X or later".
// meta.yaml `official_fork: [{playbook, of, reason}]` excuses exactly the named playbooks from
// `provenance.official-structure` (REJECT) and records a `provenance.official-fork` INFO with the reason.

interface SetupStep {
  kind: 'install-connector' | 'configure-connector' | 'install-widget' | 'place-widget'
      | 'install-pack' | 'custom-module' | 'import' | 'activate' | 'note';
  title: string;
  detail: string;                  // markdown
}

interface ConnectorDep {
  name: string; label: string;
  version: string | null;          // version the playbook was built with
  operations: string[];
  hub: 'available' | 'version-mismatch' | 'missing';
  hubVersion: string | null;
  via?: string[];                  // item slugs whose referenced playbook also calls this
                                   // connector (resolved cross-item reference steps)
  declared?: boolean;              // declared in meta.yaml `connectors:` because the calls
                                   // happen outside this item's own steps
}
interface PackDep { name: string; version: string | null; hub: 'available' | 'missing'; hubVersion?: string | null; minimum?: boolean }  // minimum: version is a meta.yaml solution_packs min_version
interface ModuleDep { name: string; stock: boolean }

interface CheckResult {
  id: string;                      // e.g. "secrets.aws-key"
  severity: 'pass' | 'info' | 'warn' | 'block';
  title: string;
  detail: string;
  location?: string;               // e.g. "Playbook › Step name › arguments.url"
}

interface Collection { name: string; description: string; playbooks: Playbook[] }

interface Playbook {
  name: string; description: string; trigger: string;
  nodes: Node[]; edges: Edge[];
}

type NodeFamily = 'trigger' | 'connector' | 'decision' | 'record' | 'code'
                | 'human' | 'reference' | 'utility' | 'end' | 'other';

interface Node {
  id: string;                      // step uuid
  name: string;                    // step name
  label: string;                   // step-type label, e.g. "Connector"
  family: NodeFamily;
  x: number; y: number;            // from the export's left/top; 0,0 = auto-layout
  connector?: string;              // machine name
  operation?: string;
  args: Record<string, unknown>;   // sanitized arguments, for the inspector
}

interface Edge { id: string; source: string; target: string; label: string | null }
```

Connector operations and parameters are trimmed from the manifest: hidden
fields are left out, text is cut to a few hundred characters, and a password
field's default is never published.

```ts
interface ConnectorOperation {
  operation: string;
  title: string | null;
  description?: string;
  parameters?: ConnectorParam[];
  output?: string[];               // top-level keys of the output schema
}
interface ConnectorParam {
  name: string;
  title: string;
  type: string;                    // text, select, json, checkbox, ...
  required: boolean;
  description?: string;
  value?: string | boolean;        // default
  options?: string[];
  onchange?: Record<string, ConnectorParam[]>;  // option -> fields it reveals
}
```

## `data/featured.json`

Up to 6 playbooks for the home page, chosen by the pipeline (varied step
types, real branching, 4-18 steps; `featured: true` in `meta.yaml` pins one).

```ts
interface Featured {
  items: FeaturedItem[];
  connectorLabels: Record<string, string>;
  showcase: Showcase[];              // two widgets (three `shots` each) and one connector (its `actions`), shown between the graphs
  widget: { slug: string; title: string; path: string; width: number; height: number } | null; // picture on the home page's Widgets tile
}

interface FeaturedItem {
  slug: string; title: string; summary: string; type: ItemType;
  useCases: string[]; connectors: string[];
  key: string;                     // "<collection>:<playbook>" index, for /items/<slug>#playbooks/<key>
  collection: string;
  playbook: Omit<Playbook, 'nodes'> & { nodes: Omit<Node, 'args'>[] };
}
```

## `data/collections.json`

Curated lists from `content/collections/<slug>.yaml`, featured first, then by `order`.
The build fails if a collection names an item that isn't published.

```ts
interface Collections { collections: CuratedCollection[] }

interface CuratedCollection {
  slug: string; title: string; summary: string;
  description: string;             // markdown
  featured: boolean;               // shown on the home page (first three)
  order: number;                   // default 100
  items: { slug: string; note: string }[];   // in reading order
}
```

## `data/collections/<slug>.json`

One collection with what its page shows: the entry above plus `members: ItemSummary[]` (in reading order, without
`playbooks` and `gapCount`) and `connectors: { name; label; icon }[]` for their cards.

## `data/use-cases.json`

The `useCases` list of the index, for the upload page.

## `data/search.json`

What the search on every page looks through. The browser downloads it the first time someone searches; no page embeds it.
Rows are arrays that name their item by its position in `items`. Operations that only fill a dropdown (`*_options`) are left out.

```ts
interface SearchData {
  items: [slug, type, name, summary, icon | null][];
  actions: [item, operation, title, description][];   // opens /items/<slug>#action/<operation>
  playbooks: [item, key, name][];                     // opens /items/<slug>#playbooks/<key>
}
```

## `preview/<slug>.png` and `sitemap.xml`

The picture shown when an item's link is shared (`og:image`, 1200 x 630, drawn by `preview_card.py`; the same card always
gives the same bytes), and every public page for search engines, on the address people use (`PAGES_URL`).

## What a page loads

A prerendered page embeds every file its load function fetches. Only pages that list the whole catalogue (home,
browse, collections) load `data/index.json`. In any other page it would make every item change a change to that page,
and every publish would upload all of them again (`site/src/loads.test.ts` holds this).

## `downloads/<slug>/<filename>`

The canonical, sanitized file. For a playbook this is a `workflow_collections`
export JSON; for a solution pack it is a rebuilt zip with only allowlisted members.

An item renamed with `aliases:` in its meta.yaml keeps its old links: the build writes 301 rules for its
item page and downloads into the marked block of `site/static/_redirects`.
