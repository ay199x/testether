/* State diagrams of the modules (the "fsm" entries of static/data/stack.json, which
   tests/check_fsm.py checks against the code). States go top to bottom in the order of the data;
   the step to the next state is the arrow straight down, every other arrow runs round the left
   side, and a state that loops on itself carries its loop on the right with what it waits for:
   the wire (no frame yet, or bytes only as fast as the line brings them) or our own logic (the
   frame is here and the module holds it back). Plain JavaScript. */
(function (root) {
  'use strict';

  var SVGNS = 'http://www.w3.org/2000/svg';
  var BX = 270, BW = 150, BH = 28, PITCH = 62, TOP = 26;
  var KIND = { wire: 'waits for the wire', logic: 'waits on our own logic' };

  function el(name, attrs, text) {
    var e = document.createElementNS(SVGNS, name);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (text != null) e.textContent = text;
    return e;
  }

  // a long label cut into lines of at most n characters, at spaces
  function lines(text, n) {
    var out = [];
    var cur = '';
    String(text || '').split(' ').forEach(function (w) {
      if (cur && (cur + ' ' + w).length > n) { out.push(cur); cur = w; } else cur = cur ? cur + ' ' + w : w;
    });
    if (cur) out.push(cur);
    return out;
  }

  function draw(host, fsm) {
    var states = fsm.states;
    var row = {};
    states.forEach(function (s, i) { row[s.name] = i; });
    var label = {};
    states.forEach(function (s) { label[s.name] = s.label || s.name.replace(/^STATE_/, ''); });
    var H = TOP + states.length * PITCH + 10;
    var W = 780;
    var svg = el('svg', { viewBox: '0 0 ' + W + ' ' + H, 'class': 'fsm-svg', role: 'img',
      'aria-label': 'State diagram of ' + fsm.module });
    var defs = el('defs', {});
    var mk = el('marker', { id: 'fsm-arrow-' + fsm.module, viewBox: '0 0 10 10', refX: '9', refY: '5', markerWidth: '7',
      markerHeight: '7', orient: 'auto-start-reverse' });
    mk.appendChild(el('path', { d: 'M0 0L10 5L0 10z', 'class': 'fsm-head' }));
    defs.appendChild(mk);
    svg.appendChild(defs);
    var arrow = 'url(#fsm-arrow-' + fsm.module + ')';
    var y = function (i) { return TOP + i * PITCH; };
    // arrows other than loops and the step down: round the left side, nested by their span
    var side = fsm.edges.filter(function (e) { return e.from !== e.to && row[e.to] !== row[e.from] + 1; });
    side.sort(function (a, b) { return Math.abs(row[a.to] - row[a.from]) - Math.abs(row[b.to] - row[b.from]); });
    // each condition is written left of all these arrows, at the height where its arrow leaves
    var outer = BX - 22 - 22 * Math.max(0, side.length - 1) - 8;
    side.forEach(function (e, k) {
      var a = row[e.from], b = row[e.to];
      var off = 22 + 22 * k;
      var y1 = y(a) + BH / 2 + (b > a ? 5 : -5), y2 = y(b) + BH / 2 + (b > a ? -5 : 5);
      var x = BX - off;
      svg.appendChild(el('path', { d: 'M' + BX + ' ' + y1 + ' L' + x + ' ' + y1 + ' L' + x + ' ' + y2 + ' L' + BX + ' ' + y2,
        'class': 'fsm-edge', 'marker-end': arrow }));
      if (x > outer + 8) {
        svg.appendChild(el('path', { d: 'M' + x + ' ' + y1 + ' L' + (outer + 4) + ' ' + y1, 'class': 'fsm-leader' }));
      }
      var t = el('text', { x: outer, y: y1 + 4, 'class': 'fsm-cond', 'text-anchor': 'end' });
      lines(e.cond, 26).forEach(function (ln, j) {
        t.appendChild(el('tspan', { x: outer, dy: j ? 12 : 0 }, ln));
      });
      svg.appendChild(t);
    });
    // the step to the next state, straight down
    fsm.edges.forEach(function (e) {
      var a = row[e.from], b = row[e.to];
      if (b !== a + 1) return;
      var cx = BX + BW / 2;
      svg.appendChild(el('path', { d: 'M' + cx + ' ' + (y(a) + BH) + ' L' + cx + ' ' + y(b), 'class': 'fsm-edge', 'marker-end': arrow }));
      svg.appendChild(el('text', { x: cx + 6, y: y(a) + BH + (PITCH - BH) / 2 + 4, 'class': 'fsm-cond' }, e.cond));
    });
    // the states, and the loops with what they wait for
    states.forEach(function (s, i) {
      var g = el('g', { 'class': 'fsm-state' + (s.wait ? ' fsm-' + s.wait : ''), 'data-state': s.name });
      g.appendChild(el('rect', { x: BX, y: y(i), width: BW, height: BH, rx: 12 }));
      g.appendChild(el('text', { x: BX + BW / 2, y: y(i) + BH / 2 + 5, 'class': 'fsm-name' }, label[s.name]));
      var title = el('title', {}, label[s.name] + ': ' + (s.shows || '') + (s.wait ? '. Waits ' + (s.waits_for || '') : ''));
      g.appendChild(title);
      svg.appendChild(g);
      var loop = fsm.edges.filter(function (e) { return e.from === s.name && e.to === s.name; })[0];
      if (!loop) return;
      var x0 = BX + BW, y0 = y(i);
      svg.appendChild(el('path', { d: 'M' + x0 + ' ' + (y0 + 7) + ' C' + (x0 + 34) + ' ' + (y0 - 6) + ' ' + (x0 + 34) + ' ' +
        (y0 + BH + 6) + ' ' + x0 + ' ' + (y0 + BH - 7), 'class': 'fsm-edge fsm-loop-' + (s.wait || 'none'), 'marker-end': arrow }));
      var tx = x0 + 40;
      var t = el('text', { x: tx, y: y0 + 10, 'class': 'fsm-cond' });
      t.appendChild(el('tspan', { x: tx, dy: 0, 'class': 'fsm-kind fsm-kind-' + (s.wait || 'none') },
        (KIND[s.wait] || 'loops') + ': '));
      t.appendChild(el('tspan', {}, loop.cond));
      lines(s.waits_for, 52).slice(0, 2).forEach(function (ln, j) {
        t.appendChild(el('tspan', { x: tx, dy: j ? 12 : 14, 'class': 'fsm-why' }, ln));
      });
      svg.appendChild(t);
    });
    host.innerHTML = '';
    host.appendChild(svg);
  }

  // lights the state the module is in (or none)
  function light(host, name) {
    Array.prototype.forEach.call(host.querySelectorAll('.fsm-state'), function (g) {
      g.classList.toggle('fsm-now', g.getAttribute('data-state') === name);
    });
  }

  root.EBFsm = { draw: draw, light: light, kinds: KIND };
})(window);
