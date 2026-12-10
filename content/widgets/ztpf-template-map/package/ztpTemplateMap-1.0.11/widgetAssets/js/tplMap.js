/* Copyright start
   MIT License
   Copyright (c) 2026 Dylan Spille
   Copyright end */
// Pure model for the ZTPF Template Map: no Angular, no DOM, no HTTP, so jest
// can exercise every rule. Loaded via <script> as window.tplMap (and via
// require() in tests).
//
// Node kinds, left to right on the board:
//   source   ztpf_metadata_sources        (data sources)
//   template ztpf_templates
//   action   ztpf_automation_actions
//   profile  ztpf_automation_profiles
// Edges (undirected for focus purposes):
//   source-template, source-action, template-action  (relation fields on the records)
//   action-profile                                   (a profile step that names the action)
// Usage = device steps (ztpf_device_automation_steps) per action (an aggregate). A template
// or data source has no steps of its own: its usage is the sum over the actions
// that use it, and its first/last are the earliest/latest of those actions'.
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.tplMap = factory();
})(typeof window !== "undefined" ? window : this, function () {
  "use strict";

  var MODULES = {
    source: "ztpf_metadata_sources",
    template: "ztpf_templates",
    action: "ztpf_automation_actions",
    profile: "ztpf_automation_profiles",
    step: "ztpf_automation_profile_steps",
  };
  var KINDS = ["source", "template", "action", "profile"];
  var KIND_LABEL = { source: "Data sources", template: "Templates", action: "Actions", profile: "Profiles", step: "Steps" };

  function iriOf(v) {
    if (!v) return null;
    if (typeof v === "string") return v;
    return v["@id"] || null;
  }
  function asList(v) {
    if (v == null) return [];
    return Array.isArray(v) ? v : [v];
  }
  function picklist(v) {
    if (!v) return "";
    return typeof v === "string" ? v : (v.itemValue || "");
  }
  function nonEmpty(s) { return typeof s === "string" && s.trim() !== ""; }

  // Every node has: id (the record IRI), kind, name, fields[] (the "important
  // fields", each {key,label,value,long}), usage {count,first,last}, tags.
  function field(key, label, value, long) {
    return { key: key, label: label, value: value, long: !!long };
  }
  function present(fields) {
    return fields.filter(function (f) {
      var v = f.value;
      if (v == null) return false;
      if (typeof v === "string") return nonEmpty(v) && v.trim() !== "<p></p>";
      if (typeof v === "object") return Object.keys(v).length > 0;
      return true;
    });
  }
  function asText(v) {
    if (v == null) return "";
    return typeof v === "string" ? v : JSON.stringify(v, null, 2);
  }

  function sourceNode(r) {
    return {
      id: iriOf(r), kind: "source", name: r.name || "(unnamed)",
      subtitle: r.datakey ? "data." + r.datakey : picklist(r.type),
      tags: r.recordTags || [],
      fields: present([
        field("type", "Type", picklist(r.type)),
        field("datakey", "Data key", r.datakey),
        field("script", "Script", asText(r.script), true),
        field("exampleOutput", "Example output", asText(r.exampleOutput), true),
        field("inputParameters", "Input parameters", asText(r.inputParameters), true),
      ]),
    };
  }
  function templateNode(r) {
    return {
      id: iriOf(r), kind: "template", name: r.name || "(unnamed)",
      subtitle: picklist(r.outputType),
      tags: r.recordTags || [],
      fields: present([
        field("script", "Script payload", asText(r.script), true),
        field("exampleOutputText", "Example output", asText(r.exampleOutputText), true),
        field("exampleOutputTextMarkdown", "Example output (markdown)", asText(r.exampleOutputTextMarkdown), true),
        field("exampleOutputJSON", "Example output (JSON)", asText(r.exampleOutputJSON), true),
        field("exampleJinjaVars", "Test data", asText(r.exampleJinjaVars), true),
        field("inputParameters", "Input parameters", asText(r.inputParameters), true),
      ]),
    };
  }
  function actionNode(r) {
    var cat = picklist(r.category), typ = picklist(r.type);
    return {
      id: iriOf(r), kind: "action", name: r.name || "(unnamed)",
      subtitle: [cat, typ].filter(nonEmpty).join(" / "),
      tags: r.recordTags || [],
      fields: present([
        field("script", "Script payload", asText(r.script), true),
        field("outputTemplateText", "Output template", asText(r.outputTemplateText), true),
        field("outputTemplateMarkdown", "Output template (markdown)", asText(r.outputTemplateMarkdown), true),
        field("outputTemplateJSON", "Output template (JSON)", asText(r.outputTemplateJSON), true),
        field("outputStatusTemplate", "Status template", asText(r.outputStatusTemplate), true),
        field("exampleJinjaVars", "Test data", asText(r.exampleJinjaVars), true),
        field("inputParameters", "Input parameters", asText(r.inputParameters), true),
        field("configParameters", "Config parameters", asText(r.configParameters), true),
      ]),
    };
  }
  // A profile step: its sequence is the card title, the name the small line. Steps carry no edges and
  // are NOT in KINDS (the board has no reorderable Steps column); they are registered as nodes so the
  // detail panel, selection and focus code work unchanged, and the view builds the pinned Steps column
  // from model.steps. Args are not in the list payload; clicking Details fetches the record (stepARGS).
  // A relation in a record is either an embedded object (GET one record: carries name) or a bare IRI
  // (list projection: carries nothing).
  function relName(rel) {
    if (rel && typeof rel === "object" && rel.name) return rel.name;
    return iriOf(rel);
  }
  function relId(rel) { return iriOf(rel); }
  function stepNode(r) {
    var seq = Number(r.stepSequence);
    return {
      id: iriOf(r), kind: "step", name: r.name || ("Step " + (isFinite(seq) ? seq : "?")),
      subtitle: isFinite(seq) ? "Step " + seq : "",
      sequence: isFinite(seq) ? seq : null,
      profileId: relId(r.ztpfAutomationProfiles),
      actionId: relId(r.ztpfAutomationActions),
      tags: r.recordTags || [],
      fields: present([
        field("stepSequence", "Step #", r.stepSequence),
        field("name", "Name", r.name),
        field("triggerKey", "Trigger key", r.triggerKey),
        field("stepARGS", "Arguments", asText(r.stepARGS), true),
        field("profile", "Profile", relName(r.ztpfAutomationProfiles)),
        field("action", "Action", relName(r.ztpfAutomationActions)),
      ]),
    };
  }
  function profileNode(r) {
    return {
      id: iriOf(r), kind: "profile", name: r.name || "(unnamed)",
      subtitle: "", tags: r.recordTags || [],
      fields: present([field("description", "Description", asText(r.description), true)]),
    };
  }
  var BUILDERS = { source: sourceNode, template: templateNode, action: actionNode, profile: profileNode, step: stepNode };

  var MODULE_IRI = { action: "/api/3/ztpf_automation_actions/" };

  // Epoch seconds from an epoch number or the aggregate's "YYYY-MM-DD HH:MM:SS"
  // (read as UTC); null for blank or unparseable.
  function ts(v) {
    if (v == null || v === "") return null;
    var n = Number(v);
    if (isFinite(n)) return n > 0 ? n : null;
    var ms = Date.parse(String(v).replace(" ", "T") + (/[zZ]|[+-]\d\d:?\d\d$/.test(v) ? "" : "Z"));
    return isNaN(ms) ? null : Math.floor(ms / 1000);
  }

  // raw = { sources, templates, actions, profiles, profileSteps, usage }
  function build(raw) {
    raw = raw || {};
    var nodes = {};
    var order = { source: [], template: [], action: [], profile: [] };
    KINDS.forEach(function (kind) {
      var key = { source: "sources", template: "templates", action: "actions", profile: "profiles" }[kind];
      asList(raw[key]).forEach(function (r) {
        var n = BUILDERS[kind](r);
        if (!n.id) return;
        n.uses = { count: 0, first: null, last: null };
        n.profileCount = 0;
        nodes[n.id] = n;
        order[kind].push(n.id);
      });
    });

    var edgeSet = {}, edges = [];
    function link(a, b) {
      if (!a || !b || a === b || !nodes[a] || !nodes[b]) return;
      var k = a < b ? a + "|" + b : b + "|" + a;
      if (edgeSet[k]) return;
      edgeSet[k] = true;
      edges.push({ a: a, b: b, key: k });
    }

    asList(raw.sources).forEach(function (r) {
      asList(r.ztpfTemplates).forEach(function (t) { link(iriOf(r), iriOf(t)); });
      asList(r.ztpfAutomationActions).forEach(function (a) { link(iriOf(r), iriOf(a)); });
    });
    asList(raw.templates).forEach(function (r) {
      asList(r.ztpfMetadataSources).forEach(function (s) { link(iriOf(r), iriOf(s)); });
      asList(r.ztpfAutomationActions).forEach(function (a) { link(iriOf(r), iriOf(a)); });
    });
    asList(raw.actions).forEach(function (r) {
      asList(r.ztpfMetadataSources).forEach(function (s) { link(iriOf(r), iriOf(s)); });
      asList(r.ztpfTemplates).forEach(function (t) { link(iriOf(r), iriOf(t)); });
    });
    asList(raw.profileSteps).forEach(function (st) {
      link(iriOf(st.ztpfAutomationActions), iriOf(st.ztpfAutomationProfiles));
    });
    // Steps become nodes too, so selection/details work; they get no edges and stay out of KINDS.
    var steps = [];
    asList(raw.profileSteps).forEach(function (st) {
      var n = stepNode(st);
      if (!n.id) return;
      n.uses = { count: 0, first: null, last: null };
      n.profileCount = 0;
      // The list projection carries relations as bare IRIs: upgrade to the names now that the
      // profile/action nodes are known.
      var pName = n.profileId && nodes[n.profileId] ? nodes[n.profileId].name : null;
      var aName = n.actionId && nodes[n.actionId] ? nodes[n.actionId].name : null;
      n.fields.forEach(function (fl) {
        if (fl.key === "profile" && pName) fl.value = pName;
        if (fl.key === "action" && aName) fl.value = aName;
      });
      nodes[n.id] = n;
      steps.push(n.id);
      link(n.id, n.actionId);
      link(n.id, n.profileId);
    });

    // Usage: one aggregate row per action, {action: <uuid>, n, first, last}
    // (POST /api/query/ztpf_device_automation_steps, groupby the action uuid).
    asList(raw.usage).forEach(function (row) {
      var a = nodes[MODULE_IRI.action + row.action];
      if (!a) return;
      a.uses.count += Number(row.n) || 0;
      var f = ts(row.first), l = ts(row.last);
      if (f && (a.uses.first == null || f < a.uses.first)) a.uses.first = f;
      if (l && (a.uses.last == null || l > a.uses.last)) a.uses.last = l;
    });

    // ---- run history -------------------------------------------------------------------------
    // raw.runs: one row per device step, {grp, dev, n, name, st, t, action}, from an aggregate over
    // ztpf_device_automation_steps. A "run" here is one run group on one device.
    //   action  exact: the device step names the action.
    //   profile inferred: nothing on a run or a step names the profile, so a run is attributed to a
    //           profile when the device's step names, in step order, equal that profile's step names.
    //           A run whose steps match no profile (an edited profile, steps added one by one) or match
    //           more than one is not attributed: better missing than wrong.
    var STATUS_ORDER = ["Fail", "Running", "Input Needed", "Queued", "Ready", "Cancel", "Complete"];
    function rollup(statuses) {
      for (var i = 0; i < STATUS_ORDER.length; i++) if (statuses.indexOf(STATUS_ORDER[i]) >= 0) return STATUS_ORDER[i];
      return statuses[0] || "";
    }
    function emptyRuns() { return { list: [], runCount: 0, deviceCount: 0, probableCount: 0, last: null, first: null }; }
    Object.keys(nodes).forEach(function (id) { nodes[id].runs = emptyRuns(); });

    var runMap = {};
    asList(raw.runs).forEach(function (r) {
      if (!r.grp || !r.dev) return;
      var k = r.grp + "\u0001" + r.dev;
      (runMap[k] = runMap[k] || { group: r.grp, device: r.dev, steps: [] }).steps.push(r);
    });
    var profileSig = {};   // signature -> [profile ids]
    var stepsByProfile = {};
    asList(raw.profileSteps).forEach(function (st) {
      var pid = iriOf(st.ztpfAutomationProfiles);
      if (!pid || !nodes[pid]) return;
      (stepsByProfile[pid] = stepsByProfile[pid] || []).push(st);
    });
    Object.keys(stepsByProfile).forEach(function (pid) {
      var sig = stepsByProfile[pid].slice().sort(function (a, b) { return a.stepSequence - b.stepSequence; })
        .map(function (st) { return st.name; }).join("\u0001");
      (profileSig[sig] = profileSig[sig] || []).push(pid);
    });
    // Looser match, tried only for a run whose exact step list matched no profile (typically a profile
    // edited since the run): a profile whose steps are the START of the run's (it lost trailing steps),
    // or a run that is the START of a profile's. At least two steps must agree, and exactly one profile
    // may be the closest fit; otherwise the run stays unattributed. Cached per distinct signature, so
    // hundreds of runs cost a few comparisons.
    var profileNames = {};
    Object.keys(stepsByProfile).forEach(function (pid) {
      profileNames[pid] = stepsByProfile[pid].slice().sort(function (a, b) { return a.stepSequence - b.stepSequence; })
        .map(function (st) { return st.name; });
    });
    var probableCache = {};
    function probableProfile(names, sig) {
      if (probableCache.hasOwnProperty(sig)) return probableCache[sig];
      var best = -1, bestIds = [];
      Object.keys(profileNames).forEach(function (pid) {
        var pn = profileNames[pid], n = Math.min(pn.length, names.length), i = 0;
        while (i < n && pn[i] === names[i]) i++;
        var prefix = i === pn.length || i === names.length;   // one list is the start of the other
        if (!prefix || i < 2) return;
        if (i > best) { best = i; bestIds = [pid]; } else if (i === best) bestIds.push(pid);
      });
      return (probableCache[sig] = bestIds.length === 1 ? bestIds[0] : null);
    }
    function finishRuns(n, list) {
      list.sort(function (a, b) { return (b.time || 0) - (a.time || 0); });
      var devs = {};
      list.forEach(function (r) { devs[r.device] = true; });
      n.runs = {
        list: list, runCount: list.length, deviceCount: Object.keys(devs).length,
        probableCount: list.filter(function (r) { return r.probable; }).length,
        last: list.length ? list[0].time : null,
        first: list.reduce(function (m, r) { return r.time && (m == null || r.time < m) ? r.time : m; }, null),
      };
    }
    var perAction = {}, perProfile = {};
    Object.keys(runMap).forEach(function (k) {
      var run = runMap[k];
      var ordered = run.steps.slice().sort(function (a, b) { return a.n - b.n; });
      function entry(steps) {
        var times = steps.map(function (s) { return ts(s.t); }).filter(Boolean);
        return { device: run.device, group: run.group, status: rollup(steps.map(function (s) { return s.st; })),
                 time: times.length ? Math.max.apply(null, times) : null, steps: steps.length };
      }
      var byAction = {};
      ordered.forEach(function (s) { if (s.action) (byAction[s.action] = byAction[s.action] || []).push(s); });
      Object.keys(byAction).forEach(function (u) {
        var id = MODULE_IRI.action + u;
        if (nodes[id]) (perAction[id] = perAction[id] || []).push(entry(byAction[u]));
      });
      var sig = ordered.map(function (s) { return s.name; }).join("\u0001");
      var hit = profileSig[sig];
      if (hit && hit.length === 1) {
        (perProfile[hit[0]] = perProfile[hit[0]] || []).push(entry(ordered));
      } else if (!hit) {
        var guess = probableProfile(ordered.map(function (s) { return s.name; }), sig);
        if (guess) { var pe = entry(ordered); pe.probable = true; (perProfile[guess] = perProfile[guess] || []).push(pe); }
      }
    });
    Object.keys(perAction).forEach(function (id) { finishRuns(nodes[id], perAction[id]); });
    Object.keys(perProfile).forEach(function (id) { finishRuns(nodes[id], perProfile[id]); });
    var stepIds = {};
    asList(raw.profileSteps).forEach(function (st) { var i = iriOf(st); if (i) stepIds[i] = true; });
    var attributed = 0;
    Object.keys(perProfile).forEach(function (id) { attributed += perProfile[id].length; });
    var probable = 0;
    Object.keys(perProfile).forEach(function (id) { probable += perProfile[id].filter(function (r) { return r.probable; }).length; });
    var runTotals = { runs: Object.keys(runMap).length, attributed: attributed, probable: probable };

    var adj = {};
    Object.keys(nodes).forEach(function (id) { adj[id] = []; });
    edges.forEach(function (e) { adj[e.a].push(e.b); adj[e.b].push(e.a); });

    // Roll usage up to templates and sources through the actions that use them,
    // and count the profiles that carry each action.
    Object.keys(nodes).forEach(function (id) {
      var n = nodes[id];
      if (n.kind === "action") {
        n.profileCount = adj[id].filter(function (o) { return nodes[o].kind === "profile"; }).length;
      } else if (n.kind === "template" || n.kind === "source") {
        // A source reaches actions both directly and through its templates.
        var seen = {};
        var via = adj[id].slice();
        if (n.kind === "source") {
          adj[id].forEach(function (o) {
            if (nodes[o].kind === "template") adj[o].forEach(function (x) { via.push(x); });
          });
        }
        via.forEach(function (o) {
          if (nodes[o].kind !== "action" || seen[o]) return;
          seen[o] = true;
          var u = nodes[o].uses;
          n.uses.count += u.count;
          if (u.first != null && (n.uses.first == null || u.first < n.uses.first)) n.uses.first = u.first;
          if (u.last != null && (n.uses.last == null || u.last > n.uses.last)) n.uses.last = u.last;
        });
        n.actionCount = Object.keys(seen).length;
      }
    });

    // Figures the cards draw: how many records of each kind a card connects to, how busy it is
    // next to the busiest record of its own kind (0..1), and its last runs as a status strip.
    var peak = {};
    Object.keys(nodes).forEach(function (id) {
      var n = nodes[id];
      n.rel = { source: 0, template: 0, action: 0, profile: 0 };
      adj[id].forEach(function (o) { n.rel[nodes[o].kind]++; });
      // A profile whose own runs could not be attributed still has actions that ran: say how often.
      n.actionRuns = { runCount: 0, deviceCount: 0 };
      if (n.kind === "profile") {
        var seenRun = {}, seenDev = {};
        adj[id].forEach(function (o) {
          if (nodes[o].kind !== "action") return;
          nodes[o].runs.list.forEach(function (r) { seenRun[r.group + "\u0001" + r.device] = true; seenDev[r.device] = true; });
        });
        n.actionRuns = { runCount: Object.keys(seenRun).length, deviceCount: Object.keys(seenDev).length };
      }
      n.weight = n.kind === "profile" ? ((n.runs && n.runs.runCount) || 0) : ((n.uses && n.uses.count) || 0);
      peak[n.kind] = Math.max(peak[n.kind] || 0, n.weight);
      n.strip = ((n.runs && n.runs.list) || []).slice(0, STRIP_LEN).reverse()
        .map(function (r) { return { status: r.status, device: r.device, time: r.time }; });
    });
    // Weekly run counts for the trend layout: WEEKS buckets ending at the newest run on the board, so a
    // board whose last activity is months old still shows its shape.
    var newest = 0;
    Object.keys(nodes).forEach(function (id) {
      nodes[id].runs.list.forEach(function (r) { if (r.time && r.time > newest) newest = r.time; });
    });
    Object.keys(nodes).forEach(function (id) {
      var n = nodes[id];
      n.share = peak[n.kind] ? n.weight / peak[n.kind] : 0;
      n.fails = n.strip.filter(function (r) { return r.status === "Fail"; }).length;
      var weeks = [];
      for (var w = 0; w < WEEKS; w++) weeks.push(0);
      n.runs.list.forEach(function (r) {
        if (!r.time || !newest) return;
        var back = Math.floor((newest - r.time) / 604800);
        if (back >= 0 && back < WEEKS) weeks[WEEKS - 1 - back]++;
      });
      n.weekly = weeks;
      n.weeklyPeak = Math.max.apply(null, weeks);
      n.stepNames = (profileNames[id] || []).slice();
    });
    return { nodes: nodes, order: order, edges: edges, adj: adj, runTotals: runTotals, stepIds: stepIds, steps: steps };
  }

  // Focus on one or more records: their whole chains along the pipeline, not just their direct links.
  //   data sources -> templates -> actions -> profiles
  // From the focused record, walk DOWNSTREAM (toward data sources: what it uses) and UPSTREAM
  // (toward profiles: what uses it), each step to a strictly different rank in the same direction,
  // to the end. It never turns sideways or back, so it does not fan out through siblings: focusing
  // a profile shows its actions, their templates and those templates' data sources, but not the
  // other templates that happen to share one of those data sources. Several records focus to the
  // UNION of their chains. Accepts a single id or an array of ids.
  var RANK = { source: 0, template: 1, action: 2, step: 2.5, profile: 3 };
  // One root's chain: downstream (toward data sources) and upstream (toward profiles), each walk
  // to strictly changing rank in its own direction, so it never fans out through siblings.
  function chainOf(model, rootId) {
    var set = {};
    set[rootId] = true;
    [-1, 1].forEach(function (dir) {
      var seen = {}, stack = [rootId];
      seen[rootId] = true;
      while (stack.length) {
        var x = stack.pop();
        model.adj[x].forEach(function (o) {
          if (seen[o]) return;
          var step = RANK[model.nodes[o].kind] - RANK[model.nodes[x].kind];
          if (step * dir <= 0) return;           // wrong direction (or same rank): stop here
          seen[o] = true; set[o] = true; stack.push(o);
        });
      }
    });
    return set;
  }
  // mode "levels" (the click path): the roots are grouped by their column's kind, in the order
  // first clicked. Within one kind the selected chains UNION (multi-select a column with
  // Ctrl/Cmd+click: two profiles show both chains); across kinds the results INTERSECT -- each
  // drill-in narrows the board to what the clicked records share, so focusing a profile and then
  // one of its actions shows the two of them and never the action's other profiles. Default (and
  // single-root) stays the flat UNION of the chains.
  function focusSet(model, id, mode) {
    var roots = asList(id).filter(function (v) { return v && model.nodes[v]; });
    if (!roots.length) return null;
    if (roots.length === 1 || mode !== "levels") {
      var set = {};
      roots.forEach(function (rootId) {
        var c = chainOf(model, rootId);
        Object.keys(c).forEach(function (k) { set[k] = true; });
      });
      return set;
    }
    var byKind = {}, kindOrder = [];
    roots.forEach(function (r) {
      var k = model.nodes[r].kind;
      if (!byKind[k]) { byKind[k] = []; kindOrder.push(k); }
      byKind[k].push(r);
    });
    var out = null;
    kindOrder.forEach(function (k) {
      var u = {};
      byKind[k].forEach(function (r) {
        var c = chainOf(model, r);
        Object.keys(c).forEach(function (x) { u[x] = true; });
      });
      if (out == null) { out = u; return; }
      Object.keys(out).forEach(function (x) { if (!u[x]) delete out[x]; });
    });
    return out || {};
  }

  // Which boxes show. focus (id | array of ids | null), text filter, and which kinds are on.
  function visibleIds(model, opts) {
    opts = opts || {};
    var q = (opts.text || "").trim().toLowerCase();
    var focusRoots = asList(opts.focus).filter(Boolean);
    var focus = focusSet(model, focusRoots, opts.levels ? "levels" : undefined);
    var kinds = opts.kinds || {};
    var out = {};
    Object.keys(model.nodes).forEach(function (id) {
      var n = model.nodes[id];
      if (kinds[n.kind] === false) return;
      if (focus && !focus[id]) return;
      if (q && !(n.name.toLowerCase().indexOf(q) >= 0 ||
                 (n.subtitle || "").toLowerCase().indexOf(q) >= 0 ||
                 n.tags.join(" ").toLowerCase().indexOf(q) >= 0)) {
        // A focused root stays visible even when the text misses it.
        if (focusRoots.indexOf(id) < 0) return;
      }
      out[id] = true;
    });
    return out;
  }

  // Only a record that can be dropped on something is draggable: a data source (onto a template
  // or action) and an action (onto a profile). Templates and profiles have nowhere to go.
  var DRAGGABLE = { source: true, action: true };
  function canDrag(kind) { return !!DRAGGABLE[kind]; }

  // What a drop means. Returns {op, ...} or {error}.
  //   action  -> profile : run the "Add Step from Action" playbook on the profile
  //   source  -> template|action : add the source to that record's relation
  function dropPlan(model, dragId, targetId) {
    var d = model.nodes[dragId], t = model.nodes[targetId];
    if (!d || !t) return { error: "Unknown record." };
    if (dragId === targetId) return { error: "Drop it on a different record." };
    if (d.kind === "action" && t.kind === "profile") {
      return { op: "addStep", action: d, profile: t };
    }
    if (d.kind === "source" && (t.kind === "template" || t.kind === "action")) {
      if (model.adj[dragId].indexOf(targetId) >= 0) {
        return { error: d.name + " is already related to " + t.name + "." };
      }
      return { op: "link", source: d, target: t };
    }
    return { error: "Drag an action onto a profile, or a data source onto a template or action." };
  }

  // ---- recent changes (from the platform audit log) ---------------------------------------------
  // rows: audit records, {operation, entityType, entityUuid, displayName, linkEntityDetails, data,
  //       user, transactionDate (ms), id}. Two kinds of drag leave a trace:
  //   link   a data source linked to / unlinked from a template or action. The audit log writes each
  //          change twice (once per side); only the data-source side is kept.
  //   step   a profile step created (the add-step playbook). Undo deletes it, if it still exists.
  // Only the latest event for a source/target pair can be undone, and only when the board still shows
  // the state that event produced; anything else is marked as already changed.
  var LINK_TARGETS = { ztpf_templates: "template", ztpf_automation_actions: "action" };
  function historyItems(model, rows, limit) {
    var items = [];
    var latest = {};
    asList(rows).forEach(function (r) {
      var when = Math.floor((Number(r.transactionDate) || 0) / 1000);
      if (r.entityType === "ztpf_metadata_sources" && (r.operation === "Link" || r.operation === "Unlink")) {
        var det = r.linkEntityDetails || {};
        var tkind = LINK_TARGETS[det.type];
        if (!tkind || !det.iri) return;
        var sid = "/api/3/ztpf_metadata_sources/" + r.entityUuid;
        var it = { type: "link", key: r.id, time: when, user: r.user || "", op: r.operation,
                   source: { id: sid, name: r.displayName || "" },
                   target: { id: det.iri, kind: tkind, name: det.displayName || "" },
                   undo: null, note: "" };
        items.push(it);
        var pk = sid + "|" + det.iri;
        if (!latest[pk] || it.time > latest[pk].time || (it.time === latest[pk].time && it.key > latest[pk].key)) latest[pk] = it;
      } else if (r.entityType === "ztpf_automation_profile_steps" && r.operation === "Create") {
        var d = r.data || {};
        var iri = d["@id"] || ("/api/3/ztpf_automation_profile_steps/" + r.entityUuid);
        var exists = !!(model && model.stepIds && model.stepIds[iri]);
        items.push({ type: "step", key: r.id, time: when, user: r.user || "", op: "Create",
                     step: { id: iri, name: d.Name || "", number: d["Step Number"], action: d["Automation Action"] || "",
                             profile: d["Automation Profile"] || "" },
                     undo: exists ? "delete" : null, note: exists ? "" : "Step no longer exists" });
      }
    });
    items.forEach(function (it) {
      if (it.type !== "link") return;
      var s = model && model.nodes[it.source.id], t = model && model.nodes[it.target.id];
      if (!s || !t) { it.note = "A record was deleted"; return; }
      if (latest[it.source.id + "|" + it.target.id] !== it) { it.note = "Changed again since"; return; }
      var linked = model.adj[it.source.id].indexOf(it.target.id) >= 0;
      if (it.op === "Link" && linked) it.undo = "unlink";
      else if (it.op === "Unlink" && !linked) it.undo = "relink";
      else it.note = "Changed since";
    });
    items.sort(function (a, b) { return b.time - a.time || String(b.key).localeCompare(String(a.key)); });
    return limit ? items.slice(0, limit) : items;
  }

  var STRIP_LEN = 14;
  var WEEKS = 12;
  var FRESH_DAYS = 30, WARM_DAYS = 120;   // Active/Quiet/Stale cut-offs; the Info panel prints these same numbers

  // "today", "3 days ago", "5 months ago": how long since a record was last used.
  function ago(sec, nowMs) {
    if (!sec) return "never used";
    var days = Math.floor(((nowMs == null ? Date.now() : nowMs) / 1000 - sec) / 86400);
    if (days < 1) return "today";
    if (days === 1) return "yesterday";
    if (days < 60) return days + " days ago";
    if (days < 730) return Math.round(days / 30.4) + " months ago";
    return Math.round(days / 365) + " years ago";
  }
  // fresh <= 30 days, warm <= 120, cold beyond, none = never
  function freshness(sec, nowMs) {
    if (!sec) return "none";
    var days = ((nowMs == null ? Date.now() : nowMs) / 1000 - sec) / 86400;
    return days <= FRESH_DAYS ? "fresh" : days <= WARM_DAYS ? "warm" : "cold";
  }

  function formatTime(sec) {
    if (!sec) return "never";
    var d = new Date(sec * 1000);
    var p = function (n) { return n < 10 ? "0" + n : "" + n; };
    return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate()) + " " + p(d.getHours()) + ":" + p(d.getMinutes());
  }

  return {
    MODULES: MODULES, KINDS: KINDS, KIND_LABEL: KIND_LABEL,
    canDrag: canDrag, historyItems: historyItems,
    build: build, focusSet: focusSet, visibleIds: visibleIds,
    dropPlan: dropPlan, formatTime: formatTime, ago: ago, freshness: freshness, FRESH_DAYS: FRESH_DAYS, WARM_DAYS: WARM_DAYS, STRIP_LEN: STRIP_LEN, WEEKS: WEEKS, iriOf: iriOf, toSeconds: ts,
    fieldsFor: function (kind, rec) { return BUILDERS[kind](rec || {}).fields; },
  };
});
