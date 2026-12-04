/* Copyright start
   MIT License
   Copyright (c) 2026 Your Team
   Copyright end */
"use strict";
// VIEW controller (thin): one count request per configured module, rendered by
// the pure logic in widgetAssets/js/multiModuleCount.js. The controller name
// resolves to `<name><numericVersion>DevCtrl`; `widget bump` rewrites the digits.
(function () {
  angular
    .module("cybersponse")
    .controller("multiModuleCount102Ctrl", multiModuleCount102Ctrl);

  multiModuleCount102Ctrl.$inject = ["$scope", "$q", "$http", "$window", "API", "config"];

  function multiModuleCount102Ctrl($scope, $q, $http, $window, API, config) {
    // widgetAssets JS loads in arrival order on a real box, so look the logic up
    // when it is needed, never while this file is being defined.
    var logic = $window.MultiModuleCountLogic;
    var cfg = logic ? logic.normalizeConfig(config) : { title: "", modules: [] };
    var pass = 0; // newest refresh wins; an older answer landing late is dropped

    $scope.title = cfg.title;
    $scope.loading = false;
    $scope.result = null; // { total, partial, allFailed, rows, note }
    $scope.needsConfig = !logic || logic.validateConfig(config).length > 0;
    $scope.refresh = refresh;

    function countOne(entry) {
      return $http
        .post(API.QUERY + entry.module, logic.buildCountQuery(entry))
        .then(
          function (resp) { return logic.toRow(entry, { response: resp }); },
          function (err) { return logic.toRow(entry, { error: err || {} }); }
        );
    }

    function refresh() {
      if ($scope.needsConfig) return $q.resolve();
      var mine = ++pass;
      $scope.loading = true;
      return $q.all(cfg.modules.map(countOne)).then(function (rows) {
        if (mine !== pass) return;
        $scope.result = logic.combine(rows);
        $scope.loading = false;
      });
    }

    refresh();
  }
})();
