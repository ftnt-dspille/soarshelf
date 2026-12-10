/* Copyright start
   MIT License
   Copyright (c) 2026 Your Team
   Copyright end */
"use strict";
// EDIT controller -- the config editor. It loads only when the host opens
// "Edit Config". The SOAR shell opens it as a $uibModal, so wire the modal
// close/dismiss contract: save() must close with the config; cancel() dismisses.
(function () {
  angular
    .module("cybersponse")
    .controller("editZtpTemplateMap1011Ctrl", editZtpTemplateMap1011Ctrl);

  editZtpTemplateMap1011Ctrl.$inject = ["$scope", "$uibModalInstance", "config"];

  function editZtpTemplateMap1011Ctrl($scope, $uibModalInstance, config) {
    // `$scope.config` is bound to the widget config the view will receive.
    $scope.config = angular.extend({}, { title: "ZTPF Template Map", openInNewTab: true, showVersion: true }, config || {});

    // Modal contract -- without these, Save/Cancel won't close the SOAR modal.
    $scope.save = function () {
      if ($uibModalInstance) $uibModalInstance.close($scope.config);
    };
    $scope.cancel = function () {
      if ($uibModalInstance) $uibModalInstance.dismiss("cancel");
    };
  }
})();
