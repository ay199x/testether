/* The pages that show the whole core: the journey, the stack map with its state diagrams and the
   packet walk (#/stack); the latency lab (#/latency) is in lab.js. Plain JavaScript; app.js hands
   each page its helpers. */
(function () {
  'use strict';

  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };
  var SVGNS = 'http://www.w3.org/2000/svg';

  var FIELD_NAMES = {
    preamble: 'Preamble', sfd: 'SFD', addresses: 'Addresses', ethertype: 'EtherType', ip: 'IPv4 header',
    udp: 'UDP header', payload: 'Payload', arp: 'ARP packet', padding: 'Padding', fcs: 'FCS'
  };

  function hex2(b) { return b < 0 ? 'xx' : (b < 16 ? '0' : '') + b.toString(16).toUpperCase(); }

  function legendHtml(esc) {
    return '<p class="field-legend">' + Object.keys(FIELD_NAMES).map(function (f) {
      return '<span class="byte f-' + f + '">' + esc(FIELD_NAMES[f]) + '</span>';
    }).join(' ') + '</p>';
  }

  // ---- the stack map ------------------------------------------------------------------------
  function drawMap(svg, stack) {
    var w = stack.box[0];
    var h = stack.box[1];
    var byId = {};
    stack.modules.forEach(function (m) { byId[m.id] = m; });
    svg.setAttribute('viewBox', '0 0 900 730');
    var html = '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">' +
      '<path d="M0 0L10 5L0 10z" class="map-arrowhead"/></marker></defs>';
    html += '<text x="145" y="12" class="map-side">receive, up</text><text x="755" y="12" class="map-side">transmit, down</text>';
    stack.links.forEach(function (l, i) {
      var a = byId[l.from];
      var b = byId[l.to];
      if (!a || !b) return;
      var p = linkPath(a, b, w, h);
      html += '<g class="map-link" data-link="' + i + '"><path d="' + p.d + '" marker-end="url(#arrow)"/>' +
        '<rect class="map-byte-bg" x="' + (p.mx - 15) + '" y="' + (p.my - 9) + '" width="30" height="18" rx="3"/>' +
        '<text class="map-byte" x="' + p.mx + '" y="' + (p.my + 4) + '"></text></g>';
    });
    stack.modules.forEach(function (m) {
      html += '<g class="map-mod side-' + m.side + '" data-mod="' + m.id + '" tabindex="0" role="button" aria-label="' + m.title + '">' +
        '<rect x="' + m.x + '" y="' + m.y + '" width="' + w + '" height="' + h + '" rx="2"/>' +
        '<text x="' + (m.x + w / 2) + '" y="' + (m.y + h / 2 + 5) + '">' + m.title + '</text></g>';
    });
    svg.innerHTML = html;
  }

  // a path from the edge of module a to the edge of module b, and a point on it for the byte
  function linkPath(a, b, w, h) {
    var ax = a.x + w / 2;
    var ay = a.y + h / 2;
    var bx = b.x + w / 2;
    var by = b.y + h / 2;
    var x1, y1, x2, y2;
    if (Math.abs(ax - bx) < 1) {
      x1 = ax; x2 = bx;
      y1 = ay < by ? a.y + h : a.y;
      y2 = ay < by ? b.y : b.y + h;
    } else {
      // across columns: leave from the side facing the other module
      x1 = ax < bx ? a.x + w : a.x;
      x2 = ax < bx ? b.x : b.x + w;
      y1 = ay;
      y2 = by;
      if (b.side === 'both' && Math.abs(ay - by) > h) {
        x2 = bx + (ax < bx ? -w / 4 : w / 4);
        y2 = ay < by ? b.y : b.y + h;
      }
      if (a.side === 'both' && Math.abs(ay - by) > h) {
        x1 = ax + (bx < ax ? -w / 4 : w / 4);
        y1 = ay < by ? a.y + h : a.y;
      }
    }
    return { d: 'M' + x1 + ' ' + y1 + 'L' + x2 + ' ' + y2, mx: (x1 + x2) / 2, my: (y1 + y2) / 2 };
  }

  // the server sends each module's problems as {id, number, title}, numbered as the course is today
  function moduleBox(app, m) {
    var esc = app.esc;
    return '<h3>' + esc(m.title) + '</h3><p>' + esc(m.does) + '</p>' +
      (m.ports ? '<h4>Ports</h4><ul>' + m.ports.map(function (p) { return '<li>' + esc(p) + '</li>'; }).join('') + '</ul>' : '') +
      (m.inst ? '<h4>Instance</h4><p><code>' + esc(m.inst) + '</code></p>' : '') +
      ((m.problems || []).length ? '<h4>Built in</h4><ul>' + m.problems.map(function (p) {
        return '<li><a href="#/p/' + esc(p.id) + '">' + esc(app.probName(p)) + '</a></li>';
      }).join('') + '</ul>' : '') +
      (m.file ? '<h4>In verilog-ethernet</h4><p><code>' + esc(m.file) + '</code></p>' : '') +
      ((m.fsm || []).length ? '<p class="quiet-note">Its state machine is drawn under the map.</p>' : '');
  }

  // the state diagrams of a module, under the map; idx: the index of each in the walk's list
  function fsmBox(app, m, walkIndex) {
    var esc = app.esc;
    var box = $('#fsm-box');
    if (!(m.fsm || []).length) { box.hidden = true; box.innerHTML = ''; return; }
    box.hidden = false;
    box.innerHTML = m.fsm.map(function (f, k) {
      return '<h3>State machine of ' + esc(f.module) + (f.problem_number ? ' (problem ' + f.problem_number + ')' : '') + '</h3>' +
        '<div class="fsm-host" data-fsm="' + k + '"' + (walkIndex[f.state] != null ? ' data-walk-fsm="' + walkIndex[f.state] + '"' : '') + '></div>';
    }).join('') + '<p class="fsm-legend"><span class="fsm-kind-wire">waits for the wire</span>: no frame has come yet, or the bytes ' +
      'arrive only as fast as the line brings them. It costs nothing and cannot be sped up at this line rate. ' +
      '<span class="fsm-kind-logic">waits on our own logic</span>: the frame is here and the module still holds it back. ' +
      'That is latency, and the stage 11 core removes these waits. Drawn from the data that <code>tests/check_fsm.py</code> checks ' +
      'against the code: the states are the localparams, and every transition seen in its trace runs is an arrow. During the ' +
      'packet walk the state the module is in is lit, clock by clock.</p>';
    m.fsm.forEach(function (f, k) { window.EBFsm.draw($('[data-fsm="' + k + '"]', box), f); });
  }

  // "problem 93" for an id, numbered as the course is today
  function pnum(app, id) {
    var p = app.problem(id);
    return p ? 'problem ' + p.number : 'the problem ' + id;
  }

  function stackPage(app) {
    var esc = app.esc;
    return Promise.all([app.get('/api/stack'), app.get('/api/journey')]).then(function (rs) {
      var stack = rs[0];
      var journey = rs[1];
      var INTRO = {
        baseline: 'This is <code>fpga_core</code>, the stage 10 core that answers ARP for 192.168.1.128 and echoes UDP port 1234. ' +
          'Frames come in at the PHY at the bottom, climb the receive modules on the left to the echo at the top, ' +
          'and go back down the transmit modules on the right. ARP sits beside IPv4.',
        fast: 'This is <code>fast_udp_echo</code>, the stage 11 core: everything on the PHY\'s receive clock, no frame FIFO in the MAC, ' +
          'and a fast path that decides on a datagram at its UDP header\'s last byte and starts the reply while the request still ' +
          'arrives. ARP and every other frame go through the stage 10 stack beside it (the slow path, drawn as one box here).'
      };
      app.setPage('<div class="single core-page"><div class="doc"><h1>The core: journey, stack map and packet walk</h1>' +
        '<h2>The journey of one datagram</h2>' +
        '<p>One datagram carrying "hello world" goes from the PC through the receive modules, each of which takes its own part ' +
        'off, is turned round by the echo, and goes back down through the transmit modules, each of which puts its part on. ' +
        'The modules are the real ones; the field colours are those of the packet walk below.</p>' +
        '<div class="box box-plain" id="stack-journey"></div>' +
        '<h2>Stack map</h2>' +
        '<p class="lat-pick"><label>Core <select id="map-core"><option value="baseline">Stage 10 core (store and forward)</option>' +
        '<option value="fast">Stage 11 core (cut-through)</option></select></label> ' +
        '<span class="map-views"><button type="button" class="small-btn" data-view="map" aria-pressed="true">Map</button> ' +
        '<button type="button" class="small-btn" data-view="wiring" aria-pressed="false">Wiring</button></span></p>' +
        '<div id="map-view"><p id="map-intro"></p><p>Click a module to see what it does, the problems that build it and the real file.</p>' +
        '<div class="map-wrap"><div class="box box-plain map-box"><svg class="stack-map" id="stack-map" role="img" aria-label="Stack map"></svg></div>' +
        '<div class="box box-plain map-info" id="map-info"><h3>Pick a module</h3><p>Click a box in the drawing, or move to it with Tab and press Enter.</p></div></div>' +
        '<p class="quiet-note" id="map-leaves"></p>' +
        '<div class="box box-plain fsm-box" id="fsm-box" hidden></div></div>' +
        '<div id="wiring-view" hidden></div>' +
        '<h2>Packet walk</h2>' +
        '<p>The walk replays a real simulation of the stage 10 core at its pins: the PC asks who has 192.168.1.128 (ARP), ' +
        'then sends the running datagram, <code>hey</code>, to port 1234. Each arrow shows the byte it carries in the ' +
        'current clock cycle, coloured by field, and the strips below show each frame as it passes. Watch each module ' +
        'strip off its header on the way up and put one back on the way down. Pick a module with a state machine and its ' +
        'state is lit as the walk plays.</p>' +
        '<div class="box box-code walk-box"><p class="walk-src"><label>Core: <select id="walk-core">' +
        '<option value="mine">mine: my accepted designs, the reference for the rest</option>' +
        '<option value="reference">the reference core</option></select></label> ' +
        '<button type="button" class="go" id="walk-run">Run the trace</button> <span class="busy" id="walk-busy" role="status" aria-live="polite"></span></p>' +
        '<div class="walk-ctl" id="walk-ctl" hidden>' +
        '<button type="button" class="small-btn" data-w="start" title="First cycle">|&lt;</button>' +
        '<button type="button" class="small-btn" data-w="back" title="One cycle back">&lt;</button>' +
        '<button type="button" class="small-btn" data-w="play" id="walk-play">Play</button>' +
        '<button type="button" class="small-btn" data-w="step" title="One cycle on">&gt;</button>' +
        '<label> Speed <select id="walk-speed"><option value="2">2 cycles/s</option><option value="5" selected>5 cycles/s</option>' +
        '<option value="15">15 cycles/s</option><option value="50">50 cycles/s</option></select></label>' +
        '<input type="range" id="walk-pos" min="0" max="0" value="0" aria-label="Position in the walk">' +
        '<span class="walk-time" id="walk-time"></span></div>' +
        '<div id="walk-note" class="walk-note"></div></div>' +
        legendHtml(esc) +
        '<div class="walk-strips" id="walk-strips"></div>' +
        '<h2>Export your core</h2>' +
        '<p>Writes <code>fpga_core</code> and every design it uses into the workspace folder <code>export</code>: your accepted ' +
        'designs, and the reference for any you have not solved yet, with the model testbenches and a README that ' +
        'says which is which. From a terminal: <code>python etherbits.py export &lt;folder&gt;</code>.</p>' +
        '<div class="box box-code"><button type="button" class="go" id="export-btn">Export my core</button> ' +
        '<span class="busy" id="export-note" role="status" aria-live="polite"></span></div>' +
        '</div></div>', 'Stack map and packet walk');
      new window.EBJourney($('#stack-journey'), { journey: journey, esc: esc,
        modules: { baseline: stack.modules, fast: (stack.fast || {}).modules || [] } });
      // the walk's state machines, in its order: the stage 10 core's modules, each fsm in turn
      var walkIndex = {};
      var nf = 0;
      stack.modules.forEach(function (m) { (m.fsm || []).forEach(function (f) { walkIndex[f.state] = nf++; }); });
      var svg = $('#stack-map');
      var M = { core: app.stored('eb-map-core', 'baseline') === 'fast' ? 'fast' : 'baseline' };
      function section() {
        return M.core === 'fast' ? { modules: stack.fast.modules, links: stack.fast.links, box: stack.box } : stack;
      }
      function drawCore() {
        drawMap(svg, section());
        $('#map-intro').innerHTML = INTRO[M.core];
        var vias = section().links.filter(function (l) { return l.via; }).map(function (l) {
          return ' The link from ' + l.from + ' to ' + l.to + ' ' + l.via.says + '.';
        }).join('');
        $('#map-leaves').textContent = (M.core === 'fast' ? 'Left out of this map: the inside of the slow path (it is the stage 10 ' +
          'stack, drawn on the stage 10 map), and the clock and reset wiring.' : 'Left out of this map: the clock and reset wiring, the ' +
          'MAC\'s own registers between its parts, and the logic written directly in fpga_core (the Wiring view shows it).') + vias;
        $('#map-info').innerHTML = '<h3>Pick a module</h3><p>Click a box in the drawing, or move to it with Tab and press Enter.</p>';
        $('#fsm-box').hidden = true;
      }
      var show = function (id) {
        var m = section().modules.filter(function (x) { return x.id === id; })[0];
        if (!m) return;
        $$('.map-mod', svg).forEach(function (g) { g.classList.toggle('picked', g.getAttribute('data-mod') === id); });
        $('#map-info').innerHTML = moduleBox(app, m);
        fsmBox(app, m, M.core === 'baseline' ? walkIndex : {});
        app.store('eb-map-mod', id);
      };
      $('#map-core').value = M.core;
      drawCore();
      var wanted = app.stored('eb-map-mod', '');
      if (wanted) show(wanted);
      $('#map-core').addEventListener('change', function () {
        M.core = this.value;
        app.store('eb-map-core', M.core);
        drawCore();
        if (window.EBWiring && !$('#wiring-view').hidden) window.EBWiring.setCore(M.core);
      });
      $('.map-views').addEventListener('click', function (e) {
        var b = e.target.closest('[data-view]');
        if (!b) return;
        var wiring = b.getAttribute('data-view') === 'wiring';
        $$('[data-view]').forEach(function (x) { x.setAttribute('aria-pressed', String(x === b)); });
        $('#map-view').hidden = wiring;
        $('#wiring-view').hidden = !wiring;
        if (wiring && window.EBWiring) window.EBWiring.show(app, $('#wiring-view'), M.core);
      });
      svg.addEventListener('click', function (e) {
        var g = e.target.closest('[data-mod]');
        if (g) show(g.getAttribute('data-mod'));
      });
      svg.addEventListener('keydown', function (e) {
        var g = e.target.closest('[data-mod]');
        if (g && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); show(g.getAttribute('data-mod')); }
      });
      $('#walk-core').value = app.stored('eb-walk-core', 'mine');
      $('#walk-core').addEventListener('change', function () { app.store('eb-walk-core', this.value); });
      // the walk plays on the stage 10 core's map
      setupWalk(app, stack, svg, function (core) {
        core = core === 'fast' ? 'fast' : 'baseline';
        if (M.core !== core) { M.core = core; $('#map-core').value = core; app.store('eb-map-core', core); drawCore(); }
      });
      $('#export-btn').addEventListener('click', function () {
        var btn = this;
        btn.disabled = true;
        $('#export-note').textContent = 'Writing...';
        app.post('/api/export', {}).then(function (r) {
          $('#export-note').textContent = 'Wrote ' + r.files + ' designs (' + r.mine + ' of them yours) to ' + r.folder + '.';
        }).catch(function (e) { $('#export-note').textContent = e.message; }).then(function () { btn.disabled = false; });
      });
    });
  }

  // ---- the packet walk ------------------------------------------------------------------------
  function setupWalk(app, stack, svg, toBaseline) {
    var W = { data: null, pos: 0, timer: null };

    function render() {
      var d = W.data;
      if (!d || !d.cycles.length) return;
      var cyc = d.cycles[W.pos];
      $('#walk-pos').value = W.pos;
      $('#walk-time').textContent = 'Cycle ' + cyc.c + ' of the walk, ' + cyc.t_ns.toFixed(1) + ' ns after the first byte (' +
        (W.pos + 1) + ' of ' + d.cycles.length + ' busy cycles)';
      // the state of each state machine drawn under the map
      (cyc.st || []).forEach(function (st) {
        $$('[data-walk-fsm="' + st[0] + '"]').forEach(function (host) { window.EBFsm.light(host, st[1]); });
      });
      // what each link carried in this cycle
      var now = {};
      cyc.ev.forEach(function (e) { now[e[0]] = e; });
      $$('.map-link', svg).forEach(function (g) {
        var li = Number(g.getAttribute('data-link'));
        var e = now[li];
        var t = $('.map-byte', g);
        g.setAttribute('class', 'map-link' + (e ? ' busy f-' + e[2] : '') + (d.links[li].found ? '' : ' missing'));
        t.textContent = e ? hex2(e[1]) : '';
      });
      // the strips: for every link, the frame it is on (or last was on), up to this cycle
      d.links.forEach(function (l, li) {
        var row = $('#strip-' + li);
        if (!row || !l.found) return;
        var last = W.lastSeen[li];
        if (last == null || last.frame == null) { $('.strip-bytes', row).innerHTML = '<span class="none">nothing yet</span>'; return; }
        var fr = d.frames[li][last.frame];
        var upto = last.index;
        var html = '';
        for (var k = 0; k <= upto && k < fr.bytes.length; k++) {
          html += '<span class="byte f-' + fr.fields[k] + (k === upto && now[li] ? ' now' : '') + '" title="' +
            FIELD_NAMES[fr.fields[k]] + ', byte ' + k + '">' + hex2(fr.bytes[k]) + '</span>';
        }
        $('.strip-bytes', row).innerHTML = html;
        var mine = d.picked && (d.picked[li] || []).indexOf(last.frame) >= 0;
        row.classList.toggle('strip-picked', !!mine);
        $('.strip-count', row).textContent = 'frame ' + (last.frame + 1) + ', ' + (upto + 1) + ' of ' + fr.bytes.length + ' bytes' +
          (mine ? ': the picked packet' : '');
      });
    }

    // lastSeen[link] = {frame, index} after every cycle up to pos
    function seek(pos) {
      var d = W.data;
      W.pos = Math.max(0, Math.min(d.cycles.length - 1, pos));
      W.lastSeen = {};
      for (var i = 0; i <= W.pos; i++) {
        d.cycles[i].ev.forEach(function (e) { W.lastSeen[e[0]] = { frame: e[3], index: e[4] }; });
      }
      render();
    }

    function stop() {
      if (W.timer) clearInterval(W.timer);
      W.timer = null;
      $('#walk-play').textContent = 'Play';
    }

    function play() {
      if (W.timer) { stop(); return; }
      if (W.pos >= W.data.cycles.length - 1) seek(0);
      $('#walk-play').textContent = 'Pause';
      W.timer = setInterval(function () {
        if (W.pos >= W.data.cycles.length - 1) { stop(); return; }
        var e = W.data.cycles[W.pos + 1].ev;
        W.pos += 1;
        e.forEach(function (x) { W.lastSeen[x[0]] = { frame: x[3], index: x[4] }; });
        render();
      }, 1000 / Number($('#walk-speed').value));
    }

    function load(d, info) {
      stop();
      toBaseline(d.core);
      W.data = d;
      var missing = d.links.filter(function (l) { return !l.found; }).map(function (l) { return l.label + ' (' + l.id + ')'; });
      $('#walk-note').innerHTML = '<p>' + app.esc(info) + (missing.length
        ? ' These links were not found under the names the map expects, so they stay empty: ' + app.esc(missing.join(', ')) + '.'
        : ' Every link of the map was found.') + '</p>';
      $('#walk-strips').innerHTML = d.links.map(function (l, li) {
        return '<div class="strip-row' + (l.found ? '' : ' missing') + '" id="strip-' + li + '"><div class="strip-head"><b>' +
          app.esc(l.label) + '</b> <small>' + app.esc(l.from + ' to ' + l.to) + '</small> <small class="strip-count"></small></div>' +
          '<div class="strip-bytes"></div></div>';
      }).join('');
      $('#walk-ctl').hidden = !d.cycles.length;
      $('#walk-pos').max = String(Math.max(0, d.cycles.length - 1));
      if (d.cycles.length) seek(0);
    }

    function replayInfo(st) {
      var r = st.replay;
      return 'Packet ' + r.number + ' of the stored run ' + r.run + ', played again from packet ' + r.first +
        (r.exact ? ' (the core was empty when it came in)' : ' (the core was not empty at any packet of the 300 before; the replay ' +
          'starts there with an empty core, which the run did not have, so its queue may differ)') + ', ' + r.frames + ' frames, on ' +
        (st.sim_label || st.sim) + ' in ' + st.secs + ' s. First in to first out: ' + r.delay_replay_ns.toFixed(3) + ' ns in the replay, ' +
        r.delay_run_ns.toFixed(3) + ' ns in the run' + (r.same ? ': the same, to the femtosecond.' : ': not the same.') +
        ' The strips mark the picked packet\'s frames.';
    }

    function startTrace(body, label) {
      var btn = $('#walk-run');
      btn.disabled = true;
      $('#walk-busy').textContent = label + ' on ' + app.simName() + '...';
      app.post('/api/walk', body).then(function (r) {
        var t0 = Date.now();
        (function poll() {
          app.get('/api/walk?job=' + r.job).then(function (st) {
            if (st.state === 'running') {
              $('#walk-busy').textContent = label + ' on ' + app.simName() + '... ' + Math.round((Date.now() - t0) / 1000) + ' s';
              setTimeout(poll, 1000);
              return;
            }
            btn.disabled = false;
            if (st.state !== 'done') { $('#walk-busy').textContent = st.error || 'The trace did not finish.'; return; }
            $('#walk-busy').textContent = '';
            load(st.events, st.replay ? replayInfo(st) : 'Traced ' + (st.core === 'yours' ? 'your core' : 'the reference core') + ' on ' +
              (st.sim_label || app.SIM_NAMES[st.sim] || st.sim) + ' in ' + st.secs + ' s: ' + st.events.cycles.length + ' busy cycles.');
          }).catch(function (e) { btn.disabled = false; $('#walk-busy').textContent = e.message; });
        })();
      }).catch(function (e) { btn.disabled = false; $('#walk-busy').textContent = e.message; });
    }

    // a packet picked in the latency lab: play it again here
    var wanted = app.stored('eb-walk-replay', '');
    if (wanted) {
      app.store('eb-walk-replay', '');
      try {
        var req = JSON.parse(wanted);
        startTrace({ replay: req }, 'Playing packet ' + req.number + ' of ' + req.run + ' again');
        setTimeout(function () { var h = $('#walk-run'); if (h) h.scrollIntoView(); }, 300);
      } catch (e) { /* an old or broken request: nothing to play */ }
    }

    $('#walk-run').addEventListener('click', function () {
      startTrace({ core: $('#walk-core').value }, 'Simulating the core');
    });
    $('#walk-ctl').addEventListener('click', function (e) {
      var b = e.target.closest('[data-w]');
      if (!b || !W.data) return;
      var what = b.getAttribute('data-w');
      if (what === 'play') { play(); return; }
      stop();
      if (what === 'start') seek(0);
      else if (what === 'back') seek(W.pos - 1);
      else if (what === 'step') seek(W.pos + 1);
    });
    $('#walk-pos').addEventListener('input', function () { stop(); seek(Number(this.value)); });
    $('#walk-speed').addEventListener('change', function () { if (W.timer) { stop(); play(); } });
  }

  window.EBCorePages = { stack: stackPage, latency: function (app) { return window.EBLab.page(app); } };
})();
