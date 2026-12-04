/* Copyright start
  Copyright (C) 2008 - 2026 Fortinet Inc.
  All rights reserved.
  FORTINET CONFIDENTIAL & FORTINET PROPRIETARY SOURCE CODE
  Copyright end */
'use strict';
(function () {
    angular
        .module('cybersponse')
        .controller('editFortiGuardThreatMapDemoEnhanced201Ctrl', editFortiGuardThreatMapDemoEnhanced201Ctrl);

    editFortiGuardThreatMapDemoEnhanced201Ctrl.$inject = ['$scope', '$uibModalInstance', 'config', '$http'];

    function editFortiGuardThreatMapDemoEnhanced201Ctrl($scope, $uibModalInstance, config, $http) {
        // Strings: this widget's own en.json, bound as plain values (a one-time translate binding keeps raw keys).
        $scope.i18n = {};
        $http.get('/widgets/installed/fortiGuardThreatMapDemoEnhanced-2.0.1/widgetAssets/locales/en.json').then(
            function (r) { $scope.i18n = ((r.data || {}).threatMap) || {}; },
            function () { $scope.i18n = {}; });
        $scope.cancel = cancel;
        $scope.save = save;
        $scope.config = config;
        // The edit dialog gates its form on this flag (the platform does not
        // set it); without it the dialog shows the not-configurable message.
        $scope.isConfigurable = true;

        function init() {
        }

        init();

        function cancel() {
            $uibModalInstance.dismiss('cancel');
        }

        function save() {
            $uibModalInstance.close($scope.config);
        }

    }
})();
