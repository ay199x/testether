/* The latency lab (#/latency): stored runs of every scenario on both cores, the table and the
   plots, one packet's journey through the modules, quick runs from the page, and runs of your
   own (LAT lines from a testbench or from the board). Plain JavaScript. */
(function (root) {
  'use strict';

  var $ = function (sel, r) { return (r || document).querySelector(sel); };
  var CORES = { baseline: 'Stage 10 core (store and forward)', fast: 'Stage 11 core (cut-through)' };
  var STATS = [['least', 'least'], ['mean', 'mean'], ['std', 'std dev'], ['p50', 'p50'], ['p90', 'p90'], ['p99', 'p99'],
    ['p99.9', 'p99.9'], ['p99.99', 'p99.99'], ['greatest', 'greatest'], ['spread', 'spread']];
  var PICKS = [['median', 'median'], ['p90', 'p90'], ['p99', 'p99'], ['p99.9', 'p99.9'], ['p99.99', 'p99.99'], ['slowest', 'slowest']];

  function ns(v) { return v == null ? '' : (Math.abs(v) >= 1000 ? v.toFixed(1) : v.toFixed(2)); }
  function cssVar(name, fallback) {
    var v = getComputedStyle(document.body).getPropertyValue(name);
    return (v && v.trim()) || fallback;
  }
  function colorA() { return cssVar('--lat-a', '#008cba'); }
  function colorB() { return cssVar('--lat-b', '#e07000'); }
  function clocks(v) { return v == null ? '' : (v / 8).toFixed(Math.abs(v / 8) >= 100 ? 0 : 2); }

  function page(app) {
    var esc = app.esc;
    var L = { index: null, a: null, b: null, packet: null, journey: null, log: false, job: null };
    app.setPage('<div class="single core-page lab-page"><div class="doc"><h1>Latency lab</h1>' +
      '<p>How long a core takes to answer one UDP datagram, measured in simulation at the FPGA\'s pins. Every number on ' +
      'this page comes from a stored run that names its scenario, its simulator, its seed and its number of packets; ' +
      '<a href="#/latency" data-goto-sec="how">How this is measured</a> is at the bottom of the page.</p>' +
      '<div class="box box-plain lab-controls"><p class="lat-pick">' +
      '<label>Scenario <select id="lab-scn"></select></label> <label>Variant <select id="lab-var"></select></label> ' +
      '<label>Core <select id="lab-core"><option value="baseline">' + esc(CORES.baseline) + '</option><option value="fast">' +
      esc(CORES.fast) + '</option></select></label> <label>Run <select id="lab-run"></select></label> ' +
      '<label>Lay over <select id="lab-over"><option value="">nothing</option>' +
      '<option value="other">the other core</option></select></label></p><p class="lat-pick">' +
      '<label>Delay <select id="lab-delay"><option value="ff">first in to first out</option><option value="lf">last in to first out' +
      '</option><option value="ll">last in to last out</option></select></label> <label>Frames <select id="lab-size">' +
      '<option value="">all sizes</option></select></label></p><p class="lab-about" id="lab-about"></p>' +
      '<p class="lab-runline" id="lab-runline"></p></div>' +
      '<div class="box box-plain"><h3>The numbers</h3><div id="lab-table"></div><p class="lab-why" id="lab-why"></p></div>' +
      '<div class="box box-plain lat-chart"><h3>Histogram</h3><p class="lat-pick"><label><input type="checkbox" id="lab-log"> a ' +
      'logarithmic count</label> <span class="quiet-note" id="lab-bins"></span></p><canvas id="lab-hist" aria-label="Histogram of the delays"></canvas>' +
      '<h3>Percentile curve</h3><p class="quiet-note">Delay against percentile on an axis of nines: 50, 90, 99, 99.9, ... A tail ' +
      'shows as the curve rising at the right.</p><canvas id="lab-pct" aria-label="Percentile curve"></canvas>' +
      '<h3>Delay against packet number</h3><p class="quiet-note">Each column of pixels spans the least and greatest delay of its ' +
      'packets: ramps and bursts show here. Click a packet to see where its time went.</p><canvas id="lab-time" aria-label="Delay against packet number"></canvas>' +
      '<div id="lab-sweep-box"><h3>Delay against frame size (the Alone sweep)</h3><canvas id="lab-sweep" aria-label="Delay against frame size"></canvas>' +
      '<p id="lab-sweep-note"></p></div></div>' +
      '<div class="box box-plain" id="lab-where"><h3>Where the time goes</h3><p class="quiet-note">The picks rank the ' +
      'packets of the frame size chosen above (all sizes: every packet).</p><p>Pick a packet: ' +
      PICKS.map(function (p) { return '<button type="button" class="small-btn" data-pick="' + p[0] + '">' + p[1] + '</button>'; }).join(' ') +
      ' <label>number <input type="number" id="lab-num" min="1" style="width:7em"></label> <button type="button" class="small-btn" id="lab-num-go">Show</button></p>' +
      '<p class="lat-pick"><label>Compare with <select id="lab-against"><option value="alone">the same size sent alone</option>' +
      '<option value="median">the median packet of this run</option></select></label> <span class="quiet-note" id="lab-against-note">' +
      'Sent alone: where does this traffic cost time at all? The median packet: why was this packet slower than usual?</span></p>' +
      '<p class="lab-sentence" id="lab-sentence"></p><p><button type="button" class="small-btn" id="lab-walk" hidden>Open in the packet walk</button> ' +
      '<span class="quiet-note">plays this packet byte by byte through the modules, from the last instant before it at which the core was empty</span></p>' +
      '<div id="lab-journey" class="lab-journey"></div><div id="lab-modules"></div>' +
      '<p class="quiet-note" id="lab-tail"></p><details><summary>The 20 slowest packets</summary><div id="lab-slowest"></div></details></div>' +
      '<div class="box box-code"><h3>A quick run</h3><p>Runs the chosen scenario and variant for about two minutes on ' +
      esc(app.simName()) + ', with the link monitor, on the chosen core: the reference, or your accepted designs where you have ' +
      'them. Percentiles it has too few packets for are left out. The stored runs above are full runs from the command line: ' +
      '<code>python etherbits.py latency --scenario all --which both --full</code>.</p>' +
      '<p><label><input type="checkbox" id="lab-mine"> my accepted designs</label> <button type="button" class="go" id="lab-quick">Run it</button> ' +
      '<button type="button" class="small-btn quiet" id="lab-quick-stop" hidden>Stop</button> <span class="busy" id="lab-quick-busy" role="status" aria-live="polite"></span></p></div>' +
      '<details class="box box-plain lab-fold" id="lab-how"><summary><h3>How this is measured</h3></summary><div id="lab-how-body"></div></details>' +
      '<details class="box box-plain lab-fold"><summary><h3>The two cores, and which number to quote</h3></summary>' + coresText(esc) + '</details>' +
      '<div class="box box-plain"><h3>Runs of your own</h3><p>LAT lines from your own testbench (' + esc(pnum(app, '06-latency-sim')) +
      ' prints them) or from the board. Each line reads <code>LAT &lt;id&gt; &lt;bytes&gt; &lt;in_ps&gt; &lt;out_ps&gt;</code>: first in to first out only.</p>' +
      '<div id="lat-runs"><p>Loading...</p></div><p><label>Name <input type="text" id="lat-name" value="board"></label></p>' +
      '<textarea id="lat-text" rows="4" aria-label="LAT lines"></textarea><p><button type="button" class="small-btn" id="lat-save">Keep these lines</button> ' +
      '<span class="busy" id="lat-saved"></span></p></div>' +
      '</div></div>', 'Latency lab');

    function sel(id) { return $('#' + id); }

    function scenario() { return L.index.scenarios.filter(function (s) { return s.name === sel('lab-scn').value; })[0]; }
    function variant() {
      var s = scenario();
      return s.variants.filter(function (v) { return String(v.key) === sel('lab-var').value; })[0] || s.variants[0];
    }

    function fillVariants() {
      var s = scenario();
      sel('lab-var').innerHTML = s.variants.map(function (v) {
        return '<option value="' + esc(String(v.key)) + '">' + esc(v.label || s.title) + '</option>';
      }).join('');
      var keep = app.stored('eb-lab-var-' + s.name, '');
      if (s.variants.some(function (v) { return String(v.key) === keep; })) sel('lab-var').value = keep;
      sel('lab-about').textContent = s.about;
    }

    // the runs there are of this variant on a core: the stored full run first, then this machine's
    function runsFor(core) {
      var v = variant();
      return (v && v.runs[core]) || [];
    }

    function fillRuns() {
      var rs = runsFor(sel('lab-core').value);
      var keep = sel('lab-run').value;
      sel('lab-run').innerHTML = rs.length ? rs.map(function (r) {
        return '<option value="' + esc(r.name) + '">' + esc(r.label) + '</option>';
      }).join('') : '<option value="">none yet</option>';
      if (rs.some(function (r) { return r.name === keep; })) sel('lab-run').value = keep;
    }

    function fillOver() {
      var keep = sel('lab-over').value;
      sel('lab-over').innerHTML = '<option value="">nothing</option><option value="other">the other core</option>' +
        (L.index.own || []).map(function (r) {
          return '<option value="own:' + esc(r.name) + '">your run ' + esc(r.name) + ' (' + r.count + ')</option>';
        }).join('');
      if (Array.prototype.some.call(sel('lab-over').options, function (o) { return o.value === keep; })) sel('lab-over').value = keep;
    }

    function load() {
      var core = sel('lab-core').value;
      var delay = sel('lab-delay').value;
      fillRuns();
      var a = sel('lab-run').value;
      var other = core === 'baseline' ? 'fast' : 'baseline';
      var over = sel('lab-over').value;
      app.store('eb-lab-scn', sel('lab-scn').value);
      app.store('eb-lab-var-' + scenario().name, sel('lab-var').value);
      app.store('eb-lab-core', core);
      if (L.journey) L.journey.setCore(core);
      var get = function (name) {
        if (!name) return Promise.resolve(null);
        return app.get('/api/lab/run?name=' + encodeURIComponent(name) + '&delay=' + delay);
      };
      var getB;
      if (over === 'other') getB = get((runsFor(other)[0] || {}).name);
      else if (over.indexOf('own:') === 0) {
        getB = delay === 'ff' ? app.get('/api/latency/run?name=' + encodeURIComponent(over.slice(4))) : Promise.resolve({ ownSkipped: true });
      } else getB = Promise.resolve(null);
      var seq = L.loadSeq = (L.loadSeq || 0) + 1;
      return Promise.all([get(a), getB]).then(function (rs) {
        if (seq !== L.loadSeq) return;
        L.a = rs[0];
        L.b = rs[1] && !rs[1].ownSkipped ? rs[1] : null;
        L.ownSkipped = !!(rs[1] && rs[1].ownSkipped);
        if (!L.a) {
          sel('lab-runline').textContent = 'No run of this scenario on the ' + CORES[core] + ' yet. A quick run below makes one.';
          ['lab-table', 'lab-why', 'lab-sentence', 'lab-modules', 'lab-tail', 'lab-slowest'].forEach(function (id) { sel(id).innerHTML = ''; });
          return;
        }
        var sizes = L.a.sizes;
        var keep = sel('lab-size').value;
        sel('lab-size').innerHTML = '<option value="">all sizes</option>' + (sizes.length > 1 ? sizes.map(function (z) {
          return '<option value="' + z + '">' + z + ' bytes</option>';
        }).join('') : '');
        if (sizes.indexOf(Number(keep)) >= 0) sel('lab-size').value = keep;
        draw();
        why();
        pick('median');
      }).catch(function (e) { sel('lab-runline').textContent = e.message; });
    }

    function runLine(v) {
      var r = v.run;
      var c = r.counts || {};
      if (v.own) {
        return 'Your run ' + esc(r.name) + ': ' + c.sent + ' packets' + (r.source ? ', from ' + esc(r.source) : '') +
          (r.when ? ', kept ' + esc(r.when) : '') + '. LAT lines carry first in to first out only; where they come from the board, ' +
          'they include whatever the board\'s stopwatch includes (docs/BRINGUP.md).';
      }
      return esc(r.name) + ': ' + c.sent + ' datagrams sent, ' + c.answered + ' answered, ' + c.lost + ' lost' +
        (c.duplicated ? ', ' + c.duplicated + ' duplicated' : '') + '. ' + esc(r.design === 'yours' ? 'Your designs' : 'The reference designs') +
        ' on ' + esc(r.sim_label || r.sim) + ', seed ' + r.seed + ', receive clock ' + (r.clock.rx_ppm > 0 ? '+' : '') + r.clock.rx_ppm +
        ' ppm (period ' + (r.clock.period_fs / 1e6).toFixed(6) + ' ns), offered load ' + Math.round(100 * r.offered_load) + '%; ' +
        'simulated ' + (r.end_fs / 1e12).toFixed(3) + ' ms in ' + Math.round(r.wall_s / 60) + ' min' + (r.full ? '' : ' (a quick run)') + '.' +
        (c.lost ? ' <b>' + c.lost + ' packets were lost: the numbers below are of the answered ones.</b>' : '') +
        ((r.missing_links || []).length ? ' Links of the map not found in your core: ' + esc(r.missing_links.join(', ')) +
          '. The time of each is counted with the module after it.' : '');
    }

    function values(v) {
      var size = Number(sel('lab-size').value || 0);
      return v.values.filter(function (x, i) { return x != null && (!size || v.bytes[i] === size); });
    }

    function tableHtml() {
      var size = Number(sel('lab-size').value || 0);
      var rows = [];
      [[L.a, colorA()], [L.b, colorB()]].forEach(function (pair) {
        var v = pair[0];
        if (!v) return;
        v.tables.forEach(function (t) {
          if ((size && t.size !== size) || (!size && t.size != null && v.tables.length > 1 && false)) return;
          rows.push([v, t, pair[1]]);
        });
      });
      var head = '<tr><th>Run</th><th>Frames</th><th>sent</th><th>answered</th><th>lost</th>' +
        STATS.map(function (s) { return '<th>' + s[1] + '</th>'; }).join('') + '</tr>';
      var body = rows.map(function (r) {
        var t = r[1];
        var c = r[0].run.counts;
        var sent = t.size == null ? c.sent : r[0].bytes.filter(function (b) { return b === t.size; }).length;
        var lost = t.size == null ? c.lost : sent - t.n;
        return '<tr><td><span class="lat-key" style="background:' + r[2] + '"></span>' + esc(runLabel(r[0])) +
          '</td><td>' + esc(t.label) + '</td><td>' + sent + '</td><td>' + t.n + '</td><td>' + lost + '</td>' +
          STATS.map(function (s) {
            var v = t[s[0]];
            if (v == null && t[s[0] + '_needs']) return '<td class="needs">needs ' + t[s[0] + '_needs'].toLocaleString('en-US') + '</td>';
            return '<td>' + ns(v) + '<br><small>' + clocks(v) + ' clk</small></td>';
          }).join('') + '</tr>';
      }).join('');
      return '<div class="table-scroll"><table class="report lat-stats">' + head + body + '</table></div>' +
        '<p class="quiet-note">Nanoseconds, with the number of 8 ns clocks under each. A percentile is shown only when at least 10 ' +
        'packets lie beyond it; otherwise the cell says how many packets it needs. Percentiles by nearest rank.</p>';
    }

    function why() {
      var s = scenario();
      var key = String(variant().key) + ':' + sel('lab-core').value;
      var text = (s.why || {})[key] || (s.why || {})[sel('lab-core').value] || '';
      sel('lab-why').innerHTML = text ? '<b>Why it looks this way.</b> ' + app.md(text).replace(/^<p>|<\/p>$/g, '') : '';
    }

    function runLabel(v) { return v.own ? 'your run ' + v.run.name : (CORES[v.run.core] || v.run.core); }

    function series() {
      var out = [];
      if (L.a) out.push({ label: runLabel(L.a), color: colorA(), values: values(L.a) });
      if (L.b) out.push({ label: runLabel(L.b), color: colorB(), values: values(L.b) });
      return out;
    }

    function draw() {
      if (!L.a) return;
      sel('lab-runline').innerHTML = runLine(L.a) + (L.b ? '<br>Laid over it: ' + runLine(L.b) : '') +
        (L.ownSkipped ? '<br>A run of your own carries first in to first out only: choose that delay to lay it over.' : '');
      sel('lab-table').innerHTML = tableHtml();
      var what = { ff: 'first in to first out', lf: 'last in to first out', ll: 'last in to last out' }[sel('lab-delay').value];
      var h = root.EBLatPlots.histogram(sel('lab-hist'), series(), { log: L.log, what: what });
      sel('lab-bins').textContent = h ? 'Bins of ' + h.binWidth.toPrecision(3) + ' ns (the finest step between two delays of the run: ' +
        h.resolution.toPrecision(3) + ' ns).' : '';
      root.EBLatPlots.percentileCurve(sel('lab-pct'), series(), {});
      L.timeInfo = root.EBLatPlots.overTime(sel('lab-time'), series().map(function (s, i) {
        var v = i === 0 ? L.a : L.b;
        var size = Number(sel('lab-size').value || 0);
        return { label: s.label, color: s.color, values: v.values.map(function (x, k) { return size && v.bytes[k] !== size ? null : x; }) };
      }), {});
      drawSweep();
    }

    function drawSweep() {
      var core = sel('lab-core').value;
      if (scenario().name !== 'alone') { sel('lab-sweep-box').hidden = true; return; }
      sel('lab-sweep-box').hidden = false;
      var delay = sel('lab-delay').value;
      var cores = sel('lab-over').value === 'other' ? ['baseline', 'fast'] : [core];
      Promise.all(cores.map(function (c) { return app.get('/api/lab/sweep?core=' + c + '&delay=' + delay); })).then(function (rs) {
        var ser = rs.map(function (r, i) {
          return { label: CORES[r.core], color: i === 0 && cores[0] === core ? colorA() : colorB(),
            points: r.points.map(function (p) { return [p.size, p.median]; }) };
        });
        var fits = root.EBLatPlots.bySize(sel('lab-sweep'), ser);
        sel('lab-sweep-note').innerHTML = fits.map(function (f, i) {
          if (!f) return '';
          return '<b>' + esc(CORES[rs[i].core]) + '</b>: ' + f.slope.toFixed(2) + ' ns per byte, plus ' + f.intercept.toFixed(0) +
            ' ns. At 1 Gb/s a byte takes 8 ns on the wire, so ' + f.slope.toFixed(1) + ' ns per byte is ' + (f.slope / 8).toFixed(2) +
            ' times a frame\'s own time: ' + (Math.round(f.slope / 8) === 3 ? 'three places where the core waits for a whole frame' :
              Math.round(f.slope / 8) === 0 ? 'no wait for a whole frame anywhere' : Math.round(f.slope / 8) + ' waits for a whole frame') + '.';
        }).join('<br>') + ' Each point is the median of a stored Alone run of that size.';
      }).catch(function () { sel('lab-sweep-box').hidden = true; });
    }

    // ---- where the time goes --------------------------------------------------------------
    function pick(what, number) {
      if (!L.a || !L.a.has_breakdown) {
        sel('lab-sentence').textContent = L.a ? 'This run was made without the link monitor, so it has no breakdown.' : '';
        return;
      }
      var q = '/api/lab/packet?name=' + encodeURIComponent(L.a.run.name) + '&delay=' + sel('lab-delay').value +
        (number ? '&number=' + number : '&pick=' + what) + (sel('lab-size').value ? '&size=' + sel('lab-size').value : '');
      // only the latest pick counts: an earlier answer that comes later is dropped
      var seq = L.pickSeq = (L.pickSeq || 0) + 1;
      app.get(q).then(function (p) {
        if (seq !== L.pickSeq) return;
        L.packet = p;
        showPacket();
        sel('lab-slowest').innerHTML = '<ul class="lab-slowest">' + p.slowest.map(function (s) {
          return '<li><button type="button" class="linkish" data-num="' + s.number + '">packet ' + s.number + '</button>: ' +
            ns(s.ns) + ' ns, ' + s.bytes + ' bytes</li>';
        }).join('') + '</ul>';
        sel('lab-walk').hidden = false;
      }).catch(function (e) { sel('lab-sentence').textContent = e.message; });
    }

    // what the causes and the journey's marks compare with: the same size sent alone where a stored
    // Alone run of that size exists (the default), or the median packet of this run
    function against() {
      var p = L.packet;
      var want = L.againstChosen || (p && p.against) || 'alone';
      return want === 'alone' && p && !p.alone ? 'median' : want;
    }

    function causeHtml(v) {
      if (!v) return '<span class="quiet-note">no row of this name in the reference run</span>';
      var listed = v.parts.filter(function (x) { return x.steps; }).sort(function (a, b) { return Math.abs(b.steps) - Math.abs(a.steps); });
      var about = Math.abs(v.extra_ns) <= 0.5;
      var head = about ? v.cause.split(':')[0] : v.cause.slice(0, v.cause.indexOf(':'));
      return (about ? esc(head) : '<b>' + esc(head) + '</b>') + listed.map(function (x) {
        return '<br><span class="lab-part">' + esc(x.ns + ' ns ' + (x.words || x.part)) + '</span>';
      }).join('');
    }

    function showPacket() {
      var p = L.packet;
      if (!p) return;
      var ag = against();
      var opt = sel('lab-against').querySelector('option[value="alone"]');
      opt.disabled = !p.alone;
      opt.textContent = p.alone ? 'the same size sent alone' : 'the same size sent alone (none to compare with here)';
      sel('lab-against').value = ag;
      sel('lab-sentence').textContent = 'Packet ' + p.number + ' (' + p.bytes + ' bytes): ' + p.sentence + ' ' + (p.leads[ag] || '');
      sel('lab-tail').innerHTML = esc(p.tail) + (p.tail_alone ? '<br>' + esc(p.tail_alone) : '');
      var aloneHead = p.alone ? 'Sent alone<br><small>packet ' + p.alone.number + ' of ' + esc(p.alone.run) + '</small>' :
        'Sent alone<br><small>' + esc(p.no_alone || ('no stored Alone run of ' + p.bytes + ' bytes')) + '</small>';
      sel('lab-modules').innerHTML = '<div class="table-scroll"><table class="report lab-mods"><tr><th>Module</th><th>This packet</th>' +
        '<th>Median of its size<br><small>packet ' + p.median_number + ' of this run</small></th><th>' + aloneHead + '</th>' +
        '<th>Where it went, against ' + (ag === 'alone' ? 'the same size sent alone' : 'the median packet of this run') + '</th></tr>' +
        p.rows.map(function (r) {
          var v = r.vs[ag];
          var extra = v ? v.extra_ns : 0;
          return '<tr' + (extra > 0.5 ? ' class="lab-slow"' : extra < -0.5 ? ' class="lab-less"' : '') + '><td><a href="#/stack" data-mod-link="' +
            esc(r.module) + '">' + esc(r.module) + '</a></td><td>' + esc(r.ns_text) + ' ns <small>(' + clocks(r.ns) + ' clk)</small></td><td>' +
            esc(r.median_text) + ' ns</td><td>' + (r.alone_text ? esc(r.alone_text) + ' ns' : '<span class="quiet-note">none</span>') +
            '</td><td class="lab-cause">' + causeHtml(v) + '</td></tr>';
        }).join('') + '</table></div>';
      if (L.journey) L.journey.showTimes(p, L.a.run.core, ag);
    }

    // ---- quick runs -------------------------------------------------------------------------
    function quick() {
      var btn = sel('lab-quick');
      btn.disabled = true;
      sel('lab-quick-stop').hidden = false;
      sel('lab-quick-busy').textContent = 'Starting...';
      app.post('/api/lab/quick', { scenario: scenario().name, variant: variant().key, core: sel('lab-core').value,
        mine: sel('lab-mine').checked }).then(function (r) {
        L.job = r.job;
        (function poll() {
          app.get('/api/lab/quick?job=' + r.job).then(function (st) {
            if (st.state === 'running') {
              sel('lab-quick-busy').textContent = 'Simulating on ' + app.simName() + '... ' +
                (st.total ? st.done + ' of ' + st.total + ' frames sent, ' : '') + Math.round(st.elapsed) + ' s';
              setTimeout(poll, 2000);
              return;
            }
            L.job = null;
            btn.disabled = false;
            sel('lab-quick-stop').hidden = true;
            sel('lab-quick-busy').textContent = st.message || st.state;
            refreshIndex();
          }).catch(function (e) { btn.disabled = false; sel('lab-quick-busy').textContent = e.message; });
        })();
      }).catch(function (e) { btn.disabled = false; sel('lab-quick-busy').textContent = e.message; });
    }

    function refreshIndex() {
      return app.get('/api/lab/index').then(function (ix) {
        L.index = ix;
        fillOver();
        ownList();
        var keepS = sel('lab-scn').value || app.stored('eb-lab-scn', 'alone');
        sel('lab-scn').innerHTML = ix.scenarios.map(function (s) { return '<option value="' + esc(s.name) + '">' + esc(s.title) + '</option>'; }).join('');
        if (ix.scenarios.some(function (s) { return s.name === keepS; })) sel('lab-scn').value = keepS;
        var keepV = sel('lab-var').value;
        fillVariants();
        if (keepV && Array.prototype.some.call(sel('lab-var').options, function (o) { return o.value === keepV; })) sel('lab-var').value = keepV;
        return load();
      });
    }

    // ---- how this is measured -----------------------------------------------------------------
    function howBody() {
      return '<p>The lab times the core alone, between two instants at the FPGA\'s pins: <b>T1</b>, the rising edge of the PHY\'s receive ' +
        'clock that takes the low nibble of the request\'s SFD, and <b>T2</b>, the rising edge of the transmit clock that takes the low ' +
        'nibble of the reply\'s SFD (first in to first out). It also keeps the edges of each frame\'s last FCS byte, for the other two ' +
        'delays. Times are integers of femtoseconds. The journey below shows where T1 and T2 sit; with a packet picked above, it carries its times.</p>' +
        '<div id="lab-how-journey"></div>' +
        '<h4>The same journey on a board</h4><table class="report"><tr><th>Part</th><th>What it adds</th><th>Fixed or varying</th></tr>' +
        '<tr><td>The computer: program, network stack, network card</td><td>microseconds</td><td>varies a lot</td></tr>' +
        '<tr><td>The cable</td><td>about 5 ns a metre</td><td>fixed</td></tr>' +
        '<tr><td>The PHY chip, in and out</td><td>its latency, in its data sheet</td><td>almost fixed</td></tr>' +
        '<tr><td><b>The core, T1 to T2</b></td><td><b>what this lab measures</b></td><td>fixed when idle; grows with the load</td></tr></table>' +
        '<p>The simulated figure is the core alone, pin to pin. <code>docs/LATENCY.md</code> says how each instant is taken, how a reply is ' +
        'matched to its request, how the instrument was checked against devices of known delay and against the pins themselves, and ' +
        '<code>docs/BRINGUP.md</code> how the board\'s figure relates to this one.</p>';
    }

    function coresText(esc) {
      return '<p><b>Stage 10 core (store and forward)</b>, <code>fpga_core</code>: the course\'s UDP echo built from the whole stack; three ' +
        'of its modules hold each frame until its last byte is in (the receive FIFO, the checksum generator, the transmit FIFO).</p>' +
        '<p><b>Stage 11 core (cut-through)</b>, <code>fast_udp_echo</code>: decides on a datagram at the UDP header\'s last byte and starts ' +
        'the reply while the request still arrives; ARP and everything else go through the stage 10 stack beside it.</p>' +
        '<p><b>Which number to quote.</b> The least is the floor of the logic: no packet is faster. p50 is the typical packet. p99 and ' +
        'beyond are the tail, the packets that waited behind others. A mean is only given beside the others: one slow packet moves it, ' +
        'and it hides the tail. Say which delay a figure is (first in to first out here, unless the page says otherwise), and give the ' +
        'scenario, since the load decides the tail.</p>';
    }

    // ---- wiring the controls -------------------------------------------------------------------
    sel('lab-scn').addEventListener('change', function () { fillVariants(); load(); });
    ['lab-var', 'lab-core', 'lab-run', 'lab-over', 'lab-delay'].forEach(function (id) { sel(id).addEventListener('change', load); });
    sel('lab-size').addEventListener('change', function () { draw(); pick('median'); });
    sel('lab-against').addEventListener('change', function () { L.againstChosen = sel('lab-against').value; showPacket(); });
    sel('lab-log').addEventListener('change', function () { L.log = this.checked; draw(); });
    sel('lab-where').addEventListener('click', function (e) {
      var b = e.target.closest('[data-pick]');
      if (b) { pick(b.getAttribute('data-pick')); return; }
      var n = e.target.closest('[data-num]');
      if (n) { pick(null, n.getAttribute('data-num')); return; }
      var m = e.target.closest('[data-mod-link]');
      if (m) { e.preventDefault(); app.store('eb-map-mod', m.getAttribute('data-mod-link')); location.hash = '#/stack'; }
    });
    sel('lab-num-go').addEventListener('click', function () { if (sel('lab-num').value) pick(null, sel('lab-num').value); });
    sel('lab-walk').addEventListener('click', function () {
      if (!L.packet) return;
      app.store('eb-walk-replay', JSON.stringify({ run: L.packet.run, number: L.packet.number }));
      location.hash = '#/stack';
    });
    sel('lab-time').addEventListener('click', function (e) {
      if (!L.a || !L.timeInfo) return;
      var r = this.getBoundingClientRect();
      var g = root.EBLatPlots.geometry;
      var x = (e.clientX - r.left - g.PL) / (r.width - g.PL - g.PR);
      var n = Math.max(1, Math.min(L.a.values.length, Math.round(1 + x * (L.timeInfo.n - 1))));
      pick(null, n);
    });
    sel('lab-quick').addEventListener('click', quick);
    sel('lab-quick-stop').addEventListener('click', function () { if (L.job) app.post('/api/lab/stop', { job: L.job }); });
    sel('lab-how-body').innerHTML = howBody();
    sel('lab-core').value = app.stored('eb-lab-core', 'baseline');
    window.addEventListener('resize', function () { if (sel('lab-hist')) draw(); });
    var journeyReady = Promise.all([app.get('/api/journey'), app.get('/api/stack')]).then(function (rs) {
      var opts = { journey: rs[0], esc: esc, modules: { baseline: rs[1].modules, fast: (rs[1].fast || {}).modules || [] } };
      L.journey = new root.EBJourney(sel('lab-journey'), Object.assign({ core: sel('lab-core').value, compact: true }, opts));
      new root.EBJourney(sel('lab-how-journey'), opts);
    });
    // ---- runs of your own ------------------------------------------------------------------------
    function ownList() {
      var runs = L.index.own || [];
      sel('lat-runs').innerHTML = runs.length ? '<table class="report lat-runs"><thead><tr><th>Run</th><th>From</th><th>Packets</th>' +
        '<th>When</th><th></th></tr></thead><tbody>' + runs.map(function (x) {
          return '<tr><td>' + esc(x.name) + '</td><td>' + esc(x.source) + (x.notes ? '<br><small>' + esc(x.notes) + '</small>' : '') +
            '</td><td>' + x.count + '</td><td>' + esc(x.when) + '</td><td><button type="button" class="linkish" data-del="' +
            esc(x.name) + '">Delete</button></td></tr>';
        }).join('') + '</tbody></table><p class="quiet-note">Lay one over a stored run with the Lay over control at the top.</p>' :
        '<p>No run of your own yet.</p>';
    }
    sel('lat-runs').addEventListener('click', function (e) {
      var d = e.target.closest('[data-del]');
      if (!d) return;
      var name = d.getAttribute('data-del');
      var cell = d.parentNode;
      cell.innerHTML = 'Delete ' + esc(name) + '? <button type="button" class="small-btn" data-yes>Delete it</button> ' +
        '<button type="button" class="small-btn quiet" data-no>Keep it</button>';
      cell.onclick = function (ev) {
        if (ev.target.closest('[data-yes]')) app.post('/api/latency/delete', { name: name }).then(refreshIndex);
        else if (ev.target.closest('[data-no]')) ownList();
      };
    });
    sel('lat-save').addEventListener('click', function () {
      app.post('/api/latency/save', { name: sel('lat-name').value, text: sel('lat-text').value, source: 'pasted lines' }).then(function (r) {
        sel('lat-saved').textContent = 'Kept ' + r.count + ' packets as ' + r.name + '.';
        return refreshIndex();
      }).catch(function (e) { sel('lat-saved').textContent = e.message; });
    });
    return Promise.all([journeyReady, refreshIndex()]);
  }

  function pnum(app, id) {
    var p = app.problem(id);
    return p ? 'problem ' + p.number : 'the problem ' + id;
  }

  root.EBLab = { page: page };
})(window);
