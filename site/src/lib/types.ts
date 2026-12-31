// Mirrors docs/data-contract.md. The pipeline writes these shapes; the site only reads them.

export type ItemType = 'playbook' | 'solution-pack' | 'connector' | 'widget';
export type HubStatus = 'complete' | 'needs-custom' | 'version-mismatch' | 'none';
export type Trust = 'new' | 'contributor' | 'trusted' | 'maintainer';

export interface SiteIndex {
  /** Connector actions the search can find. */
  actions: number;
  generated: string;
  hubSnapshot: string;
  counts: Record<ItemType, number>;
  useCases: UseCase[];
  connectors: ConnectorFacet[];
  items: ItemSummary[];
}

export interface UseCase {
  id: string;
  label: string;
  description: string;
  icon: string;
}

export interface ConnectorRef {
  name: string;
  label: string;
  icon?: string | null;
}

export interface ConnectorFacet extends ConnectorRef {
  category: string | null;
  onHub: boolean;
  count: number;
  /** The connector's own icon: from its package on this site, or its Content Hub listing. */
  icon?: string | null;
}

export interface ItemSummary {
  slug: string;
  type: ItemType;
  title: string;
  /** Connectors and widgets: their own name from the manifest ("AWS EC2 (Extended)"). */
  displayName?: string | null;
  /** Widgets: their own icon (content/widgets/<slug>/icon.svg). Connectors use the icons map. */
  icon?: string | null;
  summary: string;
  useCases: string[];
  tags: string[];
  connectors: string[];
  triggers: string[];
  playbookCount: number;
  stepCount: number;
  hubStatus: HubStatus;
  hasCode: boolean;
  author: { github: string; trust: Trust };
  version: string;
  minVersion: string | null;
  published: string;
  updated: string;
  /** Most recent change. Optional: builds before it existed don't carry it. */
  lastChange?: LastChange;
  /** Best live test of the current version, or null when it hasn't been tested. */
  tested?: Tested | null;
  /** Enhanced fork of a Content Hub connector (connectors only): card-badge shape. */
  enhanced?: ForkBadge | null;
  /** Playbook names per collection (playbooks and packs). Older builds don't carry it. */
  playbooks?: string[][];
  /** Connectors: how many gaps the grade report lists (0 when none). Older builds don't carry it. */
  gapCount?: number;
}

/** ran: the listed playbooks ran to completion on a live FortiSOAR. imported: the download imported cleanly. */
export type TestResult = 'ran' | 'imported';

export interface Tested {
  platform: string;
  result: TestResult;
}

export interface TestEntry extends Tested {
  /** Item version that was tested. */
  version: string;
  playbooks: string[];
  notes: string;
  /** True when this test covered the version and the exact file the site serves now. */
  current: boolean;
}

/** A curated, ordered list of items (data/collections.json). */
export interface CuratedCollection {
  slug: string;
  title: string;
  summary: string;
  description: string;
  featured: boolean;
  order: number;
  items: { slug: string; note: string }[];
}

/** data/collections/<slug>.json: a collection with its items' cards and the connectors they name. */
export interface CollectionPage extends CuratedCollection {
  members: ItemSummary[];
  connectors: ConnectorRef[];
}

export interface LastChange {
  kind: 'added' | 'updated';
  version: string;
  date: string;
  notes: string;
}

/** One line of the site-wide change log (data/activity.json), newest first. */
export interface ActivityEvent extends LastChange {
  slug: string;
  type: ItemType;
  title: string;
}

/** data/search.json. Rows name their item by its position in `items`. */
export interface SearchData {
  items: [slug: string, type: ItemType, name: string, summary: string, icon: string | null][];
  actions: [item: number, operation: string, title: string, description: string][];
  playbooks: [item: number, key: string, name: string][];
}

export interface Activity {
  generated: string;
  events: ActivityEvent[];
}

export interface ItemDetail extends ItemSummary {
  /** What the page shows from the rest of the catalogue: names and icons of its connectors, and where it is listed. */
  page: {
    connectors: ConnectorRef[];
    useCases: Pick<UseCase, 'id' | 'label'>[];
    inCollections: Pick<CuratedCollection, 'slug' | 'title'>[];
    /** Connectors the Content Hub lacks that are published here: machine name -> item. */
    onShelf: Record<string, { slug: string; title: string }>;
  };
  description: string;
  /** Other GitHub accounts that may update this item (meta.yaml maintainers), with their trust tier. */
  maintainers?: { github: string; trust: Trust }[];
  setup: SetupStep[];
  dependencies: {
    connectors: ConnectorDep[];
    solutionPacks: PackDep[];
    modules: ModuleDep[];
  };
  checks: CheckResult[];
  collections: Collection[];
  /** Solution packs only: modules, roles, variables and the rest of what the pack installs. */
  inside?: PackInside | null;
  /** Null for a connector or widget listed by manifest only (its code stays in the source repo). */
  download: { path: string; filename: string; sha256: string; bytes: number } | null;
  /** Images from a connector or widget package, re-encoded by the pipeline. */
  screenshots?: { path: string; width: number; height: number; name: string }[];
  /** Repository of a connector or widget; their code is never hosted here. */
  source?: string | null;
  /** Connector manifests: the operations it offers. */
  operations?: ConnectorOperation[];
  /** Connector configuration fields (connectors only). */
  configuration?: ConnectorParam[] | null;
  /** Widget manifests. */
  widget?: WidgetInfo | null;
  /** Enhanced fork of a Content Hub connector (connectors only): the original and what changed. */
  enhanced?: EnhancedFork | null;
  /** Newest first; empty until the item's first update. */
  changelog?: ChangelogEntry[];
  /** Every live test, newest platform first, including tests of older versions. */
  tests?: TestEntry[];
  /** Connectors: the grade report's gaps and packaged-playbook counts, computed by the pipeline's grader. */
  quality?: QualityGaps | null;
}

/** The gaps part of a connector's grade (docs/connector-grades.md), carried by the build so the
 * site shows the report's findings without parsing the report or re-classifying playbooks. */
export interface QualityGaps {
  /** Short reasons the catalogue entry is thin, e.g. "no use-case playbooks (wrappers/ingestion only)". */
  gaps: string[];
  /** The packaged sample playbooks by kind. */
  playbooks: { useCase: number; wrappers: number; ingestion: number };
  /** One of the three playbook gaps applies: ingestion only, no use-case playbooks, or few for the operation count. */
  needsUseCasePlaybooks: boolean;
  /** How well the use-case playbooks are built; null when the connector ships none. */
  playbookScore?: { score: number; grade: string; graded: number; gaps: string[] } | null;
}

export interface ChangelogEntry {
  version: string;
  date: string;
  notes: string;
}

export interface WidgetInfo {
  name: string;
  title: string;
  subTitle: string;
  version: string;
  description: string;
  publisher: string;
  pages: string[];
  compatibility: string[];
}

export interface SetupStep {
  kind:
    | 'install-connector'
    | 'configure-connector'
    | 'install-widget'
    | 'place-widget'
    | 'install-pack'
    | 'custom-module'
    | 'import'
    | 'activate'
    | 'note';
  title: string;
  detail: string;
}

export interface ConnectorDep {
  name: string;
  label: string;
  version: string | null;
  operations: string[];
  hub: 'available' | 'version-mismatch' | 'missing';
  hubVersion: string | null;
  /** Items whose referenced playbook also calls this connector (pipeline-resolved references). */
  via?: string[];
  /** Declared in meta.yaml because the calls happen outside this item's own steps. */
  declared?: boolean;
}

export interface PackDep {
  name: string;
  version: string | null;
  hub: 'available' | 'missing';
  hubVersion?: string | null;
  minimum?: boolean; // version is the lowest version the item was built for (meta.yaml solution_packs)
}

export interface ModuleDep {
  name: string;
  stock: boolean;
}

export type Severity = 'pass' | 'info' | 'warn' | 'block';

export interface CheckResult {
  id: string;
  severity: Severity;
  title: string;
  detail: string;
  location?: string;
}

/** What a solution pack puts on a box beyond its playbooks, read from its info.json and content folders. */
export interface PackInside {
  modules: {
    apiName: string;
    name: string;
    /** True when the module ships with FortiSOAR: the pack adds fields to it rather than creating it. */
    stock: boolean;
    unique: string[];
    fields: { name: string; title: string; kind: string; picklist: string | null; links: string | null; unique: boolean; required: boolean }[];
  }[];
  roles: {
    name: string;
    description: string;
    permissions: { module: string; create: boolean; read: boolean; update: boolean; delete: boolean; execute: boolean }[];
  }[];
  globalVariables: { name: string; default: string }[];
  recordTags: string[];
  others: { kind: string; count: number; names: string[] }[];
  publisher: string;
}

export interface Collection {
  name: string;
  description: string;
  playbooks: Playbook[];
}

export interface Playbook {
  name: string;
  /** Lets a "reference a playbook" step in another playbook point at this one. */
  uuid?: string;
  description: string;
  trigger: string;
  nodes: PlaybookNode[];
  edges: PlaybookEdge[];
  /** Designer notes and blocks. Older builds have none. */
  groups?: PlaybookGroup[];
}

/** A designer note (tied to the step it sat closest to) or a block (a box around steps). */
export type PlaybookGroup =
  | { id: string; kind: 'note'; name: string; text: string; anchor: string }
  | { id: string; kind: 'block'; name: string; text: string; steps: string[] };

export type NodeFamily =
  | 'trigger'
  | 'connector'
  | 'decision'
  | 'record'
  | 'code'
  | 'human'
  | 'reference'
  | 'utility'
  | 'end'
  | 'other';

/** Browse-card shape of an enhanced fork of a Content Hub connector. */
export interface ForkBadge {
  connector: string;
  /** Hub original's display name. */
  label: string;
  /** Hub original's version in the build's snapshot. */
  hubVersion: string;
  /** Operations the fork adds over the original. */
  addedCount: number;
}

/** The full fork facts on an item page: what the original is, and what this fork changes. */
export interface EnhancedFork extends ForkBadge {
  /** Hub version it was branched from, when the author recorded it. */
  baseVersion: string | null;
  /** Kept the original's machine name: installing it updates the hub connector in place. */
  sameName: boolean;
  /** Operations the original doesn't have. */
  added: { name: string; title: string }[];
  /** Operations the original has that this fork drops. */
  removed: string[];
  /** Operations in the hub original. */
  hubCount: number;
  /** The original's documentation (docs.fortinet.com), from the hub snapshot. */
  url: string | null;
  /** The author's note on what the fork changes. */
  changes: string | null;
}

// Named PlaybookNode/PlaybookEdge (contract: Node/Edge) to avoid clashing with @xyflow/svelte's types.
export interface PlaybookNode {
  id: string;
  name: string;
  label: string;
  family: NodeFamily;
  x: number;
  y: number;
  connector?: string;
  operation?: string;
  /** The operation's display name from the export, when it has one. */
  operationTitle?: string;
  /** uuid of the playbook this step runs ("reference a playbook" steps). */
  reference?: string;
  args: Record<string, unknown>;
}

export interface PlaybookEdge {
  id: string;
  source: string;
  target: string;
  label: string | null;
}

/** `data/featured.json`: playbooks the pipeline picked for the home page. */
export interface Featured {
  items: FeaturedItem[];
  connectorLabels: Record<string, string>;
  connectorIcons?: Record<string, string>;
  /** Widgets and a connector shown between the graphs. */
  showcase?: Showcase[];
  /** A picture of one widget, for its tile on the home page. */
  widget?: { slug: string; title: string; path: string; width: number; height: number } | null;
}

interface ShowcaseCard {
  slug: string;
  title: string;
  summary: string;
  icon: string | null;
}
export type Showcase =
  | (ShowcaseCard & { type: 'widget'; shots: { path: string; width: number; height: number }[] })
  | (ShowcaseCard & { type: 'connector'; actions: ConnectorOperation[] });

export interface FeaturedItem {
  slug: string;
  title: string;
  summary: string;
  type: ItemType;
  useCases: string[];
  connectors: string[];
  hubStatus?: HubStatus;
  /** "<collection>:<playbook>" index; deep-link with /items/<slug>#playbooks/<key>. */
  key: string;
  collection: string;
  playbook: Omit<Playbook, 'nodes'> & { nodes: Omit<PlaybookNode, 'args'>[] };
}

export interface ConnectorOperation {
  operation: string;
  title: string | null;
  description?: string;
  parameters?: ConnectorParam[];
  /** Top-level keys of the operation's output. */
  output?: string[];
}

/** A manifest parameter, trimmed by the pipeline. Hidden fields are left out. */
export interface ConnectorParam {
  name: string;
  title: string;
  type: string;
  required: boolean;
  description?: string;
  /** Default value; never published for passwords. */
  value?: string | boolean;
  options?: string[];
  /** Option -> the fields that choosing it reveals. */
  onchange?: Record<string, ConnectorParam[]>;
}
