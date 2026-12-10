/* Copyright start
   MIT License
   Copyright (c) 2026 Dylan Spille
   Copyright end */
"use strict";
// VIEW controller. The harness/SOAR resolves the name as `<name><numericVersion>DevCtrl`
// -- ztpTemplateMap1011Ctrl for v1.0.10. `widget bump` rewrites the suffix; never hand-edit it.
//
// All the rules (nodes, edges, usage, focus, what a drop means) live in the pure
// module widgetAssets/js/tplMap.js (window.tplMap). This controller loads the
// records, holds the view state and performs the two drop actions:
//   action  -> profile          : run "Add Step from Action to Device or Automation Profile"
//   source  -> template/action  : PUT the relation on the target
(function () {
  angular
    .module("cybersponse")
    .controller("ztpTemplateMap1011Ctrl", ztpTemplateMap1011Ctrl)
    // One directive carries the drag and drop plumbing for a box, because
    // AngularJS has no ng-dragstart/ng-drop. It only forwards to the controller.
    .directive("ztpTmDnd", function () {
      return {
        restrict: "A",
        link: function (scope, el, attrs) {
          var node = el[0];
          var id = function () { return scope.$eval(attrs.ztpTmDnd); };
          var over = null;
          node.addEventListener("dragstart", function (e) {
            if (e.dataTransfer) { e.dataTransfer.setData("text/plain", id()); e.dataTransfer.effectAllowed = "copyMove"; }
            scope.$apply(function () { scope.$eval(attrs.ztpTmOnDrag, { $id: id() }); });
          });
          node.addEventListener("dragend", function () {
            scope.$apply(function () { scope.$eval(attrs.ztpTmOnDragEnd); });
          });
          node.addEventListener("dragover", function (e) {
            if (scope.$eval(attrs.ztpTmCanDrop, { $id: id() })) { e.preventDefault(); }
            // Tell the controller which box the pointer is over, once per change
            // (dragover fires every few ms; entering a child box fires dragleave on this one).
            if (over !== id()) {
              over = id();
              scope.$apply(function () { scope.$eval(attrs.ztpTmOnOver, { $id: over }); });
            }
          });
          node.addEventListener("dragleave", function (e) {
            if (e.relatedTarget && node.contains(e.relatedTarget)) return;
            over = null;
            scope.$apply(function () { scope.$eval(attrs.ztpTmOnLeave, { $id: id() }); });
          });
          node.addEventListener("dragenter", function (e) {
            if (scope.$eval(attrs.ztpTmCanDrop, { $id: id() })) { e.preventDefault(); }
          });
          node.addEventListener("drop", function (e) {
            e.preventDefault();
            over = null;
            scope.$apply(function () { scope.$eval(attrs.ztpTmOnDrop, { $id: id() }); });
          });
        },
      };
    })
    // A column header can be dragged onto another column to move it there. Its own MIME type keeps a column
    // drag apart from a card drag (cards carry text/plain), so a card never lands on a header or vice versa.
    .directive("ztpTmColDnd", function () {
      var TYPE = "application/x-ztp-tm-col";
      return {
        restrict: "A",
        link: function (scope, el, attrs) {
          var node = el[0];
          var kind = function () { return scope.$eval(attrs.ztpTmColDnd); };
          if (kind() === "steps") return;        // the pinned Steps column is not reorderable
          var isCol = function (e) { return !!(e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types || [], TYPE) !== -1); };
          node.setAttribute("draggable", "true");
          node.addEventListener("dragstart", function (e) {
            if (e.dataTransfer) { e.dataTransfer.setData(TYPE, kind()); e.dataTransfer.effectAllowed = "move"; }
            node.classList.add("dragging");
          });
          node.addEventListener("dragend", function () { node.classList.remove("dragging"); });
          node.addEventListener("dragover", function (e) { if (isCol(e)) { e.preventDefault(); node.classList.add("over"); } });
          node.addEventListener("dragleave", function () { node.classList.remove("over"); });
          node.addEventListener("drop", function (e) {
            node.classList.remove("over");
            if (!isCol(e)) return;
            e.preventDefault();
            var from = e.dataTransfer.getData(TYPE);
            scope.$apply(function () { scope.$eval(attrs.ztpTmOnColDrop, { $from: from, $to: kind() }); });
          });
        },
      };
    });

  ztpTemplateMap1011Ctrl.$inject = ["$scope", "config", "$http", "$window", "$timeout", "$q", "$state"];

  function ztpTemplateMap1011Ctrl($scope, config, $http, $window, $timeout, $q, $state) {
    var tm = $window.tplMap;
    var PAGE = 500;
    var ADD_STEP_PLAYBOOK = "Add Step from Action to Device or Automation Profile";

    $scope.config = angular.extend({}, { title: "ZTPF Template Map", openInNewTab: true }, config || {});

    var VERSION = "1.0.11";       // keep in step with info.json; the lint test checks this
    var vm = $scope.vm = {
      state: "loading",          // loading | ready | error
      error: "",
      widgetVersion: VERSION,
      showVersion: $scope.config.showVersion !== false,   // config toggle, default on
      text: "",
      kinds: { source: true, template: true, action: true, profile: true },
      kindList: [],              // the kind pills, in column order (set below once the order is known)
      model: null,
      focus: [],                   // the current selection: record ids grouped per column; within a column the chains union, across columns they narrow
      focusUnion: false,           // the selection is showing as one flat UNION (a Ctrl/Cmd-staged multi-column pick); a plain click on a card of a new kind switches to the per-column drill
      staged: [],                  // boxes toggled with Ctrl/Cmd+click while the key is held; applied to focus on keyup
      ctrlHold: false,             // a Ctrl/Cmd-click gesture is in progress (staged is live)
      stepsFor: null,              // profileId whose steps are shown in the pinned Steps column (null: no steps shown)
      selected: null,            // record id shown in the detail panel
      hover: null,
      dragging: null,
      dropHover: null,           // the box the held record is currently over
      busy: false,
      pending: null,             // a drop waiting for the analyst's yes: {op, title, detail, yes, plan}
      notice: null,              // {kind: ok|error|info, text}
      columns: [],               // [{kind,label,items:[node]}]
      lines: [],                 // [{key,x1,y1,x2,y2,hot}]
      visible: {},
      runsTruncated: false,
      historyOpen: false,
    };

    // ---- load -----------------------------------------------------------------
    // Each dataset is its own request and the board redraws as each one lands, so the
    // first columns appear in about a second instead of waiting for the slowest.
    // Lists use a projected query (POST /api/query + __selectFields): a plain GET with
    // $relationships=true pulls every related step record along (18 MB and ~7 s for
    // the actions on a real box); the projection returns the same links in ~0.6 MB.
    // The big text fields (scripts, output templates, test data) are NOT in the list;
    // a single record is read when its box is opened.
    var LIST_FIELDS = {
      source: ["name", "uuid", "datakey", "type", "recordTags", "ztpfTemplates", "ztpfAutomationActions"],
      template: ["name", "uuid", "outputType", "recordTags", "ztpfMetadataSources", "ztpfAutomationActions"],
      action: ["name", "uuid", "category", "type", "recordTags", "ztpfMetadataSources", "ztpfTemplates"],
      profile: ["name", "uuid", "recordTags"],
    };
    var DATASETS = [
      { key: "sources", kind: "source", label: "data sources" },
      { key: "templates", kind: "template", label: "templates" },
      { key: "actions", kind: "action", label: "actions" },
      { key: "profiles", kind: "profile", label: "profiles" },
      { key: "profileSteps", label: "profile links" },
      { key: "usage", label: "usage" },
      { key: "runs", label: "run history" },
    ];
    var RUN_ROWS = 5000;         // the platform's ceiling for an aggregate; it truncates silently at it
    function query(module, fields) {
      return $http.post("/api/query/" + module + "?$limit=" + PAGE, {
        logic: "AND", filters: [], sort: [], limit: PAGE, __selectFields: fields,
      }).then(function (r) { return (r.data && r.data["hydra:member"]) || []; });
    }
    function usageRows() {
      var body = {
        sort: [], limit: 5000, logic: "AND", filters: [],
        aggregates: [
          { operator: "groupby", field: "ztpfAutomationActions.uuid", alias: "action" },
          { operator: "count", field: "*", alias: "n" },
          { operator: "min", field: "stepStartTimestamp", alias: "first" },
          { operator: "max", field: "stepStartTimestamp", alias: "last" },
        ],
      };
      return $http.post("/api/query/ztpf_device_automation_steps?$limit=5000", body).then(function (r) {
        return (r.data && r.data["hydra:member"]) || [];
      });
    }
    // One row per device step (run group, device, step number and name, status, action, latest time).
    // A run is one run group on one device; the model folds these rows into per-action and
    // per-profile history.
    function runRows() {
      var body = {
        sort: [], limit: RUN_ROWS, logic: "AND", filters: [],
        aggregates: [
          { operator: "groupby", field: "ztpfRunGroups.name", alias: "grp" },
          { operator: "groupby", field: "ztpfDevices.name", alias: "dev" },
          { operator: "groupby", field: "stepNumber", alias: "n" },
          { operator: "groupby", field: "name", alias: "name" },
          { operator: "groupby", field: "status.itemValue", alias: "st" },
          { operator: "groupby", field: "ztpfAutomationActions.uuid", alias: "action" },
          { operator: "max", field: "stepStartTimestamp", alias: "t" },
        ],
      };
      return $http.post("/api/query/ztpf_device_automation_steps?$limit=" + RUN_ROWS, body).then(function (r) {
        var rows = (r.data && r.data["hydra:member"]) || [];
        vm.runsTruncated = rows.length >= RUN_ROWS;
        return rows;
      });
    }
    function request(ds) {
      if (ds.kind) return query(tm.MODULES[ds.kind], LIST_FIELDS[ds.kind]);
      if (ds.key === "profileSteps") return query("ztpf_automation_profile_steps", ["name", "stepSequence", "ztpfAutomationActions", "ztpfAutomationProfiles"]);
      if (ds.key === "runs") return runRows();
      return usageRows();   // a failure is reported in the banner, not swallowed
    }

    vm.progress = { loading: {}, done: 0, total: DATASETS.length, errors: [] };
    vm.loadingLabel = "";
    var data = {};
    var loadSeq = 0;

    function rebuild() {
      vm.model = tm.build(data);
      refresh();
    }

    function load() {
      var seq = ++loadSeq;
      // Keep the previous lists on screen and swap each one in as its new copy lands. Clearing
      // them first made the board shrink to a partial set and regrow, which rebuilt every box
      // (flicker, scroll position lost, a drag in progress dropped).
      vm.detail = {};
      vm.state = "ready";
      vm.error = "";
      vm.progress = { loading: {}, done: 0, total: DATASETS.length, errors: [] };
      DATASETS.forEach(function (ds) { vm.progress.loading[ds.key] = true; });
      vm.loadingLabel = "Loading " + DATASETS.map(function (d) { return d.label; }).join(", ");
      if (!vm.model) vm.model = tm.build({});
      refresh();
      DATASETS.forEach(function (ds) {
        request(ds).then(function (rows) {
          if (seq !== loadSeq) return;           // a newer load superseded this one
          data[ds.key] = rows;
        }, function (err) {
          if (seq !== loadSeq) return;
          data[ds.key] = [];
          vm.progress.errors.push("Could not load " + ds.label + ": " +
            ((err && err.data && (err.data.message || err.data["hydra:description"])) || (err && err.status) || "error"));
        }).then(function () {
          if (seq !== loadSeq) return;
          vm.progress.loading[ds.key] = false;
          vm.progress.done++;
          var still = DATASETS.filter(function (d) { return vm.progress.loading[d.key]; });
          vm.loadingLabel = still.length ? "Loading " + still.map(function (d) { return d.label; }).join(", ") : "";
          rebuild();
        });
      });
    }
    vm.isLoading = function (kind) {
      var ds = DATASETS.filter(function (d) { return d.kind === kind; })[0];
      return !!(ds && vm.progress.loading[ds.key]);
    };
    vm.loadingAny = function () { return vm.progress.done < vm.progress.total; };
    vm.skeleton = [1, 2, 3, 4, 5];

    // ---- column order -----------------------------------------------------------
    // Left to right: Profile, Action, Template, Data Source by default. The analyst can move a column (drag its
    // header, or its arrows); the order is a per-browser preference, like the card layout.
    var COLS_KEY = "ztpTemplateMap.columns";
    var DEFAULT_COLS = ["profile", "action", "template", "source"];
    function validOrder(list) {
      return Array.isArray(list) && list.length === tm.KINDS.length &&
        tm.KINDS.every(function (k) { return list.indexOf(k) !== -1; });
    }
    vm.colOrder = (function () {
      try {
        var saved = JSON.parse(window.localStorage.getItem(COLS_KEY) || "null");
        if (validOrder(saved)) return saved;
      } catch (e) { /* storage blocked or garbage: use the default */ }
      return DEFAULT_COLS.slice();
    })();
    function setOrder(list) {
      vm.colOrder = list;
      try { window.localStorage.setItem(COLS_KEY, JSON.stringify(list)); } catch (e) { /* not persisted; still applied */ }
      vm.kindList = list.map(function (k) { return { kind: k, label: tm.KIND_LABEL[k] }; });
      refresh();
    }
    /** Move a column one place left (-1) or right (+1). */
    vm.moveCol = function (kind, delta) {
      var list = vm.colOrder.slice(), i = list.indexOf(kind), j = i + delta;
      if (i < 0 || j < 0 || j >= list.length) return;
      list.splice(i, 1); list.splice(j, 0, kind);
      setOrder(list);
    };
    /** A header dropped on another column's header: the dragged column takes that place. */
    vm.dropCol = function (from, to) {
      if (from === "steps" || to === "steps") return;   // the pinned Steps column never moves
      var list = vm.colOrder.slice(), i = list.indexOf(from), j = list.indexOf(to);
      if (i < 0 || j < 0 || i === j) return;
      list.splice(i, 1); list.splice(j, 0, from);
      setOrder(list);
    };
    vm.kindList = vm.colOrder.map(function (k) { return { kind: k, label: tm.KIND_LABEL[k] }; });
    vm.resetCols = function () { setOrder(DEFAULT_COLS.slice()); };
    vm.colsMoved = function () { return vm.colOrder.join() !== DEFAULT_COLS.join(); };

    // ---- view state -----------------------------------------------------------
    function refresh() {
      if (!vm.model) return;
      vm.visible = tm.visibleIds(vm.model, { focus: vm.focus, text: vm.text, kinds: vm.kinds, levels: !vm.focusUnion });
      var hiddenByText = 0;
      if (vm.focus.length && (vm.text || "").trim()) {
        var wide = tm.visibleIds(vm.model, { focus: vm.focus, kinds: vm.kinds, levels: !vm.focusUnion });
        Object.keys(wide).forEach(function (id) { if (!vm.visible[id]) hiddenByText++; });
      }
      vm.hiddenByFilter = hiddenByText;
      vm.columns = vm.colOrder.map(function (k) {
        return {
          kind: k, label: tm.KIND_LABEL[k],
          items: vm.model.order[k].filter(function (id) { return vm.visible[id]; })
            .map(function (id) { return vm.model.nodes[id]; }),
        };
      });
      // The Steps column is temporary: it exists only while some profile's Steps toggle is on, it shows
      // only that profile's steps, and it is pinned next to Profiles on the side facing Actions.
      // Opening another profile's steps closes it here.
      var stepItems = (vm.model.steps || [])
        .map(function (id) { return vm.model.nodes[id]; })
        .filter(function (n) {
          return n && vm.stepsFor === n.profileId && vm.visible[n.profileId] && vm.visible[n.id];   // pinned on its profile, and only the steps inside the current narrowing
        })
        .sort(function (a, b) {
          var pa = vm.model.nodes[a.profileId], pb = vm.model.nodes[b.profileId];
          var pn = ((pa && pa.name) || "").localeCompare((pb && pb.name) || "");
          return pn !== 0 ? pn : ((a.sequence || 0) - (b.sequence || 0));
        });
      if (stepItems.length) {
        var stepsCol = { kind: "steps", label: "Steps", items: stepItems, pinned: true };
        var pIdx = -1, aIdx = -1;
        vm.columns.forEach(function (c, i) { if (c.kind === "profile") pIdx = i; if (c.kind === "action") aIdx = i; });
        if (pIdx >= 0 && aIdx >= 0 && aIdx < pIdx) vm.columns.splice(pIdx, 0, stepsCol);
        else vm.columns.splice(pIdx + 1, 0, stepsCol);
      }
      vm.toggleSteps = function (id) {
        var next = vm.stepsFor === id ? null : id;
        vm.stepsFor = next;
        // Steps only exist on screen while their column is pinned open: drop focused steps that
        // are no longer shown (closing the column, or opening a different profile's). Opening
        // the same profile's steps again keeps a focused step.
        vm.focus = vm.focus.filter(function (r) {
          var n = vm.model && vm.model.nodes[r];
          if (!n || n.kind !== "step") return true;
          return next !== null && n.profileId === next;
        });
        refresh();
      };
      // Once now, once after layout settles: the first paint of a cold page can land
      // after the first draw, and a board drawn against a zero-height layout has no links.
      $timeout(drawLines, 0);
      $timeout(drawLines, 300);
    }
    $scope.$watch("vm.text", refresh);
    $scope.$watchCollection("vm.kinds", refresh);

    // Links are drawn only for what is on screen, and only touching the focused
    // or hovered record when there is one, so a full board does not turn to hair.
    function drawLines() {
      var root = $window.document.querySelector("[data-testid='tpm-board']");
      if (!root || !vm.model) { vm.lines = []; return; }
      if (!ro && $window.ResizeObserver) { ro = new $window.ResizeObserver(redraw); ro.observe(root); }
      var base = root.getBoundingClientRect();
      var pos = {};
      var els = root.querySelectorAll("[data-node-id]");
      for (var i = 0; i < els.length; i++) {
        var r = els[i].getBoundingClientRect();
        // A box scrolled out of its column still anchors its lines: the anchor is clamped to
        // the visible edge of the column body. Dropping the line entirely read as a missing
        // relationship -- a step whose action card sits below the fold lost its step->action
        // line while every other step kept theirs.
        var body = els[i].parentNode.getBoundingClientRect();
        var y = r.top - base.top + r.height / 2;
        if (r.top < body.top || r.bottom > body.bottom) {
          y = Math.max(body.top - base.top + 6, Math.min(y, body.bottom - base.top - 6));
        }
        pos[els[i].getAttribute("data-node-id")] = {
          l: r.left - base.left, r: r.right - base.left, y: y,
          col: els[i].getAttribute("data-kind"),
        };
      }
      var emphasis = {};
      [vm.hover].concat(vm.focus, [vm.selected]).forEach(function (id) { if (id) emphasis[id] = true; });
      var hasEmphasis = Object.keys(emphasis).length > 0;
      // With a focus active, the whole CHAIN is the story (roots plus everything the chains
      // reach): those lines are hot, the rest dim. A bare "touches a focused root" test left
      // the chain's own links (action-template, template-source, step-action) at .32 opacity,
      // which read as "missing relationships" on the board. With no focus, only the hovered /
      // selected record's own lines light up.
      var chain = vm.focus.length ? tm.focusSet(vm.model, vm.focus, vm.focusUnion ? undefined : "levels") : null;
      function isHot(a, b) {
        if (chain) return !!(chain[a] && chain[b]);
        return hasEmphasis && (emphasis[a] || emphasis[b]);
      }
      // Steps rendered right now route the profile->action line through themselves.
      var stepIds = vm.model.steps || [];
      var stepsShown = {};
      stepIds.forEach(function (sid) {
        var n = vm.model.nodes[sid];
        if (!n) return;
        if (vm.stepsFor === n.profileId && vm.visible[n.profileId]) stepsShown[sid] = n;
      });
      function mkLine(key, a, b) {
        var pa = pos[a], pb = pos[b];
        if (!pa || !pb) return null;
        if (pa.l > pb.l) { var t = pa; pa = pb; pb = t; }
        var hot = isHot(a, b);
        return { key: key, hot: hot, dim: !hot && (!!chain || hasEmphasis),
                 x1: pa.r, y1: pa.y, x2: pb.l, y2: pb.y, mid: (pa.r + pb.l) / 2 };
      }
      var out = [];
      vm.model.edges.forEach(function (e) {
        var na = vm.model.nodes[e.a], nb = vm.model.nodes[e.b];
        var sid = na && na.kind === "step" ? e.a : (nb && nb.kind === "step" ? e.b : null);
        // A shown step's own edges (step-profile, step-action) coincide exactly with the two
        // halves the profile-action routing draws below; drawing both put two paths on the
        // same coordinates. When the step is not rendered these edges find no pos and draw
        // nothing anyway, so skip them only in that case.
        if (sid && stepsShown[sid] && pos[sid]) return;
        var pId = na && na.kind === "profile" ? e.a : (nb && nb.kind === "profile" ? e.b : null);
        var actId = na && na.kind === "action" ? e.a : (nb && nb.kind === "action" ? e.b : null);
        var routed = [];
        if (pId && actId) {
          stepIds.forEach(function (sid) {
            var st = stepsShown[sid];
            if (st && st.profileId === pId && st.actionId === actId && pos[sid]) routed.push(sid);
          });
        }
        if (routed.length) {
          routed.forEach(function (sid) {
            var l1 = mkLine(e.key + "|" + sid + "|1", pId, sid);
            var l2 = mkLine(e.key + "|" + sid + "|2", sid, actId);
            if (l1) out.push(l1);
            if (l2) out.push(l2);
          });
          return;                              // the direct profile->action line is replaced
        }
        var l = mkLine(e.key, e.a, e.b);
        if (l) out.push(l);
      });
      vm.lines = out;
    }
    function redraw() { $timeout(drawLines, 0); }
    var ro = null;   // watches the board once it exists (it sits behind ng-if until the load ends)
    // scroll does not bubble: capture it so a column scrolling redraws the links
    $window.document.addEventListener("scroll", redraw, true);
    $scope.$on("$destroy", function () {
      if (ro) ro.disconnect();
      angular.element($window).off("resize", redraw);
      $window.document.removeEventListener("scroll", redraw, true);
    });

    vm.curve = function (l) {
      return "M" + l.x1 + "," + l.y1 + " C" + l.mid + "," + l.y1 + " " + l.mid + "," + l.y2 + " " + l.x2 + "," + l.y2;
    };
    // The filters are the text box and the kind pills. Focus has its own "Show all".
    // Card layout: a per-browser preference, so it survives a reload and never needs saving in the widget config.
    var LAYOUT_KEY = "ztpTemplateMap.layout";
    vm.layouts = [
      { id: "pulse", label: "Pulse", hint: "Big number, usage bar, how recently it was used" },
      { id: "runs", label: "Runs", hint: "A strip of the latest run results" },
      { id: "links", label: "Links", hint: "Colour-coded counts of what each record connects to" },
      { id: "health", label: "Health", hint: "The rail shows the last run's outcome, red where it failed" },
      { id: "trend", label: "Trend", hint: "Runs per week over the last 12 weeks" },
      { id: "steps", label: "Steps", hint: "A profile's steps as a stack of chips" },
    ];
    function savedLayout() {
      var v = null;
      try { v = window.localStorage.getItem(LAYOUT_KEY); } catch (e) { /* storage blocked: use the default */ }
      return vm.layouts.some(function (l) { return l.id === v; }) ? v : "pulse";
    }
    vm.layout = savedLayout();
    // Where the detail card opens: beside the board (side), next to the clicked card (anchored), or a bar along the bottom (dock).
    var PLACE_KEY = "ztpTemplateMap.placement";
    vm.placements = [
      { id: "anchored", label: "Popover", hint: "Opens the details as a small floating card right next to the card you clicked. It closes when you click elsewhere." },
      { id: "dock", label: "Dock", hint: "Opens the details as a full-width bar along the bottom of the widget, with the record's fields laid out side by side." },
    ];
    vm.placement = (function () {
      var v = null;
      try { v = window.localStorage.getItem(PLACE_KEY); } catch (e) { /* storage blocked: use the default */ }
      return vm.placements.some(function (p) { return p.id === v; }) ? v : "anchored";
    })();
    vm.setPlacement = function (id) {
      if (!vm.placements.some(function (p) { return p.id === id; })) return;
      vm.placement = id;
      try { window.localStorage.setItem(PLACE_KEY, id); } catch (e) { /* applied, not stored */ }
      drawLines();
    };
    vm.setLayout = function (id) {
      if (!vm.layouts.some(function (l) { return l.id === id; })) return;
      vm.layout = id;
      try { window.localStorage.setItem(LAYOUT_KEY, id); } catch (e) { /* not persisted; still applied */ }
    };
    var GLYPH = { source: "S", template: "T", action: "A", profile: "P" };
    vm.glyph = function (k) { return GLYPH[k]; };
    // Health: the card's rail takes the last run's outcome; records with no runs use how recently they were used.
    vm.railClass = function (n) {
      if (n.runs.runCount) {
        var c = vm.statusClass(n.runs.list[0].status);
        return "rail-" + (c || "none");
      }
      return "rail-" + vm.fresh(n);
    };
    vm.healthText = function (n) {
      if (n.runs.runCount) {
        var st = n.runs.list[0].status;
        var head = st === "Fail" ? "Last run failed" : st === "Complete" ? "Healthy" : st === "Running" ? "Running now" : st;
        return head + (n.fails ? " \u00b7 " + n.fails + " of " + n.strip.length + " recent failed" : "");
      }
      var f = vm.fresh(n);
      return f === "fresh" ? "Active" : f === "warm" ? "Quiet" : f === "cold" ? "Stale" : (n.kind === "profile" ? vm.noRunsText(n) : "Unused");
    };
    vm.healthSub = function (n) {
      if (n.runs.runCount) return n.runs.runCount + " run" + (n.runs.runCount === 1 ? "" : "s") + " on " + n.runs.deviceCount + " device" + (n.runs.deviceCount === 1 ? "" : "s") + ", " + vm.ago(n.runs.last);
      return n.weight ? n.weight + " device step" + (n.weight === 1 ? "" : "s") + ", " + vm.ago(vm.lastOf(n)) : "";
    };
    vm.barH = function (count, peak) { return count && peak ? Math.max(3, Math.round(28 * count / peak)) : 1; };
    // A profile whose own runs were not attributed may still have actions that ran: do not say "no runs".
    vm.noRunsText = function (n) {
      return n.actionRuns && n.actionRuns.runCount
        ? "None tied to this profile; its actions ran " + n.actionRuns.runCount + " time" + (n.actionRuns.runCount === 1 ? "" : "s")
        : "No runs";
    };
    vm.probableTip = function (n) {
      return n.runs.probableCount + " of these runs are probable: their steps match the start of this profile's steps, which have changed since";
    };
    var WORD = { source: ["data source", "data sources"], template: ["template", "templates"], action: ["action", "actions"], profile: ["profile", "profiles"] };
    vm.relWord = function (kind, n) { return WORD[kind][n === 1 ? 0 : 1]; };
    vm.relLabel = function (kind, n) { return n + " related " + vm.relWord(kind, n); };
    vm.ago = function (sec) { return tm.ago(sec); };
    vm.lastOf = function (n) { return n.kind === "profile" ? n.runs.last : n.uses.last; };
    vm.fresh = function (n) { return tm.freshness(vm.lastOf(n)); };
    vm.relTotal = function (n) {
      return tm.KINDS.reduce(function (t, k) { return k === n.kind ? t : t + (n.rel[k] || 0); }, 0);
    };
    vm.shareTip = function (n) {
      return n.weight + (n.kind === "profile" ? " runs" : " device steps") + (n.share >= 1 ? " (the most of any " : " (" + Math.round(n.share * 100) + "% of the busiest ") + n.kind + ")";
    };
    // The tooltip carries every figure.
    vm.cardTip = function (n) {
      var parts = [n.name];
      if (n.subtitle) parts.push(n.subtitle);
      if (n.kind === "profile") {
        parts.push(n.runs.runCount ? n.runs.runCount + " runs on " + n.runs.deviceCount + " devices, last " + vm.day(n.runs.last) : vm.noRunsText(n));
      } else {
        parts.push(n.uses.count ? n.uses.count + " device steps" + (n.uses.last ? ", last " + vm.day(n.uses.last) : "") : "Unused");
        if (n.kind === "action") parts.push(n.profileCount + " profile" + (n.profileCount === 1 ? "" : "s"));
      }
      return parts.join(" | ");
    };
    vm.filtersActive = function () {
      return !!(vm.text && vm.text.trim()) || tm.KINDS.some(function (k) { return vm.kinds[k] === false; });
    };
    vm.clearFilters = function () {
      vm.text = "";
      tm.KINDS.forEach(function (k) { vm.kinds[k] = true; });
    };
    vm.setHover = function (id) { vm.hover = id; drawLines(); };
    vm.select = function (id, ev) {
      vm.selected = (vm.selected === id) ? null : id;
      if (vm.selected) { vm.historyOpen = false; vm.infoOpen = false; placeNear(ev); loadDetail(vm.selected); }
      drawLines();
    };
    // Anchored popover: open beside the clicked card, on whichever side has room, kept inside the widget.
    var PANEL_W = 380, PANEL_GAP = 12, PANEL_H = 460, PANEL_MIN_H = 360;
    function placeNear(ev) {
      vm.anchor = null;
      var card = ev && ev.currentTarget;
      var root = card && card.closest && card.closest(".tpm");
      if (!root || !card.getBoundingClientRect) return;
      var c = root.getBoundingClientRect(), r = card.getBoundingClientRect();
      var left = r.right + PANEL_GAP - c.left;
      if (left + PANEL_W > c.width) left = r.left - PANEL_GAP - PANEL_W - c.left;          // no room on the right: flip
      left = Math.max(4, Math.min(left, c.width - PANEL_W - 4));
      var top = r.top - c.top;
      var room = (window.innerHeight || 0) - c.top - PANEL_H;                                // keep it on screen
      if (c.top < window.innerHeight && top > room) top = Math.max(0, room);
      // Never taller than the widget: a popover hanging below a short board grew the page and shifted the
      // columns. Keep a workable height, and let the panel scroll inside if the board is short.
      if (c.height - top - 4 < PANEL_MIN_H) top = Math.max(0, c.height - PANEL_MIN_H - 4);
      var maxH = Math.max(200, Math.round(c.height - top - 4));
      vm.anchor = { left: Math.round(left), top: Math.max(0, Math.round(top)), maxH: maxH };
    }
    vm.panelStyle = function () {
      return vm.placement === "anchored" && vm.anchor
        ? { left: vm.anchor.left + "px", top: vm.anchor.top + "px", right: "auto", maxHeight: vm.anchor.maxH + "px" } : {};
    };
    vm.closeDetail = function () { vm.selected = null; drawLines(); };
    // Info: what the cards' words, colours and bars mean. The thresholds come from the model, so the text cannot drift.
    vm.infoOpen = false;
    vm.thresholds = { fresh: tm.FRESH_DAYS, warm: tm.WARM_DAYS, strip: tm.STRIP_LEN, weeks: tm.WEEKS };
    vm.openInfo = function () {
      vm.infoOpen = !vm.infoOpen;
      if (vm.infoOpen) { vm.selected = null; vm.historyOpen = false; }
      drawLines();
    };
    vm.closeInfo = function () { vm.infoOpen = false; };
    // Esc backs out one layer: a confirmation, then the history, then the detail card.
    function onKey(e) {
      if (e.key !== "Escape") return;
      $scope.$apply(function () {
        if (vm.pending) vm.pending = null;
        else if (vm.infoOpen) vm.infoOpen = false;
        else if (vm.historyOpen) vm.historyOpen = false;
        else if (vm.selected) vm.closeDetail();
      });
    }
    // Lifting Ctrl/Cmd applies the staged Ctrl+click selection as the focus.
    function onKeyUp(e) {
      if (e.ctrlKey || e.metaKey) return;         // still holding a modifier
      if (!vm.ctrlHold) return;
      $scope.$apply(function () { vm.applyStaged(); });
    }
    $window.document.addEventListener("keydown", onKey);
    $window.document.addEventListener("keyup", onKeyUp);
    // Switching window while Ctrl/Cmd is held never delivers the keyup: apply the staged selection on blur.
    function onBlur() {
      if (!vm.ctrlHold) return;
      $scope.$apply(function () { vm.applyStaged(); });
    }
    $window.addEventListener("blur", onBlur);
    // A popover closes when you click away from it (a click on a card still selects that card).
    function onAway(e) {
      if (vm.placement !== "anchored" || (!vm.selected && !vm.historyOpen && !vm.infoOpen) || vm.pending) return;
      var t = e.target;
      if (!t || !t.closest || t.closest(".tpm-panel") || t.closest(".tpm-box") || t.closest(".tpm-head")) return;
      if (!t.closest(".tpm")) return;                       // only clicks inside this widget
      $scope.$apply(function () { vm.selected = null; vm.historyOpen = false; vm.infoOpen = false; });
      drawLines();
    }
    $window.document.addEventListener("click", onAway);
    $scope.$on("$destroy", function () {
      $window.document.removeEventListener("keydown", onKey);
      $window.document.removeEventListener("keyup", onKeyUp);
      $window.removeEventListener("blur", onBlur);
      $window.document.removeEventListener("click", onAway);
    });
    // The list carries no scripts. Read the one record (cached) when its box is opened.
    vm.detail = {};            // id -> {state: loading|ready|error, fields: []}
    vm.expanded = {};          // "<id>|<field key>" -> true when shown in full
    function loadDetail(id) {
      var n = vm.model && vm.model.nodes[id];
      if (!n || (vm.detail[id] && vm.detail[id].state !== "error")) return;
      vm.detail[id] = { state: "loading", fields: [] };
      $http.get(id).then(function (r) {
        vm.detail[id] = { state: "ready", fields: tm.fieldsFor(n.kind, r.data || {}) };
      }, function () {
        vm.detail[id] = { state: "error", fields: [] };
      });
    }
    vm.detailOf = function (id) { return vm.detail[id] || { state: "loading", fields: [] }; };
    vm.isLong = function (v) { return typeof v === "string" && (v.split("\n").length > 8 || v.length > 600); };
    vm.toggle = function (id, key) { vm.expanded[id + "|" + key] = !vm.expanded[id + "|" + key]; };
    vm.isExpanded = function (id, key) { return !!vm.expanded[id + "|" + key]; };
    // The board is selected per COLUMN. Within one column the selected records' chains UNION
    // (Ctrl/Cmd+click stages several; a plain click on an unselected card of a column that
    // already has a selection joins it), and across columns the unions INTERSECT: drilling from
    // the selected profiles into one action narrows the board to what they share, so the action's
    // OTHER profiles never leak in. Clicking a selected card de-selects just that card, one at a
    // time; a column header's Clear button drops that column's whole selection. Every column's
    // selection dropped means the full board again, and an open Steps column collapses with it.
    // A staged click never opens the detail card: that is the card's Details button (vm.select).
    vm.focusOn = function (ids) { vm.focus = asArray(ids); vm.focusUnion = false; refresh(); };
    function asArray(ids) { return (Array.isArray(ids) ? ids : [ids]).filter(function (v, i, a) { return v && a.indexOf(v) === i; }); }
    function kindOf(id) { return (vm.model && vm.model.nodes[id]) ? vm.model.nodes[id].kind : null; }
    vm.cardClick = function (id, $event) {
      var mod = $event && ($event.ctrlKey || $event.metaKey);
      if (mod) {
        if (!vm.ctrlHold) { vm.staged = vm.focus.slice(); vm.ctrlHold = true; }
        var i = vm.staged.indexOf(id);
        if (i >= 0) vm.staged.splice(i, 1); else vm.staged.push(id);
        return;                                     // no board change until the key comes up
      }
      vm.staged = []; vm.ctrlHold = false;
      var fi = vm.focus.indexOf(id);
      if (fi >= 0) {
        vm.focus.splice(fi, 1);                     // de-select just this record; the rest of the selection stays
        if (!vm.focus.length) {
          vm.focusUnion = false;
          vm.stepsFor = null;                       // nothing selected: the full board, Steps column collapsed
        }
      } else if (vm.focusUnion && kindOf(id) && vm.focus.some(function (f) { return kindOf(f) === kindOf(id); })) {
        vm.focus.push(id);                          // same column as an existing selection: it joins the union
      } else {
        vm.focusUnion = false;                      // a new column: switch the board to the per-column drill
        vm.focus.push(id);
      }
      refresh();
    };
    // Releasing Ctrl/Cmd applies the staged selection as the focus (union of chains).
    vm.applyStaged = function () {
      if (!vm.ctrlHold) return;
      vm.focus = asArray(vm.staged);
      vm.focusUnion = true;
      vm.ctrlHold = false;
      refresh();
    };
    // Per-column Clear: the header button of a column drops that column's selections ("steps"
    // column -> step records) and keeps every other column's. Dropping the last one empties the
    // focus (full board, Steps column collapsed).
    vm.colSelected = function (kind) {
      var nk = kind === "steps" ? "step" : kind;
      return vm.focus.some(function (f) { return kindOf(f) === nk; });
    };
    vm.clearCol = function (kind) {
      var nk = kind === "steps" ? "step" : kind;
      vm.focus = vm.focus.filter(function (f) { return kindOf(f) !== nk; });
      vm.staged = []; vm.ctrlHold = false;
      if (!vm.focus.length) { vm.focusUnion = false; vm.stepsFor = null; }
      refresh();
      if (vm.stepsFor && !vm.visible[vm.stepsFor]) { vm.stepsFor = null; refresh(); }   // the pinned profile is gone from the board: collapse its Steps column
    };
    vm.clearFocus = function () {
      vm.focus = []; vm.staged = []; vm.ctrlHold = false; vm.focusUnion = false;
      vm.stepsFor = null;                           // Show all also collapses an open Steps column
      refresh();
    };
    vm.reload = function () { vm.notice = null; load(); };
    vm.focusNames = function () {
      if (!vm.model || !vm.focus.length) return "";
      var names = vm.focus.map(function (id) { return vm.model.nodes[id] ? vm.model.nodes[id].name : id; });
      return names.length <= 3 ? names.join(", ") : names.slice(0, 3).join(", ") + " +" + (names.length - 3) + " more";
    };
    vm.focusNode = function () { return vm.focus.length === 1 && vm.model ? vm.model.nodes[vm.focus[0]] : null; };
    vm.selectedNode = function () { return vm.selected && vm.model ? vm.model.nodes[vm.selected] : null; };
    vm.fmt = function (sec) { return tm.formatTime(sec); };
    vm.day = function (sec) { return tm.formatTime(sec).split(" ")[0]; };
    vm.runsAll = {};           // id -> true when every run is listed, not just the newest
    vm.runsShown = function (n) { return vm.runsAll[n.id] ? n.runs.list : n.runs.list.slice(0, 8); };
    vm.toggleRuns = function (n) { vm.runsAll[n.id] = !vm.runsAll[n.id]; };
    vm.hasRuns = function (n) { return !!(n && n.runs && n.runs.runCount); };
    vm.statusClass = function (st) {
      return st === "Complete" ? "ok" : st === "Fail" ? "bad" : st === "Running" ? "run" : "mute";
    };
    vm.related = function (id) {
      if (!vm.model || !id) return [];
      return vm.model.adj[id].map(function (o) { return vm.model.nodes[o]; })
        .sort(function (a, b) { return a.kind === b.kind ? a.name.localeCompare(b.name) : tm.KINDS.indexOf(a.kind) - tm.KINDS.indexOf(b.kind); });
    };
    vm.kindLabel = function (k) { return tm.KIND_LABEL[k]; };
    // Clicking a step toggles the step in the focus set exactly like the other boxes (cardClick):
    // with nothing else focused the board narrows to that step alone (its profile, its action and
    // the action's templates and sources); with other selections active the step JOINS them, and
    // clicking the focused step again removes only the step -- the other selections survive.
    // (A step's chain is a subset of its profile's, so alongside a focused profile the click's
    // visible effect is the step's own highlight.)
    vm.stepClick = function (n, $event) { if (n && n.id) vm.cardClick(n.id, $event); };
    vm.openRecord = function (node) {
      var uuid = node.id.split("/").pop();
      var mod = tm.MODULES[node.kind];
      if (!mod) return;
      var href = null;
      try { href = $state && $state.href ? $state.href("main.modulesDetail", { module: mod, id: uuid }) : null; } catch (e) { href = null; }
      if (!href) href = "/modules/" + encodeURIComponent(mod) + "/" + encodeURIComponent(uuid);
      $window.open(href, vm.config_newtab ? "_blank" : "_self");
    };
    vm.config_newtab = !!$scope.config.openInNewTab;

    // ---- drag and drop --------------------------------------------------------
    vm.canDrag = function (id) {
      var n = vm.model && vm.model.nodes[id];
      return !!n && tm.canDrag(n.kind);
    };
    vm.dragStart = function (id) {
      if (!vm.canDrag(id)) return;      // a template or profile has nowhere to be dropped
      vm.dragging = id; vm.dropHover = null; vm.notice = null;
    };
    vm.dragEnd = function () { vm.dragging = null; vm.dropHover = null; };
    vm.overStart = function (id) { vm.dropHover = id; };
    vm.overEnd = function (id) { if (vm.dropHover === id) vm.dropHover = null; };
    // The visual state of a box while something is held: target (could accept the
    // drop), over (the pointer is on an accepting box), refuse (pointer is on a box
    // that cannot take it), held (the box being dragged).
    vm.dropState = function (id) {
      if (!vm.dragging) return "";
      if (id === vm.dragging) return "held";
      var ok = vm.canDrop(id);
      if (vm.dropHover === id) return ok ? "over" : "refuse";
      return ok ? "target" : "";
    };
    vm.canDrop = function (targetId) {
      if (!vm.dragging || !vm.model) return false;
      return !!tm.dropPlan(vm.model, vm.dragging, targetId).op;
    };
    // A drop never writes. It opens a confirmation that says exactly what will happen;
    // only vm.confirm() performs it.
    vm.drop = function (targetId) {
      var dragId = vm.dragging;
      vm.dragging = null;
      vm.dropHover = null;
      var plan = tm.dropPlan(vm.model, dragId, targetId);
      if (plan.error) { vm.notice = { kind: "error", text: plan.error }; return; }
      vm.notice = null;
      if (plan.op === "addStep") {
        vm.pending = {
          op: plan.op, plan: plan, yes: "Add step",
          title: "Add a step to " + plan.profile.name + "?",
          detail: "Runs the \"Add Step from Action\" playbook on this profile. Pick \"" + plan.action.name +
                  "\" in the prompt that opens.",
        };
      } else if (plan.op === "link") {
        vm.pending = {
          op: plan.op, plan: plan, yes: "Link",
          title: "Link " + plan.source.name + " to " + plan.target.name + "?",
          detail: "Adds the data source " + plan.source.name + " to this " + plan.target.kind +
                  "'s data sources. Nothing is removed.",
        };
      }
    };
    vm.cancelPending = function () { vm.pending = null; };
    vm.confirm = function () {
      var pend = vm.pending;
      if (!pend || vm.busy) return;
      vm.pending = null;
      if (pend.op === "addStep") return addStep(pend.plan);
      if (pend.op === "link") return linkSource(pend.plan);
      if (pend.op === "undoLink") return undoLink(pend.plan);
      if (pend.op === "undoStep") return undoStep(pend.plan);
    };

    // The record's relations as they are NOW, not as the board last loaded them: writing a stale
    // list would silently drop a link someone else just made.
    function currentSources(targetId) {
      var mod = targetId.split("/")[3], uuid = targetId.split("/").pop();
      return $http.post("/api/query/" + mod + "?$limit=1", {
        logic: "AND", filters: [{ field: "uuid", operator: "eq", value: uuid }], sort: [], limit: 1,
        __selectFields: ["ztpfMetadataSources"],
      }).then(function (r) {
        var rec = ((r.data && r.data["hydra:member"]) || [])[0] || {};
        return (Array.isArray(rec.ztpfMetadataSources) ? rec.ztpfMetadataSources : [])
          .map(function (x) { return x["@id"] || x; });
      });
    }
    // Add (add=true) or remove one data source on a template or action, from its live list.
    function writeSource(sourceId, targetId, add) {
      return currentSources(targetId).then(function (cur) {
        var next = cur.filter(function (i) { return i !== sourceId; });
        if (add) next.push(sourceId);
        return $http.put(targetId, { ztpfMetadataSources: next });
      });
    }
    function linkSource(plan) {
      vm.busy = true;
      return writeSource(plan.source.id, plan.target.id, true).then(function () {
        vm.notice = { kind: "ok", text: "Linked data source " + plan.source.name + " to " + plan.target.name + "." };
        vm.busy = false;
        afterWrite();
      }, function (err) {
        vm.busy = false;
        vm.notice = { kind: "error", text: "Could not link: " + ((err.data && err.data.message) || err.status) };
      });
    }
    function afterWrite() { load(); if (vm.historyOpen) loadHistory(); }

    // ---- recent changes and undo ------------------------------------------------------
    // The list comes from the platform's own audit log, so it also shows changes made before this
    // widget existed or from another browser, and an undo is itself audited by the platform.
    var HISTORY_DAYS = 30;
    vm.history = { state: "idle", items: [], error: "" };
    function auditQuery(operation, entityType) {
      var now = Date.now();
      return $http.post("/api/gateway/audit/activities", {
        startDate: now - HISTORY_DAYS * 86400000, endDate: now + 60000, page: 0, limit: 200,
        operation: operation, entityType: entityType,
      }).then(function (r) { return (r.data && r.data.content) || []; });
    }
    function loadHistory() {
      vm.history.state = "loading";
      $q.all([
        auditQuery("Link", "ztpf_metadata_sources"),
        auditQuery("Unlink", "ztpf_metadata_sources"),
        auditQuery("Create", "ztpf_automation_profile_steps"),
      ]).then(function (parts) {
        vm.history = { state: "ready", error: "", items: tm.historyItems(vm.model, [].concat(parts[0], parts[1], parts[2]), 60) };
      }, function (err) {
        vm.history = { state: "error", items: [], error: (err && err.data && err.data.message) || "Could not read the audit log." };
      });
    }
    vm.openHistory = function () {
      vm.historyOpen = !vm.historyOpen;
      if (vm.historyOpen) { vm.selected = null; vm.infoOpen = false; loadHistory(); }
      drawLines();
    };
    vm.closeHistory = function () { vm.historyOpen = false; };
    vm.historyText = function (it) {
      if (it.type === "link") {
        return (it.op === "Link" ? "Linked " : "Unlinked ") + "data source " + it.source.name +
               (it.op === "Link" ? " to " : " from ") + it.target.kind + " " + it.target.name;
      }
      return "Added step " + (it.step.number != null ? it.step.number + " " : "") + "\"" + it.step.name + "\" (" +
             it.step.action + ") to profile " + it.step.profile;
    };
    vm.undoLabel = function (it) {
      return it.undo === "unlink" ? "Undo (unlink)" : it.undo === "relink" ? "Undo (link again)" : "Undo (delete step)";
    };
    // Undo never writes either: it opens the same confirmation.
    vm.undo = function (it) {
      if (!it.undo) return;
      if (it.undo === "delete") {
        vm.pending = { op: "undoStep", plan: it, yes: "Delete step",
          title: "Delete step " + (it.step.number != null ? it.step.number + " " : "") + "from " + it.step.profile + "?",
          detail: "Removes the step \"" + it.step.name + "\" (" + it.step.action + ") that was added on " + vm.fmt(it.time) +
                  ". The profile's other steps keep their numbers, so a gap is left." };
      } else {
        var unlink = it.undo === "unlink";
        vm.pending = { op: "undoLink", plan: it, yes: unlink ? "Unlink" : "Link again",
          title: (unlink ? "Remove " : "Link ") + it.source.name + (unlink ? " from " : " to ") + it.target.name + "?",
          detail: "Undoes the change made on " + vm.fmt(it.time) + (it.user ? " by " + it.user : "") + ". Other data sources on this " +
                  it.target.kind + " are left as they are." };
      }
    };
    function undoLink(it) {
      vm.busy = true;
      return writeSource(it.source.id, it.target.id, it.undo === "relink").then(function () {
        vm.busy = false;
        vm.notice = { kind: "ok", text: (it.undo === "unlink" ? "Unlinked " : "Linked ") + it.source.name +
          (it.undo === "unlink" ? " from " : " to ") + it.target.name + "." };
        afterWrite();
      }, function (err) {
        vm.busy = false;
        vm.notice = { kind: "error", text: "Could not undo: " + ((err.data && err.data.message) || err.status) };
      });
    }
    function undoStep(it) {
      vm.busy = true;
      return $http.delete(it.step.id).then(function () {
        vm.busy = false;
        vm.notice = { kind: "ok", text: "Deleted step \"" + it.step.name + "\" from " + it.step.profile + "." };
        afterWrite();
      }, function (err) {
        vm.busy = false;
        vm.notice = { kind: "error", text: "Could not delete the step: " + ((err.data && err.data.message) || err.status) };
      });
    }

    // The playbook is a manual action on ztpf_automation_profiles: look up its
    // route and uuid, then fire it on the profile. It then asks which action to
    // add, in the platform's own prompt (answering that prompt from here is the
    // next iteration), so the notice names the action to pick.
    function addStep(plan) {
      vm.busy = true;
      return $http.post("/api/query/workflows?$limit=5", {
        logic: "AND", filters: [{ field: "name", operator: "eq", value: ADD_STEP_PLAYBOOK }],
        __selectFields: ["uuid", "name", "isActive", "steps"],
      }).then(function (r) {
        var pb = ((r.data && r.data["hydra:member"]) || [])[0];
        if (!pb) throw new Error("The playbook \"" + ADD_STEP_PLAYBOOK + "\" is not on this system.");
        var trig = (pb.steps || []).filter(function (s) { return s.arguments && s.arguments.route; })[0];
        if (!trig) throw new Error("That playbook has no manual trigger route.");
        return $http.post("/api/triggers/1/action/" + trig.arguments.route, {
          __uuid: pb.uuid, __resource: "ztpf_automation_profiles", records: [plan.profile.id],
        });
      }).then(function () {
        vm.busy = false;
        vm.notice = { kind: "info", text: "Started \"Add Step from Action\" on " + plan.profile.name +
          ". Pick the action \"" + plan.action.name + "\" in the prompt that opens." };
      }, function (err) {
        vm.busy = false;
        vm.notice = { kind: "error", text: (err && err.message) || ("Could not start the playbook: " + (err && err.status)) };
      });
    }

    load();
  }
})();
