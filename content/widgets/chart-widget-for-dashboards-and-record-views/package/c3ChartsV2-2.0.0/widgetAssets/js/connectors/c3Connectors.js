/* Copyright start
  MIT License
  Copyright (c) 2025 Fortinet Inc
  Copyright end */
/**
 * c3-engine connectors. Each entry is a thin wrapper around the existing
 * chartService.formatChartData + c3.generate pipeline, registered with
 * different `id`, `needs`, and `demoFixture` so the edit modal and demo
 * mode behave correctly per chart type.
 *
 * Adding a new c3 type usually means dropping one entry into
 * `c3Definitions` below -- no new render code.
 */
(function (root) {
  // Some hosts (e.g. the dev harness's alphabetical asset loader) evaluate
  // this file BEFORE index.js installs the registry. Install one
  // synchronously here if missing -- index.js's IIFE skips installation
  // when the registry already exists, so this is the same registry.
  if (!root.c3chartsConnectors) {
    var _r = []; var _byId = {};
    root.c3chartsConnectors = {
      register: function (c) { if (!c || !c.id || _byId[c.id]) return; _r.push(c); _byId[c.id] = c; },
      get: function (id) { return _byId[id] || null; },
      list: function () { return _r.slice(); },
      ids: function () { return _r.map(function (c) { return c.id; }); },
    };
  }
  var registry = root.c3chartsConnectors;

  function c3Render(el, rows, config, services) {
    var chartData = services.chartService.formatChartData(
      rows, config, config.__activeChartType
    );
    chartData.bindto = el;
    var instance = root.c3.generate(chartData);
    return {
      instance: instance,
      destroy: function () { instance && instance.destroy(); },
    };
  }

  // ---- Demo fixtures ----------------------------------------------------
  // Realistic-shape rows that match what /api/query/<module> returns. Used
  // when config.demoMode === true. Keeps fixture authoring centralized so
  // the showcase widget can render every chart type without SOAR.
  var DEMO = {
    severity: [
      { groupValue: 'Low',      count: 65,  color: '#28B35C', orderIndex: 1 },
      { groupValue: 'Medium',   count: 853, color: '#D2AC1A', orderIndex: 2 },
      { groupValue: 'High',     count: 86,  color: '#DE7A13', orderIndex: 3 },
      { groupValue: 'Critical', count: 4,   color: '#e31b1d', orderIndex: 4 },
    ],
    sla: [
      { groupValue: 'Met',            count: 312, color: '#28B35C', orderIndex: 1 },
      { groupValue: 'Awaiting Action', count: 685, color: '#D2AC1A', orderIndex: 2 },
      { groupValue: 'Missed',         count: 12,  color: '#e31b1d', orderIndex: 3 },
    ],
    sources: [
      { groupValue: 'Armis',           count: 938 },
      { groupValue: 'CrowdStrike',     count: 47 },
      { groupValue: 'Splunk',          count: 31 },
      { groupValue: 'Microsoft Sentinel', count: 22 },
      { groupValue: 'Elastic',         count: 14 },
      { groupValue: 'Cortex XDR',      count: 9 },
      { groupValue: 'User Reported',   count: 5 },
      { groupValue: 'Symantec',        count: 3 },
      { groupValue: 'Carbon Black',    count: 2 },
      { groupValue: 'Other Tool A',    count: 1 },
      { groupValue: 'Other Tool B',    count: 1 },
    ],
    statusBySeverity: [
      // Severity (X-axis) × Status (stack series)
      { groupValue: 'Critical', seriesValue: 'Open',    count: 3 },
      { groupValue: 'Critical', seriesValue: 'Closed',  count: 1 },
      { groupValue: 'High',     seriesValue: 'Open',    count: 41 },
      { groupValue: 'High',     seriesValue: 'In Progress', count: 22 },
      { groupValue: 'High',     seriesValue: 'Closed',  count: 23 },
      { groupValue: 'Medium',   seriesValue: 'Open',    count: 411 },
      { groupValue: 'Medium',   seriesValue: 'In Progress', count: 188 },
      { groupValue: 'Medium',   seriesValue: 'Closed',  count: 254 },
      { groupValue: 'Low',      seriesValue: 'Open',    count: 19 },
      { groupValue: 'Low',      seriesValue: 'Closed',  count: 46 },
    ],
  };

  // ---- Connector definitions -------------------------------------------
  var c3Definitions = [
    {
      id: 'pie', name: 'Pie', class: 'categorical',
      needs: ['title', 'relatedModule', 'groupByField', 'customFilters'],
      demoFixture: function () { return DEMO.severity; },
    },
    {
      id: 'donut', name: 'Donut', class: 'categorical',
      needs: ['title', 'relatedModule', 'groupByField', 'customFilters'],
      demoFixture: function () { return DEMO.severity; },
    },
    {
      id: 'bar', name: 'Bar', class: 'categorical',
      needs: ['title', 'relatedModule', 'groupByField', 'customFilters', 'topN'],
      demoFixture: function () { return DEMO.sources; },
    },
    {
      id: 'horizontal-bar', name: 'Horizontal Bar', class: 'categorical',
      needs: ['title', 'relatedModule', 'groupByField', 'customFilters', 'topN'],
      demoFixture: function () { return DEMO.sources; },
    },
    {
      id: 'line', name: 'Line', class: 'categorical',
      needs: ['title', 'relatedModule', 'groupByField', 'customFilters', 'topN'],
      demoFixture: function () { return DEMO.severity; },
    },
    {
      id: 'area', name: 'Area', class: 'categorical',
      needs: ['title', 'relatedModule', 'groupByField', 'customFilters'],
      demoFixture: function () { return DEMO.severity; },
    },
    {
      id: 'stacked-bar', name: 'Stacked Bar', class: 'stacked',
      needs: ['title', 'relatedModule', 'groupByField', 'secondaryGroupByField', 'customFilters', 'topN'],
      defaults: { secondaryGroupByField: 'status' },
      demoFixture: function () { return DEMO.statusBySeverity; },
    },
    {
      id: 'stacked-area', name: 'Stacked Area', class: 'stacked',
      needs: ['title', 'relatedModule', 'groupByField', 'secondaryGroupByField', 'customFilters'],
      defaults: { secondaryGroupByField: 'status' },
      demoFixture: function () { return DEMO.statusBySeverity; },
    },
    {
      id: 'gauge', name: 'Gauge', class: 'gauge',
      needs: ['title', 'relatedModule', 'groupByField', 'gaugeNumeratorValue', 'customFilters'],
      defaults: { gaugeNumeratorValue: 'Met', groupByField: 'ackSlaStatus' },
      // Per-module overrides applied when the user picks a related module
      // in the edit modal. Keys are the SOAR module type; values shadow
      // the static `defaults` above. Edit controller calls
      // connector.defaultsForModule(module) and seeds any blanks.
      defaultsByModule: {
        alerts:    { groupByField: 'ackSlaStatus', gaugeNumeratorValue: 'Met' },
        incidents: { groupByField: 'state',        gaugeNumeratorValue: 'Open' },
        tasks:     { groupByField: 'status',       gaugeNumeratorValue: 'Closed' },
      },
      demoFixture: function () { return DEMO.sla; },
    },
  ];

  c3Definitions.forEach(function (def) {
    var entry = {
      id: def.id,
      name: def.name,
      engine: 'c3',
      class: def.class,
      needs: def.needs,
      defaults: def.defaults || {},
      render: c3Render,
      demoFixture: def.demoFixture,
    };
    if (def.defaultsByModule) {
      entry.defaultsByModule = def.defaultsByModule;
      entry.defaultsForModule = function (moduleType) {
        return (def.defaultsByModule && def.defaultsByModule[moduleType]) || null;
      };
    }
    registry.register(entry);
  });
})(typeof self !== "undefined" ? self : this);
