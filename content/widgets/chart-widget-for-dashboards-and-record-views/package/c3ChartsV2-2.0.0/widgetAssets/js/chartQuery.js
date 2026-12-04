"use strict";
// Pure payload-builder for the c3charts widget. Extracted from chartService.js
// so integration tests can import it under Node and exercise the SAME code
// the widget ships in the browser. Do not introduce Angular dependencies here.
//
// UMD: attaches to `window.c3chartsChartQuery` in the browser; `module.exports`
// in Node. chartService.js consumes the browser global.

(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.c3chartsChartQuery = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  // Heuristic: matches the field-name conventions used by SOAR picklist
  // attributes. Kept in lockstep with edit.controller's groupable-field
  // selector, which gates groupby on these same patterns.
  var PICKLIST_PATTERNS = [
    "status", "priority", "severity", "type", "category",
    "classification", "state", "phase", "level",
    // Module-specific picklist names that don't fit the generic patterns
    // above. Add here when a new groupBy example surfaces a 500 from
    // /api/query because the `.itemValue` suffix wasn't applied.
    "reputation", "tlp",
  ];

  function isPicklistField(fieldName) {
    if (!fieldName) return false;
    var lower = String(fieldName).toLowerCase();
    return PICKLIST_PATTERNS.some(function (p) { return lower.indexOf(p) !== -1; });
  }

  // How to group by `fieldName`. `fieldKinds` (from chartService, built off
  // module metadata) is authoritative; the name heuristic is the fallback for
  // callers without metadata. A lookup must be grouped by a scalar on the
  // linked record -- `groupby <lookup>` bare is a 500 from /api/query.
  function groupSpec(fieldName, fieldKinds) {
    var kind = fieldKinds && fieldKinds[fieldName];
    if (kind && kind.kind === "lookup") {
      return { path: fieldName + "." + (kind.display || "name"), picklist: false };
    }
    if ((kind && kind.kind === "picklist") || (!kind && isPicklistField(fieldName))) {
      return { path: fieldName + ".itemValue", picklist: true };
    }
    return { path: fieldName, picklist: false };
  }

  function deepClone(o) {
    return o == null ? o : JSON.parse(JSON.stringify(o));
  }

  /**
   * Build the /api/query/<module> POST body that c3charts uses to fetch
   * aggregated data. `config` is the widget's saved configuration object;
   * `currentModule`/`currentRecordId` scope the query to records linked to a
   * specific record (view-panel mode) and are omitted on dashboards.
   *
   * Mirrors the shape SOAR's FilterQueryBuilder accepts; deviates from the
   * naive shape in three places that matter for the e2e tests:
   *   - empty/half-formed `customFilters.filters` rows are dropped (cs-conditional
   *     leaves them when the user toggles modes mid-edit),
   *   - picklist filter values get UUID-extracted from {@id|.uuid|.itemValue},
   *   - bare-relation picklist filters get `type:"object"` so SOAR doesn't
   *     silently mismatch on the related-attribute join.
   */
  function buildAggregationQuery(config, currentModule, currentRecordId, scopeField, fieldKinds) {
    var queryObject = deepClone(config.customFilters) || {};

    if (!queryObject.filters) queryObject.filters = [];

    queryObject.filters = queryObject.filters
      .filter(function (f) {
        if (!f || typeof f.field !== "string" || !f.field) return false;
        if (f.field.indexOf("null.") === 0 || f.field === "null") return false;
        if (f.value === null || f.value === undefined) return false;
        if (Array.isArray(f.value)) {
          var clean = f.value
            .map(function (v) {
              if (v && typeof v === "object") {
                if (typeof v.uuid === "string") return v.uuid;
                if (typeof v["@id"] === "string") {
                  var parts = v["@id"].split("/");
                  return parts[parts.length - 1];
                }
                if (typeof v.itemValue === "string") return v.itemValue;
              }
              return v;
            })
            .filter(function (v) { return v !== null && v !== undefined && v !== ""; });
          if (clean.length === 0) return false;
          f.value = clean;
        }
        return true;
      })
      .map(function (f) {
        if (f.field.indexOf(".") === -1 && isPicklistField(f.field)) {
          return Object.assign({}, f, { type: "object" });
        }
        return f;
      });

    queryObject.logic = queryObject.logic || "AND";

    if (Array.isArray(queryObject.sort)) {
      queryObject.sort = queryObject.sort.filter(function (s) {
        return s && typeof s === "object" && s.field && s.direction;
      });
      if (queryObject.sort.length === 0) delete queryObject.sort;
    } else {
      delete queryObject.sort;
    }

    if (currentModule && currentRecordId) {
      // Scope to the host record by the RELATION ATTRIBUTE, not the module
      // type. Those two are the same string on stock modules (alerts carry an
      // `incidents` attribute pointing at `incidents`), which is why the module
      // type worked for so long -- but a module whose attribute is named
      // differently from its target's type (ZTPF: attribute `ztpfRunGroups`
      // -> type `ztpf_run_groups`) makes SOAR reject the whole query with
      // "Field:<type> does not exist in module definition". chartService
      // resolves the real attribute name from metadata and passes it here;
      // the module type stays the fallback for callers that don't.
      //
      // The operator MUST be `in`. A relation filter with `eq` is accepted and
      // then SILENTLY IGNORED -- the aggregate comes back scoped to nothing,
      // i.e. the entire module, while the footer still claims the chart is
      // limited to related records. Live-verified against 8.0.0.
      queryObject.filters.push({
        field: (scopeField || currentModule) + ".uuid",
        operator: "in",
        value: [currentRecordId],
      });
    }

    queryObject.aggregates = [
      { operator: "count", field: "*", alias: "count" },
    ];

    var primary = groupSpec(config.groupByField, fieldKinds);
    if (primary.picklist) {
      queryObject.aggregates.push({
        operator: "groupby", field: config.groupByField + ".color", alias: "color",
      });
      queryObject.aggregates.push({
        operator: "groupby", field: config.groupByField + ".orderIndex", alias: "orderIndex",
      });
      queryObject.sort = [{ field: config.groupByField + ".orderIndex", direction: "ASC" }];
    }

    queryObject.aggregates.push({
      operator: "groupby", field: primary.path, alias: "groupValue",
    });

    // Stacked / two-dimensional groupby. The second dimension becomes the
    // stack series in formatChartData; the primary `groupByField` stays as
    // the X-axis bucket. Picklist names get the same `.itemValue` suffix
    // as the primary so SOAR returns the human label.
    if (config.secondaryGroupByField) {
      var secondary = groupSpec(config.secondaryGroupByField, fieldKinds);
      queryObject.aggregates.push({
        operator: "groupby", field: secondary.path, alias: "seriesValue",
      });
      // When the stack dimension is a picklist, also pull its value color so
      // stacked charts can tint each series with the picklist color (mirrors
      // the primary group's `.color` aggregate, keyed by `seriesValue`).
      if (secondary.picklist) {
        queryObject.aggregates.push({
          operator: "groupby",
          field: config.secondaryGroupByField + ".color",
          alias: "seriesColor",
        });
      }
    }

    return queryObject;
  }

  return {
    buildAggregationQuery: buildAggregationQuery,
    isPicklistField: isPicklistField,
    groupSpec: groupSpec,
  };
});
