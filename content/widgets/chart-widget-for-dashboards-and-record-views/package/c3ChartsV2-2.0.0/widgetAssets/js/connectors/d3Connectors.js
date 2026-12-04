/* Copyright start
  MIT License
  Copyright (c) 2025 Fortinet Inc
  Copyright end */
/**
 * d3-engine connectors. Each renders directly into an SVG inside the
 * provided container element. Reuses the d3 build that c3 already loads
 * (window.d3) -- no extra script tag needed.
 *
 * Two flagship charts:
 *   - MITRE ATT&CK heatmap: alerts grouped by tactic × technique. SOC
 *     industry-standard viz. Auto-config: just point at `alerts`.
 *   - Calendar heatmap: GitHub-style 365-day grid of any module's date
 *     field. Reveals weekly cycles and ramp events at a glance.
 *
 * Both connectors expect the view controller to fetch their specialized
 * shape and pass it to render() -- see view.controller.js helpers
 * loadMitreData() and loadCalendarData().
 */
(function (root) {
  // Resolve d3 lazily -- c3.min.js bundles d3 onto window.d3 but it loads
  // from a CDN at view.html render time, which can race past this IIFE.
  // Capturing into a closure-local `var d3 = root.d3` here would freeze
  // the (still-undefined) value; resolving each call honors late loads.
  var d3 = new Proxy({}, { get: function (_, prop) {
    var live = root.d3;
    return live ? live[prop] : undefined;
  }});
  // Install the registry synchronously if missing -- the dev harness can
  // load this file before connectors/index.js. See the same comment in
  // c3Connectors.js.
  if (!root.c3chartsConnectors) {
    var _r = []; var _byId = {};
    root.c3chartsConnectors = {
      register: function (c) { if (!c || !c.id || _byId[c.id]) return; _r.push(c); _byId[c.id] = c; },
      get: function (id) { return _byId[id] || null; },
      list: function () { return _r.slice(); },
      ids: function () { return _r.map(function (c) { return c.id; }); },
    };
  }
  var registry = root.c3chartsConnectors;

  // Container teardown -- DOM-safe (no innerHTML) so the harness's CSP /
  // sanitizer hooks stay happy.
  function clearContainer(container) {
    while (container && container.firstChild) {
      container.removeChild(container.firstChild);
    }
  }

  // ===================================================================
  // MITRE ATT&CK Heatmap
  // ===================================================================
  // Canonical kill-chain order -- render columns left-to-right in this
  // sequence so the chart reads as Initial Access → Impact.
  var MITRE_TACTICS = [
    'Reconnaissance', 'Resource Development', 'Initial Access', 'Execution',
    'Persistence', 'Privilege Escalation', 'Defense Evasion', 'Credential Access',
    'Discovery', 'Lateral Movement', 'Collection', 'Command and Control',
    'Exfiltration', 'Impact',
  ];

  function renderMitreHeatmap(el, rows, config) {
    var container = typeof el === 'string' ? document.querySelector(el) : el;
    if (!container) return { destroy: function () {} };
    clearContainer(container);

    // rows: [{ tactic, technique, count }]
    // Build matrix indexed by tactic → list of {technique, count}
    var byTactic = {};
    (rows || []).forEach(function (r) {
      var t = r.tactic || 'Unassigned';
      if (!byTactic[t]) byTactic[t] = [];
      byTactic[t].push({ technique: r.technique || '(none)', count: Number(r.count) || 0 });
    });

    var tactics = MITRE_TACTICS.filter(function (t) { return byTactic[t]; });
    // Append any non-canonical tactics at the end (ATT&CK gets new ones).
    Object.keys(byTactic).forEach(function (t) {
      if (tactics.indexOf(t) === -1) tactics.push(t);
    });

    var maxCount = d3.max(rows || [], function (r) { return Number(r.count) || 0; }) || 1;
    var color = d3.scaleSequential(d3.interpolateOrRd).domain([0, maxCount]);

    var width = container.clientWidth || 800;
    var colWidth = Math.max(80, Math.floor(width / Math.max(tactics.length, 1)));
    var cellHeight = 28;
    var headerHeight = 60;
    var maxTechniques = d3.max(tactics, function (t) { return byTactic[t].length; }) || 1;
    var height = headerHeight + (maxTechniques * cellHeight) + 20;

    var svg = d3.select(container).append('svg')
      .attr('width', tactics.length * colWidth)
      .attr('height', height)
      .style('font-family', 'inherit')
      .style('font-size', '11px');

    // Tactic headers
    svg.selectAll('text.tactic')
      .data(tactics)
      .enter().append('text')
      .attr('class', 'tactic')
      .attr('x', function (_, i) { return i * colWidth + colWidth / 2; })
      .attr('y', 18)
      .attr('text-anchor', 'middle')
      .style('font-weight', '600')
      .style('fill', 'currentColor')
      .each(function (d) {
        // Wrap long tactic names onto two lines.
        var parts = d.split(' ');
        var node = d3.select(this);
        if (parts.length === 1 || d.length <= 14) {
          node.text(d);
        } else {
          var mid = Math.ceil(parts.length / 2);
          node.append('tspan').text(parts.slice(0, mid).join(' '));
          node.append('tspan')
            .attr('x', node.attr('x'))
            .attr('dy', '1.2em')
            .text(parts.slice(mid).join(' '));
        }
      });

    // Technique cells
    tactics.forEach(function (tactic, ci) {
      var techniques = byTactic[tactic].slice().sort(function (a, b) { return b.count - a.count; });
      var g = svg.append('g').attr('transform', 'translate(' + (ci * colWidth) + ',' + headerHeight + ')');
      var cells = g.selectAll('g.cell').data(techniques).enter().append('g')
        .attr('class', 'cell')
        .attr('transform', function (_, i) { return 'translate(0,' + (i * cellHeight) + ')'; });

      cells.append('rect')
        .attr('width', colWidth - 2)
        .attr('height', cellHeight - 2)
        .attr('rx', 3)
        .attr('fill', function (d) { return color(d.count); })
        .attr('stroke', 'rgba(0,0,0,0.1)')
        .append('title')
        .text(function (d) { return tactic + ' / ' + d.technique + ': ' + d.count + ' alerts'; });

      cells.append('text')
        .attr('x', colWidth / 2)
        .attr('y', cellHeight / 2 + 1)
        .attr('text-anchor', 'middle')
        .attr('dominant-baseline', 'middle')
        .style('fill', function (d) { return d.count > maxCount * 0.5 ? '#fff' : '#222'; })
        .style('font-size', '10px')
        .style('pointer-events', 'none')
        .text(function (d) {
          var label = d.technique.length > 16 ? d.technique.slice(0, 14) + '…' : d.technique;
          return label + ' (' + d.count + ')';
        });
    });

    return {
      destroy: function () { clearContainer(container); },
    };
  }

  function mitreDemoFixture() {
    return [
      { tactic: 'Initial Access',     technique: 'Phishing',                count: 47 },
      { tactic: 'Initial Access',     technique: 'Valid Accounts',          count: 22 },
      { tactic: 'Initial Access',     technique: 'External Remote Services', count: 8 },
      { tactic: 'Execution',          technique: 'PowerShell',              count: 31 },
      { tactic: 'Execution',          technique: 'Windows Cmd Shell',       count: 14 },
      { tactic: 'Persistence',        technique: 'Scheduled Task',          count: 19 },
      { tactic: 'Persistence',        technique: 'Registry Run Keys',       count: 11 },
      { tactic: 'Privilege Escalation', technique: 'Token Impersonation',   count: 7 },
      { tactic: 'Defense Evasion',    technique: 'Obfuscated Files',        count: 24 },
      { tactic: 'Defense Evasion',    technique: 'Disable Security Tools',  count: 9 },
      { tactic: 'Credential Access',  technique: 'OS Credential Dumping',   count: 12 },
      { tactic: 'Credential Access',  technique: 'Brute Force',             count: 38 },
      { tactic: 'Discovery',          technique: 'Network Service Scanning', count: 16 },
      { tactic: 'Discovery',          technique: 'System Information',      count: 21 },
      { tactic: 'Lateral Movement',   technique: 'Remote Services',         count: 13 },
      { tactic: 'Collection',         technique: 'Data from Local System',  count: 5 },
      { tactic: 'Command and Control', technique: 'Web Protocols',          count: 28 },
      { tactic: 'Command and Control', technique: 'Encrypted Channel',      count: 11 },
      { tactic: 'Exfiltration',       technique: 'Exfiltration Over C2',    count: 6 },
      { tactic: 'Impact',             technique: 'Data Encrypted for Impact', count: 3 },
    ];
  }

  // ---- MITRE live loader -----------------------------------------------
  // Pivots the query onto the `alerts` module (or any user-chosen
  // relatedModule) and groups by the m2m relation `mitre_techniques.name`
  // and `mitre_techniques.tactics.name`. Two practical wins over the
  // earlier "aggregate on mitre_techniques" approach:
  //   1. Chart-level customFilters apply to the alerts being counted --
  //      e.g. `severity=Critical` narrows the heatmap as expected.
  //   2. The unit of count is "alerts" instead of "techniques", which is
  //      what the user actually wants to read off the chart.
  // Cost: an alert linked to N techniques is counted N times in total
  // across the matrix -- fine for a coverage overview (the count
  // represents "alerts touching this technique"), would need __ignoreFields
  // de-dup for a strict per-alert tally.
  function loadMitreData(config, services) {
    var $http = services.$http;
    var API = services.API;
    var module = config.relatedModule || 'alerts';

    // Borrow the chart's filter list as-is. chartQuery normally drops empty
    // rows, but the heatmap doesn't go through chartQuery -- apply the same
    // cleanup inline so half-edited filter rows don't poison the request.
    var rawFilters = (config.customFilters && config.customFilters.filters) || [];
    var filters = rawFilters.filter(function (f) {
      return f && f.field && f.operator;
    });

    return $http.post(API.QUERY + module + '?$limit=500', {
      logic: 'AND',
      filters: filters,
      aggregates: [
        { operator: 'groupby', field: 'mitre_techniques.name',         alias: 'technique' },
        { operator: 'groupby', field: 'mitre_techniques.tactics.name', alias: 'tactic' },
        { operator: 'count',   field: '*', alias: 'count' },
      ],
    }).then(function (resp) {
      var rows = (resp.data && resp.data['hydra:member']) || [];
      // Drop rows with no technique linkage (alerts that aren't tagged
      // with any MITRE technique would otherwise show up as "(unnamed)").
      return rows
        .filter(function (r) { return r && r.technique && Number(r.count) > 0; })
        .map(function (r) {
          return {
            tactic: r.tactic || 'Unassigned',
            technique: r.technique,
            count: Number(r.count) || 0,
          };
        });
    });
  }

  registry.register({
    id: 'mitre-heatmap',
    name: 'MITRE ATT&CK Heatmap',
    engine: 'd3',
    class: 'mitreheatmap',
    needs: ['title', 'relatedModule', 'customFilters'],
    defaults: { relatedModule: 'alerts' },
    render: renderMitreHeatmap,
    loadData: loadMitreData,
    demoFixture: mitreDemoFixture,
  });

  // ===================================================================
  // Calendar Heatmap (GitHub-contribution style, 365 days)
  // ===================================================================
  function renderCalendarHeatmap(el, rows, config) {
    var container = typeof el === 'string' ? document.querySelector(el) : el;
    if (!container) return { destroy: function () {} };
    clearContainer(container);

    // Truncation banner -- set by loadCalendarData when the year's record
    // count exceeded CALENDAR_MAX_RECORDS so the user knows the chart
    // doesn't reflect the full dataset.
    if (rows && rows.__truncated) {
      var banner = document.createElement('div');
      banner.style.cssText = 'padding:6px 10px;margin-bottom:8px;background:rgba(255,193,7,0.15);border:1px solid rgba(255,193,7,0.4);border-radius:4px;font-size:12px;';
      banner.textContent = 'Showing ' + rows.__totalCollected + ' most-recent records. Older records over the 365-day window were truncated; tighten the filter to see a complete picture.';
      container.appendChild(banner);
    }

    // rows: [{ date: 'YYYY-MM-DD', count: N }]. Bucket to date-string keys
    // for quick lookup.
    var byDate = {};
    (rows || []).forEach(function (r) {
      if (!r || !r.date) return;
      byDate[r.date] = (byDate[r.date] || 0) + (Number(r.count) || 0);
    });

    var today = new Date();
    var start = new Date(today.getTime());
    start.setDate(start.getDate() - 364);
    // Snap start to the prior Sunday so columns align cleanly.
    start.setDate(start.getDate() - start.getDay());

    var days = [];
    for (var d = new Date(start); d <= today; d.setDate(d.getDate() + 1)) {
      var dt = new Date(d);
      var key = dt.toISOString().slice(0, 10);
      days.push({ date: new Date(dt), key: key, count: byDate[key] || 0 });
    }

    var maxCount = d3.max(days, function (x) { return x.count; }) || 1;
    var color = d3.scaleSequential(d3.interpolateGreens).domain([0, maxCount]);

    var cellSize = 12;
    var cellGap = 2;
    var weeks = Math.ceil(days.length / 7);
    var width = weeks * (cellSize + cellGap) + 40;
    var height = 7 * (cellSize + cellGap) + 30;

    var svg = d3.select(container).append('svg')
      .attr('width', width)
      .attr('height', height)
      .style('font-family', 'inherit')
      .style('font-size', '10px');

    // Day-of-week labels (Sun, Tue, Thu, Sat -- every other for room)
    ['Sun', '', 'Tue', '', 'Thu', '', 'Sat'].forEach(function (label, i) {
      if (!label) return;
      svg.append('text')
        .attr('x', 2)
        .attr('y', i * (cellSize + cellGap) + cellSize)
        .style('fill', 'currentColor')
        .text(label);
    });

    // Cells
    var g = svg.append('g').attr('transform', 'translate(34,4)');
    g.selectAll('rect').data(days).enter().append('rect')
      .attr('x', function (_, i) { return Math.floor(i / 7) * (cellSize + cellGap); })
      .attr('y', function (_, i) { return (i % 7) * (cellSize + cellGap); })
      .attr('width', cellSize)
      .attr('height', cellSize)
      .attr('rx', 2)
      .attr('fill', function (x) { return x.count === 0 ? 'rgba(127,127,127,0.18)' : color(x.count); })
      .append('title')
      .text(function (x) { return x.key + ': ' + x.count + ' record' + (x.count === 1 ? '' : 's'); });

    // Month labels along the top
    var monthLabels = [];
    days.forEach(function (x, i) {
      if (x.date.getDate() === 1 || i === 0) {
        monthLabels.push({ x: Math.floor(i / 7) * (cellSize + cellGap) + 34, label: x.date.toLocaleString('default', { month: 'short' }) });
      }
    });
    svg.selectAll('text.month').data(monthLabels).enter().append('text')
      .attr('class', 'month')
      .attr('x', function (m) { return m.x; })
      .attr('y', height - 6)
      .style('fill', 'currentColor')
      .text(function (m) { return m.label; });

    return {
      destroy: function () { clearContainer(container); },
    };
  }

  function calendarDemoFixture() {
    // Generate a year of synthetic alert volume -- Mon-Wed heavy, weekend
    // light, with a couple of incident spikes for visual interest.
    var rows = [];
    var today = new Date();
    var spikeDays = [37, 119, 201, 290, 348].map(function (off) {
      var d = new Date(today.getTime()); d.setDate(d.getDate() - off);
      return d.toISOString().slice(0, 10);
    });
    for (var i = 0; i < 365; i++) {
      var d = new Date(today.getTime()); d.setDate(d.getDate() - i);
      var dow = d.getDay();
      var base = dow === 0 || dow === 6 ? 4 : (dow >= 1 && dow <= 3 ? 18 : 12);
      var key = d.toISOString().slice(0, 10);
      var jitter = Math.floor(Math.random() * 8);
      var spike = spikeDays.indexOf(key) !== -1 ? Math.floor(Math.random() * 60) + 30 : 0;
      rows.push({ date: key, count: Math.max(0, base + jitter + spike) });
    }
    return rows;
  }

  // ---- Calendar live loader --------------------------------------------
  // SOAR's `groupby` with an `interval: "day"` parameter is silently
  // ignored -- server-side date bucketing isn't supported. So pull raw
  // records narrowed to the dateField over the last year, project just
  // that field with __selectFields (verified honored -- returns ~5 keys
  // per record vs the ~105 a full payload carries), and bucket client-side
  // to YYYY-MM-DD counts.
  //
  // Pagination: SOAR caps response size at ~$limit=1000 reliably; loop
  // pages until empty or a hard safety cap. Truncation banner is set on
  // the result so the renderer can warn the user when their dataset
  // exceeds CALENDAR_MAX_RECORDS.
  var CALENDAR_PAGE_SIZE = 1000;
  var CALENDAR_MAX_RECORDS = 50000; // 50k records over 365 days = 137/day avg.
  function loadCalendarData(config, services) {
    var $http = services.$http;
    var API = services.API;
    var module = config.relatedModule || 'alerts';
    var field = config.dateField || 'createDate';
    var sinceMs = Date.now() - 365 * 24 * 3600 * 1000;
    var since = new Date(sinceMs).toISOString();

    var byDate = {};
    var totalCollected = 0;
    var truncated = false;

    function bucket(records) {
      records.forEach(function (rec) {
        var v = rec && rec[field];
        if (v == null) return;
        // SOAR datetime fields come back as floating epoch seconds (e.g.
        // 1761328098.936) or as ISO strings depending on the field. Handle
        // both -- coerce to a Date, then key on YYYY-MM-DD UTC slice.
        var d = (typeof v === 'number') ? new Date(v * 1000) : new Date(v);
        if (isNaN(d.getTime())) return;
        var key = d.toISOString().slice(0, 10);
        byDate[key] = (byDate[key] || 0) + 1;
      });
    }

    function fetchPage(page) {
      return $http.post(
        API.QUERY + module + '?$limit=' + CALENDAR_PAGE_SIZE + '&$page=' + page,
        {
          logic: 'AND',
          filters: [
            { field: field, operator: 'gte', type: 'primitive', value: since },
          ],
          sort: [{ field: field, direction: 'DESC' }],
          __selectFields: [field],
        }
      ).then(function (resp) {
        var records = (resp.data && resp.data['hydra:member']) || [];
        bucket(records);
        totalCollected += records.length;
        var more = records.length === CALENDAR_PAGE_SIZE && totalCollected < CALENDAR_MAX_RECORDS;
        if (records.length === CALENDAR_PAGE_SIZE && totalCollected >= CALENDAR_MAX_RECORDS) {
          truncated = true;
        }
        return more ? fetchPage(page + 1) : null;
      });
    }

    return fetchPage(1).then(function () {
      var rows = Object.keys(byDate).map(function (k) {
        return { date: k, count: byDate[k] };
      });
      // Decorate the array with a non-enumerable truncation flag -- the
      // renderer reads it and surfaces a banner without us having to
      // change the row shape.
      Object.defineProperty(rows, '__truncated', { value: truncated });
      Object.defineProperty(rows, '__totalCollected', { value: totalCollected });
      return rows;
    });
  }

  registry.register({
    id: 'calendar-heatmap',
    name: 'Calendar Heatmap (365 days)',
    engine: 'd3',
    class: 'calendarheatmap',
    needs: ['title', 'relatedModule', 'dateField', 'customFilters'],
    defaults: { relatedModule: 'alerts', dateField: 'createDate' },
    render: renderCalendarHeatmap,
    loadData: loadCalendarData,
    demoFixture: calendarDemoFixture,
  });
})(typeof self !== "undefined" ? self : this);
