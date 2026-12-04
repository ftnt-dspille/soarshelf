/* Copyright start
  MIT License
  Copyright (c) 2025 Fortinet Inc
  Copyright end */
'use strict';
(function () {
    angular
        .module('cybersponse')
        .controller('editC3ChartsV2200Ctrl', editC3ChartsV2200Ctrl);

    editC3ChartsV2200Ctrl.$inject = ['$scope', '$state', '$uibModalInstance', 'config', 'appModulesService', 'modelMetadatasService', 'Entity', 'SORT_ORDER', 'CommonUtils', '$timeout', '$q', 'picklistsService'];

    function editC3ChartsV2200Ctrl($scope, $state, $uibModalInstance, config, appModulesService, modelMetadatasService, Entity, SORT_ORDER, CommonUtils, $timeout, $q, picklistsService) {
        // Edit-side equivalents of the chartService helpers. Inlined so the
        // edit modal has no runtime dependency on widgetAssets/js/chartService.js
        // -- that file isn't script-tagged and would otherwise fail injection.
        var CHART_TYPE_CLASSES = {
            categorical: ['pie', 'donut', 'bar', 'horizontal-bar'],
            timeseries:  ['line', 'area', 'spline'],
            stacked:     ['stacked-bar', 'stacked-area']
        };
        function compatibleChartTypes(type) {
            for (var k in CHART_TYPE_CLASSES) {
                if (CHART_TYPE_CLASSES[k].indexOf(type) !== -1) return CHART_TYPE_CLASSES[k].slice();
            }
            return [type];
        }
        function attrTargetModule(attr) {
            if (!attr) return null;
            return (attr.dataSource && attr.dataSource.model) || attr.type || null;
        }
        function getRelatedModules(currentModule) {
            return appModulesService.load().then(function(modules) {
                var byType = {};
                modules.forEach(function(m) { byType[m.type] = m; });
                var currentMeta = modelMetadatasService.getMetadataByModuleType(currentModule);
                if (!currentMeta) return [];
                var related = {};
                (currentMeta.attributes || []).forEach(function(a) {
                    var t = attrTargetModule(a);
                    if (t && t !== currentModule && byType[t]) related[t] = true;
                });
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

        $scope.config = config;
        $scope.config.customFilters = $scope.config.customFilters || {'limit': 1000, 'sort': ['ASC']};
        // A saved config can carry a customFilters object that's missing keys
        // (e.g. only {limit, filters} from a session that never set a sort).
        // Backfill defensively so the sort.length check below -- and the cs-
        // conditional bindings later -- don't crash on undefined.
        if (!Array.isArray($scope.config.customFilters.sort)) $scope.config.customFilters.sort = ['ASC'];
        if (!Array.isArray($scope.config.customFilters.filters)) $scope.config.customFilters.filters = [];

        // A previously-saved richtext/html filter row can have `value` as a plain
        // object (the cs-conditional binding for those types stored the model
        // object before we coerced them to text). Reset to '' so cs-conditional
        // doesn't render "[object Object]" in the value input.
        $scope.config.customFilters.filters.forEach(function (row) {
            if (!row || row.value == null) return;
            var v = row.value;
            if (typeof v === 'object' && !Array.isArray(v) && !(v instanceof Date)) {
                row.value = '';
            }
        });

        // ---- Migrate legacy schema -----------------------------------------
        // v1: config.useRelatedData (bool). v2: config.dataMode ('json'|'aggregate')
        // + config.scopeToCurrentRecord (bool, only meaningful on view panel).
        if ($scope.config.useRelatedData === true) {
            $scope.config.dataMode = 'aggregate';
            if ($scope.config.scopeToCurrentRecord === undefined) {
                $scope.config.scopeToCurrentRecord = true;
            }
        }
        $scope.config.dataMode = $scope.config.dataMode || 'json';
        $scope.config.relatedModule = $scope.config.relatedModule || '';
        $scope.config.chartType = $scope.config.chartType || 'pie';
        $scope.config.groupByField = $scope.config.groupByField || '';
        $scope.config.countField = $scope.config.countField || '*';
        if ($scope.config.scopeToCurrentRecord === undefined) {
            $scope.config.scopeToCurrentRecord = false;
        }
        if ($scope.config.hideChartInfo === undefined) {
            $scope.config.hideChartInfo = false;
        }
        ['hideModuleLabel', 'hideLegend', 'hideAxisLabel'].forEach(function (k) {
            if ($scope.config[k] === undefined) $scope.config[k] = false;
        });
        if ($scope.config.hideIfEmpty === undefined) {
            $scope.config.hideIfEmpty = false;
        }
        $scope.config.viewOption = $scope.config.viewOption || 'chart';
        $scope.config.allowTypeSwitch = !!$scope.config.allowTypeSwitch;

        if ($scope.config.customFilters.sort.length > 0 && CommonUtils.isUndefined($scope.config.sortField)) {
            $scope.config.sortField = $scope.config.customFilters.sort[0].field;
            $scope.config.sortDirection = $scope.config.customFilters.sort[0].direction || $scope.config.customFilters.sort[0];
        }

        var stateName = ($state.current && typeof $state.current.name === 'string') ? $state.current.name : '';
        $scope.isViewPanelPage = stateName.indexOf('viewPanel') !== -1;
        $scope.isListViewPage = stateName.indexOf('modules.list') !== -1;
        $scope.currentModule = $state.params && $state.params.module;
        $scope.currentRecordId = $state.params && $state.params.id;

        // Default the related-record scope on for view-panel users -- that's
        // the original behavior most existing dashboards rely on.
        if ($scope.isViewPanelPage && $scope.config.dataMode === 'aggregate' &&
            $scope.config.scopeToCurrentRecord === false &&
            !$scope.config.relatedModule /* fresh widget */) {
            $scope.config.scopeToCurrentRecord = true;
        }

        // On list views there's no current record, but there IS a current
        // module -- defaulting both relatedModule and customResource to it
        // saves the user a click in the common case (charting the same
        // module that's being listed). Only applies to fresh widgets.
        if ($scope.isListViewPage && $scope.currentModule) {
            if ($scope.config.dataMode === 'aggregate' && !$scope.config.relatedModule) {
                $scope.config.relatedModule = $scope.currentModule;
            }
            if ($scope.config.dataMode === 'json' && !$scope.config.customResource) {
                $scope.config.customResource = $scope.currentModule;
            }
        }

        // Pull the chart-type list from the connector registry so adding
        // a new connector auto-extends the dropdown. Falls back to the
        // legacy hard-coded list if the registry script hasn't loaded
        // yet (e.g. older saved configs being repaired).
        if (window.c3chartsConnectors) {
            $scope.chartTypes = window.c3chartsConnectors.list().map(function (c) {
                return { value: c.id, label: c.name + (c.engine === 'd3' ? ' ✨' : '') };
            });
        } else {
            $scope.chartTypes = [
                { value: 'pie',            label: 'Pie Chart' },
                { value: 'donut',          label: 'Donut Chart' },
                { value: 'bar',            label: 'Bar Chart' },
                { value: 'horizontal-bar', label: 'Horizontal Bar Chart' },
                { value: 'line',           label: 'Line Chart' }
            ];
        }

        // Watch the chart-type picker -- when it changes, apply the new
        // connector's default config (e.g. gauge defaults groupByField to
        // ackSlaStatus). User-set fields take precedence; defaults only
        // fill blanks.
        $scope.$watch('config.chartType', function (newType, oldType) {
            if (!newType || !window.c3chartsConnectors) return;
            var conn = window.c3chartsConnectors.get(newType);
            if (!conn || !conn.defaults) return;
            Object.keys(conn.defaults).forEach(function (k) {
                if ($scope.config[k] == null || $scope.config[k] === '') {
                    $scope.config[k] = conn.defaults[k];
                }
            });
            // d3 connectors without a live loader fall back to demo mode
            // automatically (handled in view.controller). For d3 connectors
            // *with* a loader, leave demoMode as the user's choice -- default
            // false so they see real data when they pick the chart type.
        });

        // Helpers for the edit template -- show/hide form sections based on
        // what the active connector says it needs. Fall back to "show
        // everything" for unregistered chart types.
        $scope.connectorNeeds = function (field) {
            if (!window.c3chartsConnectors) return true;
            var conn = window.c3chartsConnectors.get($scope.config.chartType);
            if (!conn || !Array.isArray(conn.needs)) return true;
            return conn.needs.indexOf(field) !== -1;
        };
        var updateDemoAvailable = function() {
            if (!window.c3chartsConnectors) { $scope.activeConnectorHasDemo = false; return; }
            var c = window.c3chartsConnectors.get($scope.config.chartType);
            $scope.activeConnectorHasDemo = !!(c && typeof c.demoFixture === 'function');
        };
        updateDemoAvailable();
        $scope.$watch('config.chartType', updateDemoAvailable);
        // If connector scripts load after the modal initializes, ensure we
        // re-evaluate demo availability. We delay slightly to let the scripts
        // finish evaluating before the first check.
        if (!window.c3chartsConnectors) {
            $timeout(function() {
                if (window.c3chartsConnectors && !$scope.activeConnectorHasDemo) {
                    updateDemoAvailable();
                }
            }, 100);
        }

        // ---- Tabs ----------------------------------------------------------
        $scope.activeTab = 'configure';
        $scope.setTab = function(t) { $scope.activeTab = t; };

        // ---- Examples ------------------------------------------------------
        // Catalog is shipped as a global (window.c3ChartsExamples) by
        // widgetAssets/js/exampleCatalog.js so we don't need a module loader
        // dance inside cybersponse.
        $scope.allExamples = (window && window.c3ChartsExamples) || [];
        $scope.filteredExamples = [];
        $scope.refreshFilteredExamples = function() {
            // The "module the chart is about":
            //   - aggregate mode: config.relatedModule once picked
            //   - json mode:      config.customResource once picked
            //   - else (nothing picked yet): host module on view-panel, or null on dashboards
            var m = ($scope.config.dataMode === 'aggregate' ? $scope.config.relatedModule : $scope.config.customResource)
                || ($scope.isViewPanelPage ? $scope.currentModule : null);
            $scope.filteredExamples = $scope.allExamples.filter(function(ex) {
                if (!m) return true; // dashboard, nothing picked yet → show all
                return !ex.appliesTo || ex.appliesTo.indexOf(m) !== -1;
            });
        };
        $scope.applyExample = function(ex) {
            // Copy the example's saved-config shape onto config, then return
            // to the Configure tab so the user sees what got filled.
            angular.extend($scope.config, angular.copy(ex.config));
            // Adopt the example's display title as the widget title.
            if (ex.title) $scope.config.title = ex.title;
            // If the example is in aggregate mode and we're on a view panel,
            // keep the current scope preference; otherwise force off.
            var fieldsReady = $q.when();
            if ($scope.config.dataMode === 'aggregate') {
                if (!$scope.isViewPanelPage) $scope.config.scopeToCurrentRecord = false;
                if ($scope.config.relatedModule) {
                    fieldsReady = $scope.moduleFields[$scope.config.relatedModule]
                        ? $q.when()
                        : populateFieldLists($scope.config.relatedModule);
                    fieldsReady = fieldsReady.then(function() {
                        return resolvePicklistFilterValues($scope.config.relatedModule);
                    }).catch(function() {
                        // Picklist resolution may fail (e.g. picklist not found);
                        // swallow the error so we don't surface an unhandled rejection.
                    });
                }
            } else if ($scope.config.dataMode === 'json' && $scope.config.customResource &&
                       !$scope.moduleFields[$scope.config.customResource]) {
                fieldsReady = populateFieldLists($scope.config.customResource);
            }
            // Default allowedTypes from the chosen chartType's compat class
            // so the switcher feature picks up sensible defaults.
            if ($scope.config.allowTypeSwitch && !$scope.config.allowedTypes) {
                $scope.config.allowedTypes = compatibleChartTypes($scope.config.chartType);
            }
            $scope.activeTab = 'configure';
            $scope.refreshFilteredExamples();
            fieldsReady.finally(function() {
                // Re-broadcast after picklist resolution so cs-conditional
                // re-renders the value column with the resolved items.
                $timeout(function() {
                    $scope.$broadcast('conditional:fieldListChanged');
                }, 0);
            });
        };

        // Resolve picklist label-strings in customFilters.filters into the
        // full picklist item objects that cs-conditional's multiselectpicklist
        // template needs to render. Called after applyExample so examples with
        // values like `['Closed']` show selected pills instead of an empty
        // value picker. No-op for non-picklist fields and for filters whose
        // values are already objects (e.g. saved configs).
        function resolvePicklistFilterValues(moduleType) {
            var fields = $scope.moduleFields[moduleType];
            var filters = $scope.config.customFilters && $scope.config.customFilters.filters;
            if (!fields || !Array.isArray(filters) || !filters.length) return $q.when();
            var jobs = [];
            filters.forEach(function(f) {
                if (!f || !f.field || !Array.isArray(f.value)) return;
                var fieldMeta = fields[f.field];
                if (!fieldMeta || fieldMeta.type !== 'picklist') return;
                // Skip if values are already picklist-item objects.
                if (f.value.every(function(v) { return v && typeof v === 'object'; })) return;
                // Field instances expose the picklist source at
                // `field.query.filters[0].value` -- Field ctor lifts
                // `dataSource.query` onto a Query instance. Fall back to the
                // raw dataSource shape just in case.
                var q = fieldMeta.query
                    || (fieldMeta.dataSource && fieldMeta.dataSource.query);
                var picklistName = q && Array.isArray(q.filters)
                    && q.filters[0] && q.filters[0].value;
                if (!picklistName) return;
                jobs.push(picklistsService.loadPicklistsByParams(picklistName, 'name').then(function(items) {
                    var byLabel = {};
                    (items || []).forEach(function(it) { byLabel[it.itemValue] = it; });
                    f.value = f.value.map(function(v) {
                        if (v && typeof v === 'object') return v;
                        return byLabel[v] || v;
                    });
                }, function() { /* leave value as-is on lookup failure */ }));
            });
            return $q.all(jobs);
        }

        // ---- Modules + fields ---------------------------------------------
        appModulesService.load().then(function(modules) {
            $scope.modules = modules;
            $scope.moduleFields = {};
            $scope.moduleFieldsArrays = {};

            // For the new "any module" flow on dashboards, the picker uses
            // $scope.modules. relatedModules is still useful on view panels:
            // when scopeToCurrentRecord is on, only modules linked to the
            // current record can produce non-empty results, so we surface
            // them as a hint (not a hard filter).
            if ($scope.isViewPanelPage && $scope.currentModule) {
                getRelatedModules($scope.currentModule).then(function(rm) {
                    $scope.relatedModules = rm;
                }).catch(function(err) {
                    console.error('Error loading related modules:', err);
                    $scope.relatedModules = [];
                });
            } else {
                $scope.relatedModules = [];
            }

            if ($scope.config.customResource && !$scope.moduleFields[$scope.config.customResource]) {
                populateFieldLists($scope.config.customResource).catch(function() {});
            }
            if ($scope.config.relatedModule && !$scope.moduleFields[$scope.config.relatedModule]) {
                populateFieldLists($scope.config.relatedModule).catch(function() {});
            }
            $scope.refreshFilteredExamples();
        }, function(_err) {
            // appModulesService.load() rejected -- terminate the chain so it
            // doesn't surface as AngularJS "Possibly unhandled rejection".
            $scope.modules = [];
            $scope.moduleFields = {};
            $scope.moduleFieldsArrays = {};
            $scope.relatedModules = [];
        });

        // ---- Computed views ------------------------------------------------
        // The "module to chart" picker -- show all modules on dashboards;
        // on view panels, prefer the related-module list when scoping is on
        // (so the user picks something the cross-module filter can resolve).
        $scope.aggregateModuleOptions = function() {
            if ($scope.isViewPanelPage && $scope.config.scopeToCurrentRecord) {
                return $scope.relatedModules || [];
            }
            return $scope.modules || [];
        };

        $scope.cancel = cancel;
        $scope.save = save;
        $scope.customResourceReset = customResourceReset;
        $scope.onDataModeChange = onDataModeChange;
        $scope.onRelatedModuleChange = onRelatedModuleChange;
        $scope.onScopeToggle = onScopeToggle;
        $scope.onChartTypeChange = onChartTypeChange;
        $scope.onAllowTypeSwitchChange = onAllowTypeSwitchChange;
        $scope.SORT_ORDER = SORT_ORDER;

        function onDataModeChange() {
            // Reset transient cross-mode state so saving doesn't carry over
            // half-set fields from the other mode.
            if ($scope.config.dataMode === 'json') {
                $scope.config.relatedModule = '';
                $scope.config.groupByField = '';
                $scope.config.scopeToCurrentRecord = false;
                if ($scope.isListViewPage && $scope.currentModule) {
                    $scope.config.customResource = $scope.currentModule;
                }
            } else if ($scope.config.dataMode === 'aggregate') {
                $scope.config.customResource = '';
                $scope.config.customDataField = '';
                if ($scope.isListViewPage && $scope.currentModule) {
                    $scope.config.relatedModule = $scope.currentModule;
                    populateFieldLists($scope.config.relatedModule).catch(function() {});
                }
            }
            $scope.config.customFilters = {'limit': 1000, 'sort': ['ASC']};
            $scope.refreshFilteredExamples();
        }

        function onRelatedModuleChange() {
            if ($scope.config.relatedModule) {
                populateFieldLists($scope.config.relatedModule).catch(function() {});
                $scope.config.groupByField = '';
                $scope.config.customFilters = {'limit': 1000, 'sort': ['ASC']};
                // If the active connector ships per-module overrides
                // (e.g. gauge: alerts→ackSlaStatus/Met, incidents→state/Open),
                // re-seed the dependent fields so the new module gets a
                // sensible default instead of inheriting the prior pick.
                if (window.c3chartsConnectors) {
                    var conn = window.c3chartsConnectors.get($scope.config.chartType);
                    var perMod = conn && typeof conn.defaultsForModule === 'function'
                        ? conn.defaultsForModule($scope.config.relatedModule)
                        : null;
                    if (perMod) {
                        Object.keys(perMod).forEach(function (k) {
                            $scope.config[k] = perMod[k];
                        });
                    }
                }
            }
            $scope.refreshFilteredExamples();
        }

        function onScopeToggle() {
            // If they turned scope off, picker should widen to all modules.
            // If they turned scope on and the current pick isn't related,
            // clear it so the dropdown re-prompts.
            if ($scope.config.scopeToCurrentRecord && $scope.config.relatedModule) {
                var rm = ($scope.relatedModules || []).map(function(m) { return m.type; });
                if (rm.indexOf($scope.config.relatedModule) === -1) {
                    $scope.config.relatedModule = '';
                    $scope.config.groupByField = '';
                }
            }
        }

        function onChartTypeChange() {
            // Reset allowedTypes when chart type changes so it stays in the
            // current type's compat class. Keeps the multi-select honest.
            if ($scope.config.allowTypeSwitch) {
                $scope.config.allowedTypes = compatibleChartTypes($scope.config.chartType);
            }
        }

        function onAllowTypeSwitchChange() {
            if ($scope.config.allowTypeSwitch && (!$scope.config.allowedTypes || !$scope.config.allowedTypes.length)) {
                $scope.config.allowedTypes = compatibleChartTypes($scope.config.chartType);
            }
        }

        $scope.toggleAllowedType = function(t) {
            $scope.config.allowedTypes = $scope.config.allowedTypes || [];
            var i = $scope.config.allowedTypes.indexOf(t);
            if (i === -1) $scope.config.allowedTypes.push(t);
            else $scope.config.allowedTypes.splice(i, 1);
        };
        $scope.isAllowedType = function(t) {
            return ($scope.config.allowedTypes || []).indexOf(t) !== -1;
        };
        $scope.compatibleTypes = function() {
            return compatibleChartTypes($scope.config.chartType);
        };

        function customResourceReset() {
            let newResource = $scope.config.customResource;
            if (!$scope.moduleFields[newResource]) {
                populateFieldLists(newResource).catch(function() {});
            }
            $scope.customSort = {};
            $scope.refreshFilteredExamples();
        }

        function populateFieldLists(resource) {
            let crEntity = new Entity(resource);
            // Always terminate the promise chain here. Callers don't .catch,
            // so an Entity.loadFields() rejection (often `undefined` from a
            // failed module XHR) surfaces as AngularJS "Possibly unhandled
            // rejection" noise that fails the e2e console-error gate.
            return crEntity.loadFields().then(function() {
                for (var key in crEntity.fields) {
                    var f = crEntity.fields[key];
                    // SOAR's attribute metadata has type:"string" + formType:"richtext"
                    // for description-style fields. The Field constructor's
                    // copy of these into the harness's fields map varies, so
                    // check both -- and rewrite both -- to the plain text shape
                    // before cs-conditional sees them.
                    var isRich = f.type === 'richtext' || f.type === 'html'
                        || f.formType === 'richtext' || f.formType === 'html';
                    if (f.type === 'datetime' || f.formType === 'datetime') {
                        f.type = 'datetime.quick';
                    } else if (isRich) {
                        // Filter-row value cells shouldn't mount the heavy
                        // toastui markdown / tinymce editors for these field
                        // types -- SOAR itself renders a plain text input in
                        // that context. Coerce here so cs-conditional picks
                        // the input.html template.
                        f.type = 'text';
                        f.formType = 'text';
                    }
                }
                $scope.moduleFields[resource] = crEntity.fields;
                $scope.moduleFieldsArrays[resource] = crEntity.getFormFieldsArray();

                $scope.groupableFields = $scope.moduleFieldsArrays[resource].filter(function(field) {
                    return ['picklist', 'lookup', 'text', 'boolean'].includes(field.type);
                });

                // cs-conditional only re-buckets its dropdown on this event
                // or a `resetField` change. The resetField watch fires before
                // loadFields() resolves, so without this broadcast the
                // dropdown stays empty until the user picks the module twice.
                $timeout(function() {
                    $scope.$broadcast('conditional:fieldListChanged');
                }, 0);
            }, function(err) {
                $scope.moduleFields[resource] = {};
                $scope.moduleFieldsArrays[resource] = [];
                $scope.groupableFields = [];
            });
        }

        function cancel() {
            $uibModalInstance.dismiss('cancel');
        }

        function save() {
            if ($scope.editWidgetForm.$invalid) {
                $scope.editWidgetForm.$setTouched();
                $scope.editWidgetForm.$focusOnFirstError();
                return;
            }
            $scope.processing = true;

            if (!$scope.config.correlationValue) {
                $scope.config.correlationValue = CommonUtils.generateUUID();
            }

            // Strip half-formed rows that cs-conditional may have left in
            // customFilters (e.g. {field:"null.uuid", value:[null]} from a
            // prior session). These get echoed straight into the SOAR /api/query
            // body and cause the chart to come back empty.
            if ($scope.config.customFilters && Array.isArray($scope.config.customFilters.filters)) {
                $scope.config.customFilters.filters = $scope.config.customFilters.filters.filter(function (f) {
                    if (!f || typeof f.field !== 'string' || !f.field) return false;
                    if (f.field.indexOf('null.') === 0 || f.field === 'null') return false;
                    if (f.value === null || f.value === undefined) return false;
                    if (Array.isArray(f.value)) {
                        var clean = f.value.filter(function (v) { return v !== null && v !== undefined && v !== ''; });
                        if (clean.length === 0) return false;
                        f.value = clean;
                    }
                    return true;
                });
            }

            // Sort handling for json mode
            if ($scope.config.dataMode === 'json' && $scope.config.sortField) {
                let sortFilter = {
                    direction: $scope.config.sortDirection,
                    field: $scope.config.sortField
                };
                let field = $scope.moduleFields[$scope.config.customResource][$scope.config.sortField];
                if (field && (field.type === 'lookup' || field.type === 'picklist')) {
                    sortFilter.field = $scope.config.sortField + '.uuid';
                }
                $scope.config.customFilters.sort = [sortFilter];
            }

            // Aggregate-mode validation
            if ($scope.config.dataMode === 'aggregate') {
                if (!$scope.config.relatedModule || !$scope.config.groupByField) {
                    $scope.processing = false;
                    return;
                }
            }

            // Backwards-compat: keep useRelatedData written so older
            // installed view.controller.js (if any) keeps working until the
            // bundled artifact is replaced.
            $scope.config.useRelatedData = ($scope.config.dataMode === 'aggregate');

            $uibModalInstance.close($scope.config);
        }
    }
})();
