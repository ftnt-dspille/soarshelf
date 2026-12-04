/* Copyright start
   MIT License
   Copyright (c) 2026 Your Team
   Copyright end */
"use strict";
// EDIT controller (thin): the config editor, opened by the SOAR shell as a
// $uibModal. `config` and `$uibModalInstance` are modal LOCALS, so they are in
// $inject (never $injector.get). Each module gets the platform's own filter
// builder (cs-conditional), fed that module's fields through Entity, so any field,
// operator and nested group the platform offers can be used. Rules and shaping
// live in widgetAssets/js/multiModuleCount.js.
(function () {
  angular
    .module("cybersponse")
    .controller("editMultiModuleCount102Ctrl", editMultiModuleCount102Ctrl);

  editMultiModuleCount102Ctrl.$inject = ["$scope", "$state", "$timeout", "$uibModalInstance", "$window", "appModulesService", "Entity", "config"];

  function editMultiModuleCount102Ctrl($scope, $state, $timeout, $uibModalInstance, $window, appModulesService, Entity, config) {
    var logic = $window.MultiModuleCountLogic;
    var norm = logic.normalizeConfig(config);
    // The platform opens this modal with a copy of the widget's config and REPLACES the
    // saved config with what we close with. That copy holds the platform's own keys
    // (wid ties the save to this widget on the dashboard, visibility, ...), so the
    // result starts from it: closing with only our fields saves to nothing.
    var platformConfig = angular.copy(config) || {};

    $scope.page = $state && $state.params ? $state.params.page : undefined;
    $scope.config = { title: norm.title, modules: norm.modules };
    $scope.moduleOptions = [];
    $scope.modulesLoading = true;
    $scope.modulesError = "";
    $scope.problems = [];
    $scope.moduleFields = {}; // module -> { fieldName: field } for the filter builder
    $scope.moduleFieldsArrays = {};
    $scope.fieldsState = {}; // module -> { loading, error }

    $scope.addModule = function () {
      $scope.config.modules.push({ module: null, label: "", query: logic.normalizeQuery(null) });
    };
    $scope.removeModule = function (index) { $scope.config.modules.splice(index, 1); };
    $scope.onModuleChange = function (entry) {
      var opt = $scope.moduleOptions.filter(function (o) { return o.module === entry.module; })[0];
      entry.label = opt ? opt.label : logic.titleCase(entry.module);
      entry.query = logic.normalizeQuery(null); // filters belong to the module they were built for
      loadFields(entry.module);
    };
    $scope.moduleTaken = function (option, entry) {
      return $scope.config.modules.some(function (e) { return e !== entry && e.module === option.module; });
    };

    function loadFields(module) {
      if (!module) return;
      var state = ($scope.fieldsState[module] = { loading: true, error: "" });
      var entity = new Entity(module);
      // Always end the chain: an unhandled rejection from a failed module request
      // would be reported as a console error.
      return entity.loadFields().then(
        function () {
          $scope.moduleFields[module] = logic.prepareFilterFields(entity.fields);
          $scope.moduleFieldsArrays[module] = entity.getFormFieldsArray();
          state.loading = false;
          // The builder fills its field list only on this event (or a reset-field
          // change, which fires before the async load finishes).
          $timeout(function () { $scope.$broadcast("conditional:fieldListChanged"); }, 0);
        },
        function () {
          $scope.moduleFields[module] = {};
          $scope.moduleFieldsArrays[module] = [];
          state.loading = false;
          state.error = "The fields of this module could not be loaded.";
        }
      );
    }

    // The harness toolbar honours canSave() before it persists; the platform
    // modal goes through the form submit, which calls save().
    $scope.canSave = function () { return logic.validateConfig($scope.config).length === 0; };
    $scope.save = function () {
      $scope.problems = logic.validateConfig($scope.config);
      if ($scope.problems.length) return;
      $uibModalInstance.close(angular.extend(platformConfig, logic.normalizeConfig($scope.config)));
    };
    $scope.cancel = function () { $uibModalInstance.dismiss("cancel"); };

    appModulesService.load(true).then(
      function (mods) {
        $scope.moduleOptions = logic.moduleOptions(mods);
        $scope.modulesLoading = false;
        $scope.config.modules.forEach(function (e) { loadFields(e.module); });
      },
      function () {
        $scope.modulesLoading = false;
        $scope.modulesError = "The list of modules could not be loaded.";
      }
    );
  }
})();
