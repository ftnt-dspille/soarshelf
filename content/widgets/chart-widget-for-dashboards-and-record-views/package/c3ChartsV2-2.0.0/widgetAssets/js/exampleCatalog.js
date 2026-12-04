/* Copyright start
  MIT License
  Copyright (c) 2025 Fortinet Inc
  Copyright end */
/**
 * Curated catalog of example chart configurations the user can one-click
 * apply in the edit modal. Each entry's `config` is merged onto the
 * widget config via `applyExample()` in edit.controller, so the shape
 * here mirrors what `save()` would produce.
 *
 * `appliesTo` is a list of module types the example is relevant to --
 * the edit modal filters the visible catalog by the user's currently
 * selected module (or by the host module on a view panel).
 *
 * Field names below assume FortiSOAR's stock schema. Custom modules
 * can still use `applyExample` and edit afterwards; entries are a
 * starting point, not an immutable contract.
 */
'use strict';
(function (root) {
    var examples = [
        // ----- Alerts ----------------------------------------------------
        {
            id: 'alerts.bySeverity.donut',
            title: 'Alerts by severity',
            description: 'Donut chart of all alerts grouped by severity.',
            appliesTo: ['alerts'],
            config: {
                dataMode: 'aggregate',
                relatedModule: 'alerts',
                groupByField: 'severity',
                chartType: 'donut',
                allowTypeSwitch: true,
                allowedTypes: ['pie', 'donut', 'bar', 'horizontal-bar']
            }
        },
        {
            id: 'alerts.byStatus.pie',
            title: 'Alerts by status',
            description: 'Pie chart of alerts grouped by status (open vs closed et al).',
            appliesTo: ['alerts'],
            config: {
                dataMode: 'aggregate',
                relatedModule: 'alerts',
                groupByField: 'status',
                chartType: 'pie',
                allowTypeSwitch: true,
                allowedTypes: ['pie', 'donut', 'bar']
            }
        },
        {
            id: 'alerts.byType.bar',
            title: 'Alerts by type',
            description: 'Horizontal bar chart of alerts grouped by alert type -- long picklist labels stay legible.',
            appliesTo: ['alerts'],
            config: {
                dataMode: 'aggregate',
                relatedModule: 'alerts',
                groupByField: 'type',
                chartType: 'horizontal-bar'
            }
        },

        // ----- Incidents -------------------------------------------------
        {
            id: 'incidents.byStatus.donut',
            title: 'Incidents by status',
            description: 'Donut chart of incidents grouped by status.',
            appliesTo: ['incidents'],
            config: {
                dataMode: 'aggregate',
                relatedModule: 'incidents',
                groupByField: 'status',
                chartType: 'donut',
                allowTypeSwitch: true,
                allowedTypes: ['pie', 'donut', 'bar']
            }
        },
        {
            id: 'incidents.bySeverity.pie',
            title: 'Incidents by severity',
            description: 'Pie chart of incidents grouped by severity.',
            appliesTo: ['incidents'],
            config: {
                dataMode: 'aggregate',
                relatedModule: 'incidents',
                groupByField: 'severity',
                chartType: 'pie'
            }
        },

        // ----- Tasks -----------------------------------------------------
        {
            id: 'tasks.byStatus.bar',
            title: 'Tasks by status',
            description: 'Horizontal bar chart of tasks grouped by status.',
            appliesTo: ['tasks'],
            config: {
                dataMode: 'aggregate',
                relatedModule: 'tasks',
                groupByField: 'status',
                chartType: 'horizontal-bar'
            }
        },

        // ----- Indicators ------------------------------------------------
        {
            id: 'indicators.byType.donut',
            title: 'Indicators by type',
            description: 'Donut chart of indicators grouped by type (IP, URL, hash, …).',
            appliesTo: ['indicators'],
            config: {
                dataMode: 'aggregate',
                relatedModule: 'indicators',
                groupByField: 'typeofindicator',
                chartType: 'donut'
            }
        },
        {
            id: 'indicators.byReputation.pie',
            title: 'Indicators by reputation',
            description: 'Pie chart of indicators grouped by reputation.',
            appliesTo: ['indicators'],
            config: {
                dataMode: 'aggregate',
                relatedModule: 'indicators',
                groupByField: 'reputation',
                chartType: 'pie'
            }
        },

        // ----- Assets ----------------------------------------------------
        {
            id: 'assets.byType.bar',
            title: 'Assets by type',
            description: 'Bar chart of assets grouped by asset type.',
            appliesTo: ['assets'],
            config: {
                dataMode: 'aggregate',
                relatedModule: 'assets',
                groupByField: 'assetType',
                chartType: 'bar'
            }
        },

        // ----- Vulnerabilities ------------------------------------------
        {
            id: 'vulnerabilities.bySeverity.donut',
            title: 'Vulnerabilities by severity',
            description: 'Donut chart of vulnerabilities grouped by severity.',
            appliesTo: ['vulnerabilities'],
            config: {
                dataMode: 'aggregate',
                relatedModule: 'vulnerabilities',
                groupByField: 'severity',
                chartType: 'donut'
            }
        },

        // ----- Filtered examples ----------------------------------------
        // These show how to pre-fill `customFilters.filters`. Use the bare
        // attribute name (e.g. `status`, not `status.itemValue`) -- that's
        // what cs-conditional needs to render the picklist value picker.
        // chartService.buildAggregationQuery suffixes `.itemValue` on
        // picklist filter fields automatically at query time, the same way
        // it does for groupBy. `customFilters.logic` is required -- without
        // it SOAR silently drops the filter and returns the unfiltered
        // baseline.
        {
            id: 'alerts.openBySeverity.donut',
            title: 'Open alerts by severity',
            description: 'Alerts whose status is not Closed, grouped by severity. Demonstrates a `nin` picklist filter.',
            appliesTo: ['alerts'],
            config: {
                dataMode: 'aggregate',
                relatedModule: 'alerts',
                groupByField: 'severity',
                chartType: 'donut',
                customFilters: {
                    limit: 1000,
                    logic: 'AND',
                    filters: [
                        { field: 'status', operator: 'nin', value: ['Closed'] }
                    ]
                }
            }
        },
        {
            id: 'alerts.criticalByType.bar',
            title: 'Critical alerts by type',
            description: 'Only Critical-severity alerts, grouped by type. Demonstrates a single-value `in` picklist filter.',
            appliesTo: ['alerts'],
            config: {
                dataMode: 'aggregate',
                relatedModule: 'alerts',
                groupByField: 'type',
                chartType: 'horizontal-bar',
                customFilters: {
                    limit: 1000,
                    logic: 'AND',
                    filters: [
                        { field: 'severity', operator: 'in', value: ['Critical'] }
                    ]
                }
            }
        },
        {
            id: 'incidents.openByPhase.bar',
            title: 'Open incidents by phase',
            description: 'Incidents not yet Closed, grouped by phase. Combine multiple picklist filters with `logic: AND`.',
            appliesTo: ['incidents'],
            config: {
                dataMode: 'aggregate',
                relatedModule: 'incidents',
                groupByField: 'phase',
                chartType: 'bar',
                customFilters: {
                    limit: 1000,
                    logic: 'AND',
                    filters: [
                        { field: 'status', operator: 'nin', value: ['Closed'] },
                        { field: 'severity', operator: 'in', value: ['Medium', 'High', 'Critical'] }
                    ]
                }
            }
        },
        {
            id: 'tasks.openByPriority.bar',
            title: 'Open tasks by priority',
            description: 'Tasks not yet Completed, grouped by priority. Demonstrates a `nin` picklist filter combined with a picklist groupby.',
            appliesTo: ['tasks'],
            config: {
                dataMode: 'aggregate',
                relatedModule: 'tasks',
                groupByField: 'priority',
                chartType: 'horizontal-bar',
                customFilters: {
                    limit: 1000,
                    logic: 'AND',
                    filters: [
                        { field: 'status', operator: 'nin', value: ['Completed', 'Cancelled'] }
                    ]
                }
            }
        },
        {
            id: 'indicators.maliciousByType.donut',
            title: 'Malicious indicators by type',
            description: 'Indicators with a Malicious reputation, grouped by type. Single picklist filter + groupby.',
            appliesTo: ['indicators'],
            config: {
                dataMode: 'aggregate',
                relatedModule: 'indicators',
                groupByField: 'typeofindicator',
                chartType: 'donut',
                customFilters: {
                    limit: 1000,
                    logic: 'AND',
                    filters: [
                        { field: 'reputation', operator: 'in', value: ['Malicious'] }
                    ]
                }
            }
        },
        // ----- Gauge ----------------------------------------------------
        {
            id: 'alerts.ackSlaGauge',
            title: 'Alert Ack SLA -- % met',
            description: 'Gauge showing percent of alerts that met the acknowledgement SLA. Uses ackSlaStatus picklist with numerator = "Met".',
            appliesTo: ['alerts'],
            config: {
                dataMode: 'aggregate',
                relatedModule: 'alerts',
                groupByField: 'ackSlaStatus',
                gaugeNumeratorValue: 'Met',
                chartType: 'gauge',
            }
        },

        // ----- Stacked --------------------------------------------------
        {
            id: 'alerts.statusBySeverity.stackedBar',
            title: 'Alerts: status stacked by severity',
            description: 'Severity on the X-axis; each bar split by status (Open / In Progress / Closed). Demonstrates two-dimensional grouping.',
            appliesTo: ['alerts'],
            config: {
                dataMode: 'aggregate',
                relatedModule: 'alerts',
                groupByField: 'severity',
                secondaryGroupByField: 'status',
                chartType: 'stacked-bar',
            }
        },

        // ----- d3 flagship ----------------------------------------------
        {
            id: 'alerts.mitreHeatmap',
            title: 'Alerts × MITRE ATT&CK heatmap',
            description: 'Tactics in kill-chain order, techniques sized by alert count. Aggregates on the mitre_techniques module -- count(alerts) groupby technique + tactic. Falls back to demo data when no alerts are linked to techniques.',
            appliesTo: ['alerts'],
            config: {
                dataMode: 'aggregate',
                relatedModule: 'alerts',
                chartType: 'mitre-heatmap',
            }
        },
        {
            id: 'alerts.calendarHeatmap',
            title: 'Alert volume calendar (365 days)',
            description: 'GitHub-contribution-style 365-day grid of alert volume. Pulls raw createDate values for the last year and buckets to per-day counts client-side (SOAR has no server-side date bucketing).',
            appliesTo: ['alerts'],
            config: {
                dataMode: 'aggregate',
                relatedModule: 'alerts',
                dateField: 'createDate',
                chartType: 'calendar-heatmap',
            }
        },

        {
            id: 'vulnerabilities.impactingAssetsBySeverity.bar',
            title: 'Vulnerabilities impacting assets by severity',
            description: 'Vulnerabilities with at least one impacted asset, grouped by severity. Demonstrates a numeric `gte` filter on an integer field.',
            appliesTo: ['vulnerabilities'],
            config: {
                dataMode: 'aggregate',
                relatedModule: 'vulnerabilities',
                groupByField: 'severity',
                chartType: 'bar',
                customFilters: {
                    limit: 1000,
                    logic: 'AND',
                    filters: [
                        { field: 'impactedAssets', operator: 'gte', value: 1 }
                    ]
                }
            }
        }
    ];

    root.c3ChartsExamples = examples;
})(typeof window !== 'undefined' ? window : globalThis);
