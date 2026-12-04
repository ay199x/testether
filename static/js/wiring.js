/* The Wiring view of the stack map: a core's instances nested inside the module that instantiates
   them, as Vivado elaborates the code (static/data/wiring/<design>.json, made by
   `python etherbits.py wiring`). Three marks: a module instance, logic written directly in the
   parent, a block that holds a whole frame. A click on a box shows its ports, its file and the
   problem that builds it. Plain JavaScript. */
(function (root) {
  'use strict';

  var DESIGNS = [['baseline', 'Stage 10 core (store and forward)'], ['fast', 'Stage 11 core (cut-through)'],
    ['reference', 'verilog-ethernet\'s example (KC705, RGMII)']];
  // where the application sits in each design: the reference has no echo module
  var APP_NOTE = {
    baseline: 'The echo is the module udp_echo: this is the place where a real application would sit.',
    fast: 'The echo is fast_echo_rx, the two FIFOs and fast_echo_tx, beside the stage 10 stack: this is where a real application would sit.',
    reference: 'The reference has no echo module: a handful of assign lines written directly in fpga_core and one FIFO ' +
      '(udp_payload_fifo) turn each datagram round. That logic is the dashed chip in fpga_core, and that is the place where a ' +
      'real application would sit.'
  };
  var W = { app: null, host: null, design: 'baseline', data: {} };

  function esc(s) { return W.app.esc(s); }

  function show(app, host, core) {
    W.app = app;
    W.host = host;
    if (!host.firstChild) {
      host.innerHTML = '<p class="lat-pick"><label>Design <select id="wr-design">' + DESIGNS.map(function (d) {
        return '<option value="' + d[0] + '">' + esc(d[1]) + '</option>';
      }).join('') + '</select></label></p>' +
        '<p class="wr-legend"><span class="wr-key wr-key-inst">module</span> a module instance, inside the module that instantiates it ' +
        '<span class="wr-key wr-key-logic">logic</span> logic written directly in the parent, not in an instance ' +
        '<span class="wr-key wr-key-frame">holds a frame</span> a block that holds a whole frame before it passes the first byte on</p>' +
        '<p class="wr-about" id="wr-about"></p><div class="wr-wrap"><div class="box box-plain wr-tree" id="wr-tree"></div>' +
        '<div class="box box-plain wr-info" id="wr-info"><h3>Pick a box</h3><p>Click an instance to see its ports, its file and the problem that builds it.</p></div></div>' +
        '<div id="wr-checks"></div>';
      host.querySelector('#wr-design').addEventListener('change', function () { load(this.value); });
      host.querySelector('#wr-tree').addEventListener('click', function (e) {
        var t = e.target.closest('[data-toggle]');
        if (t) {
          t.parentNode.parentNode.classList.toggle('wr-closed');
          t.textContent = t.parentNode.parentNode.classList.contains('wr-closed') ? '+' : '-';
          return;
        }
        var b = e.target.closest('[data-path]');
        if (b) info(b.getAttribute('data-path'));
      });
    }
    load(core === 'fast' ? 'fast' : (W.design === 'reference' ? 'reference' : (core || 'baseline')));
  }

  function setCore(core) { if (W.host) load(core); }

  function load(design) {
    W.design = design;
    W.host.querySelector('#wr-design').value = design;
    var got = W.data[design] ? Promise.resolve(W.data[design]) : W.app.get('/api/wiring?design=' + design);
    return got.then(function (d) {
      W.data[design] = d;
      draw(d);
    }).catch(function (e) {
      W.host.querySelector('#wr-tree').innerHTML = '<p>' + esc(e.message) + '</p>';
      W.host.querySelector('#wr-about').textContent = '';
      W.host.querySelector('#wr-checks').innerHTML = '';
    });
  }

  function draw(d) {
    var kids = {};
    d.instances.forEach(function (c) { (kids[c.parent] = kids[c.parent] || []).push(c); });
    function box(c, depth) {
      var ch = kids[c.path] || [];
      var cls = 'wr-inst' + (c.frame ? ' wr-frame' : '') + (depth >= 3 && ch.length ? ' wr-closed' : '');
      var name = c.path.split('.').slice(-1)[0];
      return '<div class="' + cls + '"><div class="wr-head">' + (ch.length ? '<button type="button" class="wr-toggle" data-toggle>' +
        (depth >= 3 ? '+' : '-') + '</button>' : '') + '<button type="button" class="wr-name" data-path="' + esc(c.path) + '"><b>' +
        esc(name) + '</b> <small>' + esc(c.module) + '</small></button>' + (c.frame ? '<span class="wr-tag">holds a frame</span>' : '') +
        '</div>' + (ch.length || c.logic ? '<div class="wr-kids">' + ch.map(function (k) { return box(k, depth + 1); }).join('') +
        (c.logic ? '<span class="wr-logic" title="cells of logic written directly in ' + esc(c.module) + '">logic: ' + c.logic + ' cells</span>' : '') +
        '</div>' : '') + '</div>';
    }
    var top = { path: '', module: d.top, logic: d.top_logic, frame: false };
    var tops = kids[''] || [];
    W.host.querySelector('#wr-tree').innerHTML = '<div class="wr-inst wr-top"><div class="wr-head"><button type="button" class="wr-name" data-path="">' +
      '<b>' + esc(d.top) + '</b> <small>the top</small></button></div><div class="wr-kids">' +
      tops.map(function (k) { return box(k, 1); }).join('') +
      (top.logic ? '<span class="wr-logic">logic: ' + top.logic + ' cells</span>' : '') + '</div></div>';
    W.host.querySelector('#wr-about').innerHTML = esc(d.title) + ': ' + d.vivado_count + ' instances, as Vivado ' + esc(d.vivado || '') +
      ' elaborates the code (synth_design -rtl), generated ' + esc(d.generated) + '. ' + esc(APP_NOTE[d.design] || '');
    W.host.querySelector('#wr-info').innerHTML = '<h3>Pick a box</h3><p>Click an instance to see its ports, its file and the problem that builds it.</p>';
    checks(d);
  }

  function info(path) {
    var d = W.data[W.design];
    var c = path ? d.instances.filter(function (x) { return x.path === path; })[0] : { path: '', module: d.top, logic: d.top_logic };
    if (!c) return;
    var m = d.modules[c.module] || {};
    var p = m.problem;
    W.host.querySelector('#wr-info').innerHTML = '<h3>' + esc(c.path || d.top) + '</h3><p>Module <code>' + esc(c.module) + '</code>' +
      (c.frame ? '; it holds a whole frame before it passes the first byte on.' : '.') +
      (c.logic ? ' Logic written directly in it: ' + c.logic + ' cells.' : '') + '</p>' +
      (m.file ? '<h4>File</h4><p><code>' + esc(m.file) + '</code></p>' : '') +
      (p ? '<h4>Built in</h4><p><a href="#/p/' + esc(p.id) + '">' + esc(W.app.probName(p)) + '</a></p>' : '') +
      ((m.ports || []).length ? '<h4>Ports</h4><ul class="wr-ports">' + m.ports.map(function (q) {
        return '<li><code>' + esc(q[0]) + ' ' + esc(q[1] ? q[1] + ' ' : '') + esc(q[2]) + '</code></li>';
      }).join('') + '</ul>' : '');
  }

  function checks(d) {
    var bad = d.links.filter(function (l) { return !l.found || l.from_ok === false || l.to_ok === false; });
    var missing = d.stack_modules.filter(function (m) { return !m.found; });
    var html = '';
    if (d.design !== 'reference') {
      html += '<h3>The stack map against this hierarchy</h3><p>' + (bad.length || missing.length ?
        '<b>' + (bad.length + missing.length) + ' problems:</b> ' + esc(missing.map(function (m) { return 'no instance ' + m.inst; })
          .concat(bad.map(function (l) { return 'link ' + l.id + (l.found ? ' does not join its two modules' : ' has no net ' + l.net); })).join('; ')) :
        'Every module the stack map names is an instance here, and every link it draws is a net that reaches both of its modules ' +
        '(' + d.links.length + ' links). The gate checks this.') + '</p>';
      html += '<p>What the simpler pictures (the stack map, the journey) leave out of this design: ' +
        (d.left_out.length ? esc(d.left_out.join(', ')) : 'no instance') + '; besides that, the logic written directly in each ' +
        'module (the dashed chips here), the clocks and the resets.' + ((d.wrappers || []).length ? ' Drawn there only through ' +
        'their parts: ' + esc(d.wrappers.join(', ')) + '.' : '') + '</p>';
    }
    html += '<h3>Vivado against a plain reading of the files</h3><p>' + (d.differences.length ?
      'They differ in ' + d.differences.length + ' places: ' + esc(d.differences.join('; ')) + '.' :
      'A plain reading of the source files, with the generate branches decided from the parameters, finds the same ' +
      d.plain_count + ' instances as Vivado.') + '</p>';
    W.host.querySelector('#wr-checks').innerHTML = '<div class="box box-plain">' + html + '</div>';
  }

  root.EBWiring = { show: show, setCore: setCore };
})(window);
