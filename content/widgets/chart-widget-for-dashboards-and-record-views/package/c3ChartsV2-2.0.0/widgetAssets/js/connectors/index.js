/* Copyright start
  MIT License
  Copyright (c) 2025 Fortinet Inc
  Copyright end */
/**
 * Chart-connector registry.
 *
 * A connector is a self-contained chart implementation:
 *   {
 *     id, name, engine ('c3' | 'd3'),
 *     needs:        list of config inputs the edit modal should expose
 *                   (subset of: 'relatedModule','groupByField',
 *                    'secondaryGroupByField','customFilters','topN',
 *                    'gaugeNumeratorValue','dateField','title')
 *     defaults:     partial config the edit modal seeds when the user
 *                   picks this chart type for the first time
 *     render(el, rows, config, services): mounts the chart; returns an
 *                   instance object with .destroy()
 *     demoFixture(): synthetic data used when config.demoMode is true
 *   }
 *
 * Engine helpers (c3.generate, d3 selection bootstrap) live alongside in
 * _base.js. The view controller iterates the registry instead of having
 * a switch on chartType, so adding a new chart type is a matter of
 * dropping a new file in this directory and import-registering it below.
 *
 * UMD: attaches to window.c3chartsConnectors in the browser; CommonJS
 * for the unit tests so we can introspect the registry without a
 * harness boot.
 */
// The factory below is also inlined into c3Connectors.js / d3Connectors.js
// so each file installs the registry synchronously if missing -- some hosts
// (the dev harness's alphabetical asset loader) run those files before
// this one, and deferring registration to a setTimeout fires too late
// (angular bootstrap + controller init() happen on the same task).
function _c3chartsMakeRegistry() {
  var registry = [];
  var byId = {};
  function register(connector) {
    if (!connector || !connector.id) return;
    if (byId[connector.id]) return; // idempotent re-register
    registry.push(connector);
    byId[connector.id] = connector;
  }
  return {
    register: register,
    get: function (id) { return byId[id] || null; },
    list: function () { return registry.slice(); },
    ids: function () { return registry.map(function (c) { return c.id; }); },
  };
}
(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else if (!root.c3chartsConnectors) {
    root.c3chartsConnectors = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  return _c3chartsMakeRegistry();
});
