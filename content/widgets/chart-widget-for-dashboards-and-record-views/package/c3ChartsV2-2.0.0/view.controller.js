/* Copyright start
  MIT License
  Copyright (c) 2025 Fortinet Inc
  Copyright end */
'use strict';
(function () {
    angular
        .module('cybersponse')
        .controller('c3ChartsV2200Ctrl', c3ChartsV2200Ctrl);

    c3ChartsV2200Ctrl.$inject = ['$scope', '$state', '$timeout', '$resource', '$http', 'API', 'Query', 'chartService', 'config'];

    function c3ChartsV2200Ctrl($scope, $state, $timeout, $resource, $http, API, Query, chartService, config) {
        $scope.processing = true;
        $scope.config = config;

        // ---- Migrate legacy schema (mirrors edit.controller migration) ----
        if ($scope.config.useRelatedData === true && !$scope.config.dataMode) {
            $scope.config.dataMode = 'aggregate';
            if ($scope.config.scopeToCurrentRecord === undefined) {
                $scope.config.scopeToCurrentRecord = true;
            }
        }
        $scope.config.dataMode = $scope.config.dataMode || 'json';
        // View options (added in 1.3.0+ -- pre-existing configs default to the
        // legacy "always show, chart only" behavior).
        if ($scope.config.hideIfEmpty === undefined) $scope.config.hideIfEmpty = false;
        if ($scope.config.hideChartInfo === undefined) $scope.config.hideChartInfo = false;
        $scope.config.viewOption = $scope.config.viewOption || 'chart';
        $scope.showChartPane = $scope.config.viewOption !== 'table';
        $scope.showTablePane = $scope.config.viewOption === 'table' || $scope.config.viewOption === 'both';
        $scope.tableRows = [];
        $scope.tableColumns = [];

        if (!$scope.config.correlationValue) {
            $scope.config.correlationValue =
                'h' + Math.random().toString(36).slice(2, 10);
        }
        // The bind target must be unique per *placement*, not per saved
        // config. Two placements of this widget on one page can carry the same
        // correlationValue (the second configured from a copy of the first),
        // and then document.querySelector('#c3Chart-<id>') resolves to the
        // first widget's div for both -- whichever renders last wins and the
        // other pane sits empty.
        //
        // `config.wid` is the host-assigned per-placement id (this is what the
        // stock dataVisualization / funnelchart widgets key their containers
        // off). Fall back to correlationValue + $scope.$id, which is unique per
        // controller instantiation, for hosts that don't inject it.
        // The id is used as a `#selector`, so anything outside [A-Za-z0-9_-]
        // is replaced: a `.` (e.g. a versioned "c3ChartsV2-2.0.0" wid) makes
        // querySelector throw and the chart never binds.
        $scope.chartDomId = ('c3Chart-' + ($scope.config.wid ||
            ($scope.config.correlationValue + '-' + $scope.$id)))
            .replace(/[^A-Za-z0-9_-]/g, '-');
        $scope.init = init;
        $scope.errMsg = "No records matching the specified query exist.";
        $scope.isViewPanelPage = $state.current && $state.current.name.indexOf('viewPanel') !== -1;
        $scope.currentModule = $state.params.module;
        $scope.currentRecordId = $state.params.id;

        // Viewer chart-type switcher state. activeChartType is initialized
        // from the saved config and held in $scope only -- never written back,
        // so each viewer's session-local choice doesn't change the saved
        // default for everyone else.
        $scope.activeChartType = $scope.config.chartType;
        $scope.allowedTypes = ($scope.config.allowTypeSwitch && Array.isArray($scope.config.allowedTypes))
            ? $scope.config.allowedTypes
            : [];
        $scope.showTypeSwitcher = !!$scope.config.allowTypeSwitch && $scope.allowedTypes.length > 1;

        // Keep the last-fetched aggregated rows so the switcher can re-render
        // without hitting SOAR again.
        var lastRows = null;
        // Bumped on every init() so a slow loader from a prior run
        // can't flip noData/render after the user already retriggered.
        var loadGen = 0;

        const DEBUG_PREFIX = '[C3Charts]';

        function init() {
            console.log(`${DEBUG_PREFIX} INIT - dataMode: ${$scope.config.dataMode}, scope: ${$scope.config.scopeToCurrentRecord}, isViewPanelPage: ${$scope.isViewPanelPage}`);
            // Clear stale empty-state on (re-)init so the spinner shows
            // alone rather than flashing the previous run's no-data card
            // before the new fetch resolves.
            $scope.noData = false;
            $scope.processing = true;
            var gen = ++loadGen;

            // Connector dispatch -- registry knows the engine, defaults, and
            // demoFixture for each chart type. A missing registration falls
            // through to the legacy c3 path (covers older saved configs that
            // were created before the registry existed).
            var registry = window.c3chartsConnectors;
            var connector = registry && registry.get($scope.config.chartType);
            // The connector script files (especially d3Connectors.js) are
            // loaded as <script> tags inside view.html; in some host
            // configurations the controller instantiates before those scripts
            // have evaluated. Retry briefly so we don't fall through to the
            // legacy /api/query path for a chartType the registry will know
            // about a tick later.
            if (!connector && (registry || true)) {
                if (init._retries == null) init._retries = 0;
                if (init._retries < 10) {
                    init._retries++;
                    $timeout(init, 50, false);
                    return;
                }
            }
            init._retries = 0;
            $scope.activeConnector = connector;

            // Demo mode: skip the SOAR call entirely and render the
            // connector's bundled fixture. Useful for showcase dashboards
            // and for d3 connectors whose live data path isn't wired up.
            if ($scope.config.demoMode && connector && connector.demoFixture) {
                lastRows = connector.demoFixture();
                buildAggregateTable(lastRows);
                renderFromRows();
                $scope.processing = false;
                return;
            }

            // Connector-defined live loader (most d3 charts and any c3
            // chart that needs a non-standard payload). Returns a promise
            // resolving to the rows in the connector's expected shape.
            if (connector && typeof connector.loadData === 'function') {
                connector.loadData($scope.config, {
                    $http: $http, API: API, Query: Query,
                }).then(function (rows) {
                    if (gen !== loadGen) return; // superseded by a newer init()
                    lastRows = rows || [];
                    if (lastRows.length === 0) {
                        $scope.noData = true;
                        $scope.errMsg = 'No data found. Enable demo mode in the edit modal to preview the chart with sample data.';
                    } else {
                        buildAggregateTable(lastRows);
                        renderFromRows();
                    }
                }).catch(function (err) {
                    if (gen !== loadGen) return;
                    console.error(`${DEBUG_PREFIX} ${connector.id} LOAD - Error:`, err);
                    $scope.noData = true;
                    $scope.errMsg = 'Error loading chart data.';
                }).finally(function () {
                    if (gen !== loadGen) return;
                    $scope.processing = false;
                });
                return;
            }

            // d3 connectors without loadData fall back to demo mode so the
            // user always sees something rather than a silent blank.
            if (connector && connector.engine === 'd3') {
                console.log(`${DEBUG_PREFIX} ${connector.id}: no live loader; rendering demo fixture`);
                lastRows = connector.demoFixture ? connector.demoFixture() : [];
                renderFromRows();
                $scope.processing = false;
                return;
            }

            if ($scope.config.dataMode === 'aggregate') {
                loadAggregateChart();
            } else {
                loadStaticDataChart();
            }
        }

        function loadStaticDataChart() {
            if (!$scope.config.customResource) {
                $scope.noData = true;
                $scope.processing = false;
                return;
            }
            $resource(API.QUERY + $scope.config.customResource + '?$limit=1').save($scope.config.customFilters).$promise.then(function(data) {
                var members = (data && data['hydra:member']) || [];
                if (members.length == 0) {
                    $scope.noData = true;
                    $scope.processing = false;
                } else {
                    let moduleChartData = members[0][$scope.config.customDataField];
                    buildStaticTable(moduleChartData);
                    renderChart(moduleChartData);
                }
            }).catch(function(error) {
                console.error(`${DEBUG_PREFIX} STATIC - Error:`, error);
            }).finally(function() {
                $scope.processing = false;
            });
        }

        // Flatten C3-style chart data ({columns:[[name, v1, v2,...]]}) into a
        // 2-column table. For other shapes, just dump key/value pairs.
        function buildStaticTable(d) {
            $scope.tableColumns = [];
            $scope.tableRows = [];
            if (!d) return;
            if (Array.isArray(d.columns)) {
                $scope.tableColumns = ['Series', 'Value'];
                d.columns.forEach(function (col) {
                    if (!Array.isArray(col) || col.length < 2) return;
                    var name = col[0];
                    for (var i = 1; i < col.length; i++) {
                        $scope.tableRows.push([name, col[i]]);
                    }
                });
            } else if (typeof d === 'object') {
                $scope.tableColumns = ['Key', 'Value'];
                Object.keys(d).forEach(function (k) {
                    $scope.tableRows.push([k, JSON.stringify(d[k])]);
                });
            }
        }

        function loadAggregateChart() {
            // Scope only when explicitly requested AND we're on a view panel
            // with a current record -- otherwise SOAR gets a non-existent
            // filter or an empty uuid list.
            var useScope = $scope.config.scopeToCurrentRecord && $scope.isViewPanelPage && $scope.currentRecordId;
            var scopeModule = useScope ? $scope.currentModule : null;
            var scopeId = useScope ? $scope.currentRecordId : null;

            var queryObject = chartService.buildAggregationQuery($scope.config, scopeModule, scopeId);
            var query = new Query(queryObject);

            $http.post(API.QUERY + $scope.config.relatedModule, query.getQuery(true))
                .then(function(response) {
                    if (response.data && response.data['hydra:member'] && response.data['hydra:member'].length > 0) {
                        lastRows = response.data['hydra:member'];
                        buildAggregateTable(lastRows);
                        renderFromRows();
                    } else {
                        $scope.noData = true;
                        $scope.errMsg = "No data found for the selected criteria.";
                    }
                })
                .catch(function(error) {
                    console.error(`${DEBUG_PREFIX} QUERY - Error:`, error);
                    $scope.noData = true;
                    $scope.errMsg = "Error loading chart data.";
                })
                .finally(function() {
                    $scope.processing = false;
                });
        }

        function buildAggregateTable(rows) {
            // SOAR's aggregate response is {count, groupValue, color?, orderIndex?}.
            // Surface group + count; drop the picklist styling columns.
            var label = $scope.config.groupByField || 'Group';
            $scope.tableColumns = [label, 'Count'];
            $scope.tableRows = (rows || []).map(function (r) {
                return [r.groupValue == null ? '(none)' : r.groupValue, r.count];
            });
        }

        function renderFromRows() {
            if (!lastRows) return;
            // Track the active type so the connector / chartService formatter
            // can react to the viewer-side type switcher.
            $scope.config.__activeChartType = $scope.activeChartType;
            renderChart();
        }

        $scope.setActiveChartType = function(t) {
            if (!$scope.allowedTypes || $scope.allowedTypes.indexOf(t) === -1) return;
            $scope.activeChartType = t;
            renderFromRows();
        };

        function renderChart() {
            // viewOption=table hides the chart container entirely; calling
            // the renderer against a missing div throws and would flip
            // $scope.noData. Skip rendering -- table view doesn't need it.
            if (!$scope.showChartPane) {
                $timeout(function() { $scope.processing = false; }, 0, false);
                return;
            }
            $timeout(function() {
                // c3.js is injected via a dynamic <script> tag in view.html,
                // so on a hard page refresh the data fetch can resolve before
                // c3 is on window. Without waiting, c3.generate is undefined,
                // renderChart's catch flips noData=true, and the chart only
                // appears after the user clicks the refresh icon (by which
                // point the CDN has loaded). Retry briefly until c3 is ready.
                var needsC3 = !$scope.activeConnector || $scope.activeConnector.engine !== 'd3';
                if (needsC3 && (typeof window === 'undefined' || !window.c3 || !window.c3.generate)) {
                    if (renderChart._c3Retries == null) renderChart._c3Retries = 0;
                    if (renderChart._c3Retries < 100) { // ~5s
                        renderChart._c3Retries++;
                        $timeout(renderChart, 50, false);
                        return;
                    }
                }
                renderChart._c3Retries = 0;
                if ($scope.chart) {
                    try { $scope.chart.destroy(); } catch (e) { /* registry-instance shape only */ }
                    $scope.chart = null;
                }
                var bindSelector = '#' + $scope.chartDomId;
                var el = document.querySelector(bindSelector);
                try {
                    if ($scope.activeConnector) {
                        $scope.chart = $scope.activeConnector.render(el || bindSelector, lastRows, $scope.config, {
                            chartService: chartService,
                        });
                        $scope.noData = false;
                    } else {
                        // Legacy fallback: chartType not in registry.
                        var chartData = chartService.formatChartData(lastRows, $scope.config, $scope.activeChartType);
                        chartData.bindto = bindSelector;
                        var inst = c3.generate(chartData);
                        $scope.chart = { instance: inst, destroy: function () { inst && inst.destroy(); } };
                        $scope.noData = false;
                    }
                } catch (error) {
                    console.error(`${DEBUG_PREFIX} RENDER - Error:`, error);
                    $scope.noData = true;
                    $scope.errMsg = "Error rendering chart.";
                }
            }, 0, false);
        }

        $scope.toggleChartOpenState = function() {
            $scope.showChart = !$scope.showChart;
        };

        // When `hideIfEmpty` is on, swap the no-data card for an outright
        // hidden widget. Watching $scope.noData keeps it in sync if init() is
        // re-run via the refresh button.
        $scope.$watch('noData', function (n) {
            $scope.hideWidget = !!($scope.config.hideIfEmpty && n);
        });

        $scope.$on("$destroy", function() {
            if ($scope.chart) {
                $scope.chart.destroy();
            }
        });

        init();
    }
})();
