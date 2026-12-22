/**
 * Cheap checks at the door. The full checks run in the pipeline; these just
 * keep obvious junk out of quarantine and give the uploader instant feedback.
 */

export const MAX_JSON = 2 * 1024 * 1024;
export const MAX_ZIP = 20 * 1024 * 1024;
export const MAX_TGZ = 10 * 1024 * 1024;

export interface SubmissionMeta {
  title: string;
  summary: string;
  description: string;
  useCases: string[];
  tags: string[];
  version: string;          // '' = keep the package's own version, or bump an update's patch number
  changes: string;          // what changed, for a new version of the uploader's own item
  minVersion: string | null;
  source: string | null;
  /** Enhanced fork of a Content Hub connector, or null when it isn't one.
   * `connector` is the hub original's machine name ("aws", not "AWS EC2"); the
   * listing then links the original and renders the operation-level diff. */
  enhances: { connector: string; version?: string; changes?: string } | null;
  /** Other packs this item needs installed first; soarshelf checks them against the Content Hub. */
  solutionPacks: { name: string; minVersion?: string }[];
  /** Playbooks that are deliberate copies of an official one, and why; soarshelf decides what they excuse. */
  officialFork: { playbook: string; of: string; reason: string }[];
  requirements: { kind: string; name: string; source: string; url: string }[];
  rightsConfirmed: true;
}

type Result<T> = { ok: true; value: T } | { ok: false; error: string };

const str = (v: unknown) => (typeof v === 'string' ? v.trim() : '');

export function validateMeta(raw: unknown): Result<SubmissionMeta> {
  if (!raw || typeof raw !== 'object') return { ok: false, error: 'Missing listing details' };
  const m = raw as Record<string, unknown>;
  const title = str(m.title);
  const summary = str(m.summary);
  const description = str(m.description);
  const version = str(m.version);
  const changes = str(m.changes).replace(/\s+/g, ' ');
  const minVersion = str(m.minVersion) || null;
  const source = str(m.source) || null;
  const useCases = Array.isArray(m.useCases) ? m.useCases.map(str) : [];
  const tags = Array.isArray(m.tags) ? m.tags.map((t) => str(t).toLowerCase()) : [];

  if (title.length < 4 || title.length > 80) return { ok: false, error: 'Title must be 4-80 characters' };
  if (summary.length < 10 || summary.length > 160) return { ok: false, error: 'Summary must be 10-160 characters' };
  if (description.length > 5000) return { ok: false, error: 'Description is longer than 5000 characters' };
  if (useCases.length < 1 || useCases.length > 3 || !useCases.every((u) => /^[a-z][a-z-]{1,30}$/.test(u)))
    return { ok: false, error: 'Pick 1-3 use cases' };
  if (tags.length > 8 || !tags.every((t) => /^[a-z0-9-]{2,24}$/.test(t)))
    return { ok: false, error: 'Up to 8 tags: lowercase letters, digits and dashes' };
  if (version && !/^\d+(\.\d+){0,3}([-+][\w.]+)?$/.test(version)) return { ok: false, error: 'Version must look like 1.0.0' };
  if (minVersion && !/^\d+(\.\d+){0,3}$/.test(minVersion))
    return { ok: false, error: 'Minimum platform version must look like 7.4.0' };
  if (source && (!/^https:\/\/[^\s]+$/.test(source) || source.length > 300))
    return { ok: false, error: 'Source must be an https URL' };
  if (changes.length > 500) return { ok: false, error: 'What changed is longer than 500 characters' };
  // An enhanced fork of a Content Hub connector: shape-checked here so junk never
  // reaches the pipeline, which is the one that knows the hub snapshot.
  let enhances: SubmissionMeta['enhances'] = null;
  if (m.enhances != null) {
    if (typeof m.enhances !== 'object' || Array.isArray(m.enhances))
      return { ok: false, error: 'Fork details must name the Content Hub connector' };
    const e = m.enhances as Record<string, unknown>;
    const connector = str(e.connector).toLowerCase();
    const eVersion = str(e.version);
    const eChanges = str(e.changes).replace(/\s+/g, ' ');
    if (connector && !/^[\w.-]{1,80}$/.test(connector))
      return { ok: false, error: 'Fork: use the Content Hub connector\u2019s machine name, e.g. "aws"' };
    if (eVersion.length > 20) return { ok: false, error: 'Fork version must be short, like 3.2.0' };
    if (eChanges.length > 500) return { ok: false, error: 'Fork changes are longer than 500 characters' };
    if (connector) {
      // Mirrors the pipeline's to_meta: the two optional parts are dropped when blank.
      enhances = eVersion || eChanges ? { connector, ...(eVersion ? { version: eVersion } : {}), ...(eChanges ? { changes: eChanges } : {}) } : { connector };
    }
  }
  if (m.rightsConfirmed !== true) return { ok: false, error: 'Confirm you have the right to share this' };

  const packs = parseSolutionPacks(m.solutionPacks);
  if (!packs.ok) return packs;
  const forks = parseOfficialFork(m.officialFork);
  if (!forks.ok) return forks;
  const requirements: SubmissionMeta['requirements'] = [];
  if (m.requirements != null) {
    if (!Array.isArray(m.requirements) || m.requirements.length > 10) return { ok: false, error: 'List up to 10 requirements' };
    for (const entry of m.requirements) {
      if (!entry || typeof entry !== 'object' || Array.isArray(entry)) return { ok: false, error: 'Invalid requirement' };
      const e = entry as Record<string, unknown>;
      const kind = str(e.kind), name = str(e.name), source = str(e.source), url = str(e.url);
      if (!['widget', 'connector', 'solution-pack', 'other'].includes(kind) || !name || name.length > 80 ||
          !['content-hub', 'soarshelf', 'external'].includes(source) ||
          (url && (!/^https:\/\/[^\s]+$/.test(url) || url.length > 300)) || (source !== 'content-hub' && !url))
        return { ok: false, error: 'Each requirement needs a type, name, source, and an HTTPS link for soarshelf or external items' };
      requirements.push({ kind, name, source, url });
    }
  }

  return {
    ok: true,
    value: {
      title, summary, description, useCases, tags, version, changes, minVersion, source, enhances,
      solutionPacks: packs.value, officialFork: forks.value, requirements, rightsConfirmed: true
    }
  };
}

/** Shape only: the pipeline decides what a declared pack or fork means. */
function parseSolutionPacks(raw: unknown): Result<SubmissionMeta['solutionPacks']> {
  if (raw == null) return { ok: true, value: [] };
  if (!Array.isArray(raw) || raw.length > 10) return { ok: false, error: 'Solution packs: a list of up to 10 entries' };
  const out: SubmissionMeta['solutionPacks'] = [];
  for (const e of raw) {
    if (!e || typeof e !== 'object' || Array.isArray(e)) return { ok: false, error: 'Each solution pack needs a name' };
    const p = e as Record<string, unknown>;
    const name = str(p.name);
    const minVersion = str(p.minVersion);
    if (!name || name.length > 80) return { ok: false, error: 'Each solution pack needs a name of up to 80 characters' };
    if (minVersion && !/^\d+(\.\d+){0,3}$/.test(minVersion)) return { ok: false, error: 'Solution pack minimum version must look like 7.4.0' };
    out.push(minVersion ? { name, minVersion } : { name });
  }
  return { ok: true, value: out };
}

function parseOfficialFork(raw: unknown): Result<SubmissionMeta['officialFork']> {
  if (raw == null) return { ok: true, value: [] };
  if (!Array.isArray(raw) || raw.length > 20) return { ok: false, error: 'Official forks: a list of up to 20 entries' };
  const out: SubmissionMeta['officialFork'] = [];
  for (const e of raw) {
    if (!e || typeof e !== 'object' || Array.isArray(e)) return { ok: false, error: 'Each official fork needs playbook, of and reason' };
    const f = e as Record<string, unknown>;
    const entry = { playbook: str(f.playbook), of: str(f.of), reason: str(f.reason) };
    if (entry.playbook.length > 200 || entry.of.length > 200 || entry.reason.length > 500)
      return { ok: false, error: 'Official fork: playbook and of up to 200 characters, reason up to 500' };
    out.push(entry);
  }
  return { ok: true, value: out };
}

export type FileKind = 'json' | 'zip' | 'tgz';

/** Extension, size and magic bytes; JSON must at least parse. */
export function checkFile(name: string, bytes: ArrayBuffer): Result<FileKind> {
  const lower = name.toLowerCase();
  const u8 = new Uint8Array(bytes);
  if (lower.endsWith('.json')) {
    if (bytes.byteLength > MAX_JSON) return { ok: false, error: 'Playbook files can be up to 2 MB' };
    try {
      JSON.parse(new TextDecoder('utf-8', { fatal: true, ignoreBOM: false }).decode(u8));
    } catch {
      return { ok: false, error: 'This file is not valid JSON' };
    }
    return { ok: true, value: 'json' };
  }
  if (lower.endsWith('.zip')) {
    if (bytes.byteLength > MAX_ZIP) return { ok: false, error: 'Solution packs can be up to 20 MB' };
    if (!(u8[0] === 0x50 && u8[1] === 0x4b && u8[2] === 0x03 && u8[3] === 0x04))
      return { ok: false, error: 'This file is not a zip archive' };
    return { ok: true, value: 'zip' };
  }
  if (lower.endsWith('.tgz') || lower.endsWith('.tar.gz')) {
    if (bytes.byteLength > MAX_TGZ) return { ok: false, error: 'Connectors and widgets can be up to 10 MB' };
    if (!(u8[0] === 0x1f && u8[1] === 0x8b)) return { ok: false, error: 'This file is not a .tgz archive' };
    return { ok: true, value: 'tgz' };
  }
  return {
    ok: false,
    error: 'Upload a playbook export (.json), a connector or widget (.tgz), or a solution pack or configuration export (.zip)'
  };
}

/** Stored filename: keep it boring. */
export function cleanFilename(name: string): string {
  const base = name.split(/[\\/]/).pop() ?? 'upload';
  return base.replace(/[^\w.\-]+/g, '_').slice(0, 100) || 'upload';
}
