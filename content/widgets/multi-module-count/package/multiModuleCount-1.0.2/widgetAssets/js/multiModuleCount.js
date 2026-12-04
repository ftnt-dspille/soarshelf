/* Copyright start
   MIT License
   Copyright (c) 2026 Your Team
   Copyright end */
"use strict";
// Pure logic for the Multi-Module Count widget. No Angular, no DOM, no network:
// the controllers pass data in and render what comes back, and jest exercises
// every rule here directly.
//
// Module wrapper: a plain global (window.MultiModuleCountLogic) plus CommonJS for
// jest. There is deliberately NO AMD branch: the FortiSOAR app shell is a
// RequireJS environment, and a UMD wrapper that calls define() in it dies with
// "Can only have one anonymous define call per script file" (KB 32.3.1).
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module && module.exports) module.exports = api;
  if (root) root.MultiModuleCountLogic = api;
})(typeof window !== "undefined" ? window : undefined, function () {
  var MIN_MODULES = 2;

  function titleCase(moduleName) {
    return String(moduleName || "")
      .replace(/[_-]+/g, " ")
      .replace(/\s+/g, " ")
      .trim()
      .replace(/\b[a-z]/g, function (c) { return c.toUpperCase(); });
  }

  function cleanList(list) {
    var seen = {};
    var out = [];
    (Array.isArray(list) ? list : []).forEach(function (v) {
      if (typeof v !== "string") return;
      var t = v.trim();
      if (!t || seen[t]) return;
      seen[t] = true;
      out.push(t);
    });
    return out;
  }

  // Deep copy of a filter group without Angular's bookkeeping keys ($$hashKey).
  function cloneClean(v) {
    if (Array.isArray(v)) return v.map(cloneClean);
    if (v && typeof v === "object") {
      var out = {};
      Object.keys(v).forEach(function (k) {
        if (k.indexOf("$$") !== 0) out[k] = cloneClean(v[k]);
      });
      return out;
    }
    return v;
  }

  // The filter group one module saved. The platform's filter builder writes
  // {logic, filters}; nested groups live inside `filters`. Always a clean copy.
  function normalizeQuery(q) {
    var out = q && typeof q === "object" ? cloneClean(q) : {};
    out.logic = out.logic === "OR" ? "OR" : "AND";
    out.filters = Array.isArray(out.filters) ? out.filters : [];
    return out;
  }

  // Version 1.0.x saved {statusField, excluded} instead of a filter group. That
  // meant "status not in excluded", through the picklist's itemValue.
  function legacyQuery(raw) {
    var field = (typeof raw.statusField === "string" && raw.statusField.trim()) || "status";
    var excluded = cleanList(raw.excluded);
    return {
      logic: "AND",
      filters: excluded.length ? [{ field: field + ".itemValue", operator: "nin", value: excluded }] : [],
    };
  }

  // One configured module with every default filled in: its name, a label, and
  // the filter group that decides which records are counted (none = every record).
  function normalizeEntry(raw) {
    if (!raw || typeof raw.module !== "string" || !raw.module.trim()) return null;
    var module = raw.module.trim();
    var legacy = !raw.query && (raw.excluded !== undefined || raw.statusField !== undefined);
    return {
      module: module,
      label: (typeof raw.label === "string" && raw.label.trim()) || titleCase(module),
      query: legacy ? legacyQuery(raw) : normalizeQuery(raw.query),
    };
  }

  // The widget config with defaults. A module listed twice would be counted
  // twice, so only its first entry is kept.
  function normalizeConfig(config) {
    var cfg = config || {};
    var seen = {};
    var modules = [];
    (Array.isArray(cfg.modules) ? cfg.modules : []).forEach(function (raw) {
      var e = normalizeEntry(raw);
      if (!e || seen[e.module]) return;
      seen[e.module] = true;
      modules.push(e);
    });
    return {
      title: (typeof cfg.title === "string" && cfg.title.trim()) || "Open records",
      modules: modules,
    };
  }

  // Messages for the edit form; an empty list means the config can be saved.
  function validateConfig(config) {
    var cfg = normalizeConfig(config);
    var problems = [];
    if (cfg.modules.length < MIN_MODULES) {
      problems.push("Choose at least " + MIN_MODULES + " modules.");
    }
    return problems;
  }

  // POST /api/query/<module> body: a count, never rows, over the module's own
  // filter group. The filters are the platform filter builder's output, sent as
  // saved, so any field, operator and nested group it offers works.
  function buildCountQuery(entry) {
    var e = normalizeEntry(entry);
    if (!e) throw new Error("A module is required");
    return {
      logic: e.query.logic,
      filters: e.query.filters,
      aggregates: [{ operator: "countdistinct", field: "*", alias: "total" }],
    };
  }

  // The count from a /api/query response (an $http response or its data).
  // Anything that is not a non-negative whole number is null, never a guess.
  function parseCount(resp) {
    var data = resp && resp.data !== undefined && resp.status !== undefined ? resp.data : resp;
    var members = data && data["hydra:member"];
    if (!Array.isArray(members) || members.length !== 1) return null;
    var total = members[0] && members[0].total;
    if (typeof total === "string" && /^\d+$/.test(total)) total = Number(total);
    return typeof total === "number" && isFinite(total) && total >= 0 && Math.floor(total) === total
      ? total
      : null;
  }

  // Short analyst-facing text for a failed request. No status codes or paths.
  function describeError(err) {
    var status = err && typeof err.status === "number" ? err.status : null;
    if (status === 401 || status === 403 || status === 404) {
      return "No access to this module, or it is not available.";
    }
    if (status === null || status <= 0) return "Could not reach the platform.";
    if (status >= 500) return "The platform could not count this module.";
    return "This module could not be counted.";
  }

  function okRow(entry, count) {
    return { module: entry.module, label: entry.label, ok: true, count: count, message: "" };
  }
  function failedRow(entry, message) {
    return { module: entry.module, label: entry.label, ok: false, count: null, message: message };
  }

  // Turn one module's outcome ({response} or {error}) into a row.
  function toRow(entry, outcome) {
    if (outcome && outcome.error !== undefined) return failedRow(entry, describeError(outcome.error));
    var count = parseCount(outcome && outcome.response);
    return count === null
      ? failedRow(entry, "The platform returned an unexpected answer.")
      : okRow(entry, count);
  }

  // Combine the rows into the headline. The total sums only the modules that
  // were counted; `partial` is true whenever any module is missing from it, and
  // `total` is null when nothing could be counted (never a bare zero).
  function combine(rows) {
    var list = Array.isArray(rows) ? rows : [];
    var counted = list.filter(function (r) { return r.ok; });
    var failed = list.length - counted.length;
    var total = counted.length
      ? counted.reduce(function (sum, r) { return sum + r.count; }, 0)
      : null;
    var note = "";
    if (list.length && !counted.length) {
      note = "No module could be counted.";
    } else if (failed) {
      note = "Partial total: " + failed + " of " + list.length + " " +
        (list.length === 1 ? "module" : "modules") + " could not be counted.";
    }
    return {
      total: total,
      partial: failed > 0 && counted.length > 0,
      allFailed: list.length > 0 && !counted.length,
      failedCount: failed,
      rows: list,
      note: note,
    };
  }

  // Edit-form helpers: shape the platform's answers into what the form shows.

  // The modules a user may pick, from the platform's module list (system modules
  // are left out), sorted by display name.
  function moduleOptions(modules) {
    return (Array.isArray(modules) ? modules : [])
      .filter(function (m) { return m && typeof m.type === "string" && m.type && !m.system; })
      .map(function (m) { return { module: m.type, label: m.name || titleCase(m.type) }; })
      .sort(function (a, b) { return a.label.localeCompare(b.label); });
  }

  // Prepare one module's fields (Entity.fields, a name -> field map) for the
  // platform's filter builder, in place: date-times use the quick picker, and
  // rich-text fields use a plain text input (the builder must not mount a heavy
  // editor inside a filter row). Returns the same map.
  function prepareFilterFields(fields) {
    Object.keys(fields || {}).forEach(function (key) {
      var f = fields[key];
      if (!f) return;
      var rich = f.type === "richtext" || f.type === "html" || f.formType === "richtext" || f.formType === "html";
      if (f.type === "datetime" || f.formType === "datetime") {
        f.type = "datetime.quick";
      } else if (rich) {
        f.type = "text";
        f.formType = "text";
      }
    });
    return fields || {};
  }

  return {
    moduleOptions: moduleOptions,
    normalizeQuery: normalizeQuery,
    prepareFilterFields: prepareFilterFields,
    MIN_MODULES: MIN_MODULES,
    titleCase: titleCase,
    normalizeEntry: normalizeEntry,
    normalizeConfig: normalizeConfig,
    validateConfig: validateConfig,
    buildCountQuery: buildCountQuery,
    parseCount: parseCount,
    describeError: describeError,
    toRow: toRow,
    combine: combine,
  };
});
