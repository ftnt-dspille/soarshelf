/* Copyright start
  MIT License
  Copyright (c) 2025 Fortinet Inc
  Copyright end */
'use strict';

(function () {
    angular
        .module('cybersponse')
        .factory('chartService', chartService);

    chartService.$inject = ['$q', '$http', 'API', 'Query', 'Entity', 'appModulesService', 'modelMetadatasService'];

    function chartService($q, $http, API, Query, Entity, appModulesService, modelMetadatasService) {
        // Chart types whose underlying data shape is identical, so the
        // viewer can flip between them without re-querying. Used both by
        // edit.controller (to derive default `allowedTypes`) and by
        // view.controller (to validate the active type before rendering).
        var CHART_TYPE_CLASSES = {
            categorical: ['pie', 'donut', 'bar', 'horizontal-bar'],
            timeseries:  ['line', 'area', 'spline'],
            stacked:     ['stacked-bar', 'stacked-area'],
            // Gauges and d3-rendered chart types are members of their own
            // single-type "classes" so the viewer chart-type switcher won't
            // suggest flipping a gauge into a pie or vice versa.
            gauge:           ['gauge'],
            mitreheatmap:    ['mitre-heatmap'],
            calendarheatmap: ['calendar-heatmap']
        };

        var service = {
            getRelatedModules: getRelatedModules,
            buildAggregationQuery: buildAggregationQuery,
            formatChartData: formatChartData,
            getFieldMetadata: getFieldMetadata,
            CHART_TYPE_CLASSES: CHART_TYPE_CLASSES,
            classOfChartType: classOfChartType,
            compatibleChartTypes: compatibleChartTypes
        };

        return service;

        function classOfChartType(type) {
            for (var k in CHART_TYPE_CLASSES) {
                if (CHART_TYPE_CLASSES[k].indexOf(type) !== -1) return k;
            }
            return null;
        }
        function compatibleChartTypes(type) {
            var k = classOfChartType(type);
            return k ? CHART_TYPE_CLASSES[k].slice() : [type];
        }

        // In SOAR metadata, an attribute that references another module
        // carries the related module's type as its own `type`, plus an
        // optional `dataSource.model`. Picklists/scalars use primitive types
        // ("string", "integer", "picklists", "object", ...). We want only
        // attributes that point at a real module and aren't self-references.
        function attrTargetModule(attr) {
            if (!attr) return null;
            return (attr.dataSource && attr.dataSource.model) || attr.type || null;
        }

        /**
         * Modules linked to currentModule -- both forward (an attribute on
         * currentModule points at module X) and reverse (an attribute on
         * module X points at currentModule). Resolves to the {type, name}
         * shape the dropdown expects.
         */
        function getRelatedModules(currentModule) {
            return appModulesService.load().then(function(modules) {
                var byType = {};
                modules.forEach(function(m) { byType[m.type] = m; });
                var currentMeta = modelMetadatasService.getMetadataByModuleType(currentModule);
                if (!currentMeta) return [];

                var related = {};
                // Forward: attributes on the current module whose target
                // type matches another known module.
                (currentMeta.attributes || []).forEach(function(a) {
                    var t = attrTargetModule(a);
                    if (t && t !== currentModule && byType[t]) related[t] = true;
                });
                // Reverse: any module whose metadata has an attribute
                // pointing back at currentModule.
                modules.forEach(function(m) {
                    if (m.type === currentModule) return;
                    var meta = modelMetadatasService.getMetadataByModuleType(m.type);
                    if (!meta) return;
                    var hit = (meta.attributes || []).some(function(a) {
                        return attrTargetModule(a) === currentModule;
                    });
                    if (hit) related[m.type] = true;
                });

                return Object.keys(related)
                    .map(function(t) { return byType[t]; })
                    .filter(Boolean)
                    .sort(function(a, b) { return (a.name || '').localeCompare(b.name || ''); });
            });
        }

        /**
         * Build aggregation query for chart data.
         *
         * If `currentModule` and `currentRecordId` are both provided, the
         * query is scoped to records linked to that record (the original
         * "related-module on a view panel" behavior). When they're omitted
         * (dashboard / reporting / "chart any module"), no cross-module
         * filter is added and the query aggregates across all records of
         * `config.relatedModule`.
         */
        function buildAggregationQuery(config, currentModule, currentRecordId) {
            // Delegate to the standalone payload builder in chartQuery.js so
            // integration tests exercise the same code that ships. The script
            // tag in view.html guarantees window.c3chartsChartQuery is loaded
            // before this service is instantiated.
            return window.c3chartsChartQuery.buildAggregationQuery(
                config, currentModule, currentRecordId,
                relationAttributeName(config.relatedModule, currentModule),
                groupFieldKinds(config)
            );
        }

        /**
         * {fieldName: {kind:'picklist'|'lookup', display}} for the group-by
         * fields, read from module metadata. A lookup groups by the first
         * field in its target module's displayName template ("{{ name }}").
         * Fields metadata can't answer are left out, and chartQuery falls
         * back to its name heuristic for them.
         */
        function groupFieldKinds(config) {
            if (!modelMetadatasService ||
                typeof modelMetadatasService.getMetadataByModuleType !== 'function') return null;
            var meta = modelMetadatasService.getMetadataByModuleType(config.relatedModule);
            if (!meta) return null;
            var kinds = {};
            [config.groupByField, config.secondaryGroupByField].forEach(function(name) {
                if (!name) return;
                var attr = (meta.attributes || []).filter(function(a) { return a.name === name; })[0];
                if (!attr) return;
                if (attr.formType === 'picklist' || attr.type === 'picklists') {
                    kinds[name] = { kind: 'picklist' };
                    return;
                }
                // attrTargetModule echoes `type` for scalars too ("string"), so
                // it only counts as a lookup when that type is a real module.
                var target = attrTargetModule(attr);
                var tmeta = target && modelMetadatasService.getMetadataByModuleType(target);
                if (tmeta) {
                    var m = /\{\{\s*([A-Za-z0-9_]+)/.exec(tmeta.displayName || '');
                    kinds[name] = { kind: 'lookup', display: m ? m[1] : 'name' };
                }
            });
            return kinds;
        }

        /**
         * Name of the attribute on `module` that points at `targetModule`.
         *
         * The scope filter has to name this attribute, not the target's module
         * type. They coincide on stock modules, so the difference stayed
         * invisible until a module named its relation differently from the
         * type it points at -- SOAR then rejects the query outright with
         * "Field:<type> does not exist in module definition". Returns null when
         * metadata can't answer, and the caller falls back to the module type.
         */
        function relationAttributeName(module, targetModule) {
            if (!module || !targetModule) return null;
            if (!modelMetadatasService ||
                typeof modelMetadatasService.getMetadataByModuleType !== 'function') return null;
            var meta = modelMetadatasService.getMetadataByModuleType(module);
            if (!meta) return null;
            var hit = (meta.attributes || []).filter(function(a) {
                return attrTargetModule(a) === targetModule && a.name;
            })[0];
            return hit ? hit.name : null;
        }

        /**
         * Format aggregated data into C3 chart format.
         *
         * `overrideType` lets the viewer-side chart-type switcher render an
         * alternate type without mutating the saved config. Falls back to
         * `config.chartType` when omitted.
         */
        function formatChartData(aggregatedData, config, overrideType) {
            var renderType = overrideType || config.chartType || 'pie';

            // ---- Gauge: single 0-100 percentage value ---------------------
            // Numerator = sum of counts whose groupValue matches
            // config.gaugeNumeratorValue. Denominator = total. A gauge is
            // designed to answer "what % of records are in state X" -- most
            // common SOC use being SLA met %.
            if (renderType === 'gauge') {
                return formatGauge(aggregatedData, config);
            }

            // ---- Two-dimensional groupby (stacked) ------------------------
            // chartQuery emits both `groupValue` (X-axis bucket) and
            // `seriesValue` (stacking dimension) when secondaryGroupByField
            // is set. Pivot rows into one column per series.
            var hasSeries = !!(config.secondaryGroupByField) &&
                aggregatedData.some(function (r) { return r && r.seriesValue != null; });

            // c3's data.type doesn't accept 'horizontal-bar' or our 'stacked-*'
            // synonyms -- those are bar/area with axis.rotated and data.groups.
            var c3Type = renderType;
            if (renderType === 'horizontal-bar') c3Type = 'bar';
            else if (renderType === 'stacked-bar') c3Type = 'bar';
            else if (renderType === 'stacked-area') c3Type = 'area';

            var chartData = {
                data: { columns: [], type: c3Type }
            };

            var columns;
            var seriesNames = null;
            var xCategories = null;

            if (hasSeries) {
                var pivot = pivotForStacked(aggregatedData, config);
                columns = pivot.columns;
                seriesNames = pivot.seriesNames;
                xCategories = pivot.xCategories;
                chartData.data.groups = [seriesNames];
            } else {
                // Single-dimension: each row becomes its own column [label, count].
                columns = aggregatedData.map(function (item) {
                    var label = item.groupValue == null ? 'Unknown' : String(item.groupValue);
                    var count = item.count || 0;
                    return [label, count];
                });

                // Top-N collapse (single-dimension only). Sorts desc by count,
                // keeps top N as-is, and sums the tail into a single "Other"
                // column. Picklist categorical charts (pie/donut/bar) get
                // dramatically more readable on long-tail data like alert
                // sources or MITRE techniques. No-op when topN <= 0 / unset
                // / not exceeded.
                var topN = Number(config.topN) || 0;
                if (topN > 0 && columns.length > topN) {
                    columns.sort(function (a, b) { return (b[1] || 0) - (a[1] || 0); });
                    var keep = columns.slice(0, topN);
                    var other = columns.slice(topN).reduce(function (s, c) { return s + (c[1] || 0); }, 0);
                    if (other > 0) keep.push(['Other', other]);
                    columns = keep;
                }
            }

            // Axis charts need ONE series spread over N categories. Handing
            // them the pie shape ([label, count] per group) makes N series of
            // one point each: every bar lands in category slot 0, the axis
            // shows only the first label, and the tooltip title reads "0".
            var AXIS_TYPES = ['bar', 'horizontal-bar', 'stacked-bar', 'line', 'area', 'stacked-area'];
            var singleSeriesAxis = !hasSeries && AXIS_TYPES.indexOf(renderType) !== -1;
            if (singleSeriesAxis) {
                xCategories = columns.map(function (c) { return c[0]; });
                columns = [['Count'].concat(columns.map(function (c) { return c[1]; }))];
                chartData.legend = { show: false };
            }

            chartData.data.columns = columns;

            if (xCategories) {
                chartData.axis = chartData.axis || {};
                chartData.axis.x = chartData.axis.x || { type: 'category' };
                chartData.axis.x.categories = xCategories;
            }

            // Configure chart based on type
            switch (renderType) {
                case 'donut':
                    chartData.donut = {
                        title: "Total: " + aggregatedData.reduce((sum, item) => sum + (item.count || 0), 0),
                        label: {
                            format: function (value, ratio, id) {
                                return id + ': ' + value + ' (' + Math.round(ratio * 100) + '%)';
                            }
                        }
                    };
                    chartData.data.type = 'donut';
                    break;

                case 'pie':
                    chartData.pie = {
                        label: {
                            format: function (value, ratio, id) {
                                return id + ': ' + value + ' (' + Math.round(ratio * 100) + '%)';
                            }
                        }
                    };
                    break;

                case 'bar':
                case 'horizontal-bar':
                case 'stacked-bar':
                case 'stacked-area':
                    chartData.axis = chartData.axis || {};
                    chartData.axis.rotated = renderType === 'horizontal-bar';
                    chartData.axis.x = chartData.axis.x || {
                        type: 'category',
                        categories: hasSeries ? xCategories : columns.map(col => col[0]),
                    };
                    chartData.axis.y = countAxis(columns, hasSeries);
                    if (renderType === 'bar' || renderType === 'stacked-bar' || renderType === 'horizontal-bar') {
                        chartData.bar = { width: { ratio: 0.8 } };
                    }
                    break;

                case 'line':
                case 'area':
                    chartData.axis = chartData.axis || {};
                    chartData.axis.x = chartData.axis.x || {
                        type: 'category',
                        categories: hasSeries ? xCategories : columns.map(col => col[0]),
                    };
                    chartData.axis.y = countAxis(columns, hasSeries);
                    if (renderType === 'line') {
                        chartData.point = { show: true };
                    }
                    break;
            }

            // Add colors if available from picklist values. Single-dimension
            // charts tint each slice/bar by the primary group's picklist color
            // (`item.color`, keyed by groupValue). Stacked charts tint each
            // *series* (the stack dimension) by the secondary picklist's color
            // (`item.seriesColor`, keyed by seriesValue) -- c3 keys series
            // colors by series id, so the map must be on the stack values.
            if (aggregatedData.some(item => item.seriesColor)) {
                var seriesColors = {};
                aggregatedData.forEach(function(item) {
                    if (item.seriesColor && item.seriesValue) {
                        seriesColors[item.seriesValue] = item.seriesColor;
                    }
                });
                chartData.data.colors = seriesColors;
            } else if (aggregatedData.some(item => item.color)) {
                var colors = {};
                aggregatedData.forEach(function(item) {
                    if (item.color && item.groupValue) {
                        colors[item.groupValue] = item.color;
                    }
                });
                if (singleSeriesAxis) {
                    // One series, so color per bar by its category's picklist color.
                    chartData.data.color = function (color, d) {
                        var cat = d && d.index != null ? xCategories[d.index] : null;
                        return (cat != null && colors[cat]) || color;
                    };
                } else {
                    chartData.data.colors = colors;
                }
            }

            // Add tooltips
            chartData.tooltip = {
                format: {
                    title: function (d) {
                        return xCategories && xCategories[d] != null ? xCategories[d] : d;
                    },
                    value: function (value, ratio, id) {
                        var format = d3.format(',');
                        return format(value) + (ratio ? ' (' + Math.round(ratio * 100) + '%)' : '');
                    }
                }
            };

            // Viewer-facing label toggles (edit modal → Labels).
            if (config.hideLegend) chartData.legend = { show: false };
            if (config.hideAxisLabel && chartData.axis && chartData.axis.y) {
                delete chartData.axis.y.label;
            }

            return chartData;
        }

        // Counts are whole numbers, so the value axis must never tick at 0.2.
        // Small ranges get an explicit 0..max tick per integer; larger ones let
        // c3 pick ticks and blank any fractional label.
        function countAxis(columns, stacked) {
            var max = 0;
            if (stacked) {
                var len = columns.reduce(function (n, c) { return Math.max(n, c.length - 1); }, 0);
                for (var i = 1; i <= len; i++) {
                    max = Math.max(max, columns.reduce(function (s, c) { return s + (Number(c[i]) || 0); }, 0));
                }
            } else {
                columns.forEach(function (c) {
                    c.slice(1).forEach(function (v) { max = Math.max(max, Number(v) || 0); });
                });
            }
            var tick = {
                format: function (d) { return Math.round(d) === d ? d : ''; }
            };
            if (max <= 10) {
                tick.values = [];
                for (var t = 0; t <= Math.max(max, 1); t++) tick.values.push(t);
            }
            return { label: 'Count', min: 0, padding: { bottom: 0 }, tick: tick };
        }

        // ---- Gauge formatter ----------------------------------------------
        // Picks a numerator from `aggregatedData` and renders a c3 gauge as
        // a percentage. Numerator selection (in priority order):
        //   1. exact match on config.gaugeNumeratorValue
        //   2. first row whose groupValue matches one of GAUGE_POSITIVE_HINTS
        //      ("met", "closed", "resolved", "ok", "passed", "compliant")
        //   3. fallback: first row
        // Empty data → 0% gauge with the placeholder label.
        function formatGauge(rows, config) {
            var GAUGE_POSITIVE_HINTS = [
                'met', 'closed', 'resolved', 'ok', 'passed', 'compliant', 'success',
            ];
            var total = (rows || []).reduce(function (s, r) { return s + (Number(r.count) || 0); }, 0);
            var numerator = 0;
            var numeratorLabel = '';

            if (rows && rows.length) {
                var match = null;
                if (config.gaugeNumeratorValue) {
                    match = rows.find(function (r) {
                        return r && r.groupValue === config.gaugeNumeratorValue;
                    });
                }
                if (!match) {
                    match = rows.find(function (r) {
                        var g = (r && r.groupValue ? String(r.groupValue) : '').toLowerCase();
                        return GAUGE_POSITIVE_HINTS.some(function (h) {
                            return g.indexOf(h) !== -1;
                        });
                    });
                }
                if (!match) match = rows[0];
                numerator = Number(match.count) || 0;
                numeratorLabel = match.groupValue == null ? '' : String(match.groupValue);
            }

            var pct = total > 0 ? Math.round((numerator / total) * 100) : 0;
            return {
                data: {
                    columns: [[numeratorLabel || (config.gaugeLabel || 'Value'), pct]],
                    type: 'gauge',
                },
                gauge: {
                    label: {
                        format: function (v) { return v + '%'; },
                    },
                    min: 0,
                    max: 100,
                    units: '%',
                },
                color: {
                    pattern: ['#FF0000', '#F97600', '#F6C600', '#60B044'],
                    threshold: { values: [25, 50, 75, 100] },
                },
                tooltip: {
                    format: {
                        title: function () { return numeratorLabel || 'Value'; },
                        value: function () { return numerator + ' / ' + total + ' (' + pct + '%)'; },
                    },
                },
            };
        }

        // ---- Two-groupby pivot for stacked charts -------------------------
        // Input rows shape: [{ count, groupValue (X-axis), seriesValue (stack) }]
        // Output:
        //   columns:    c3-style [[seriesName, v0, v1, ...], ...]
        //   seriesNames: array of series names (used for data.groups)
        //   xCategories: array of X-axis bucket names (used for axis.x.categories)
        function pivotForStacked(rows, config) {
            var xList = [];        // ordered X buckets
            var seriesList = [];   // ordered series names
            var grid = {};         // grid[series][xIndex] = count

            (rows || []).forEach(function (r) {
                var x = r.groupValue == null ? 'Unknown' : String(r.groupValue);
                var s = r.seriesValue == null ? 'Unknown' : String(r.seriesValue);
                if (xList.indexOf(x) === -1) xList.push(x);
                if (seriesList.indexOf(s) === -1) seriesList.push(s);
                if (!grid[s]) grid[s] = {};
                grid[s][x] = (grid[s][x] || 0) + (Number(r.count) || 0);
            });

            // Optional topN on the X axis. Sort buckets by total count desc,
            // keep the top N, and roll the remainder into "Other" so long-tail
            // X categories don't overwhelm the axis.
            var topN = Number(config.topN) || 0;
            if (topN > 0 && xList.length > topN) {
                var totals = {};
                xList.forEach(function (x) {
                    totals[x] = seriesList.reduce(function (sum, s) {
                        return sum + ((grid[s] && grid[s][x]) || 0);
                    }, 0);
                });
                xList.sort(function (a, b) { return totals[b] - totals[a]; });
                var keep = xList.slice(0, topN);
                var dropped = xList.slice(topN);
                if (dropped.length) {
                    keep.push('Other');
                    seriesList.forEach(function (s) {
                        var sum = dropped.reduce(function (acc, x) { return acc + ((grid[s] && grid[s][x]) || 0); }, 0);
                        if (!grid[s]) grid[s] = {};
                        grid[s].Other = sum;
                    });
                }
                xList = keep;
            }

            var columns = seriesList.map(function (s) {
                var col = [s];
                xList.forEach(function (x) { col.push((grid[s] && grid[s][x]) || 0); });
                return col;
            });

            return { columns: columns, seriesNames: seriesList, xCategories: xList };
        }

        /**
         * Get field metadata for a specific field in a module
         */
        function getFieldMetadata(moduleName, fieldName) {
            var defer = $q.defer();

            var entity = new Entity(moduleName);
            entity.loadFields().then(function() {
                var field = entity.fields[fieldName];
                if (field) {
                    defer.resolve(field);
                } else {
                    defer.reject('Field not found');
                }
            }).catch(function(error) {
                defer.reject(error);
            });

            return defer.promise;
        }

        /**
         * Helper function to determine if a field is a picklist
         */
        function isPicklistField(fieldName) {
            return window.c3chartsChartQuery.isPicklistField(fieldName);
        }
    }
})();