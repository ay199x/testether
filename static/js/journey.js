/* The journey of one datagram through a core, animated step by step (the stack map page and the
   latency lab). Plain JavaScript. The steps come from static/data/journey.json; the modules and
   their places in the drawing from stack.json (the stage 10 core) and its "fast" section (the
   stage 11 core). Controls: play, pause, one step back, one step on, speed. It starts paused on
   step 1, and never moves faster than one step in 4 seconds. */
(function (root) {
  'use strict';

  var SVGNS = 'http://www.w3.org/2000/svg';
  var LABELS = { preamble: 'Pre', sfd: 'SFD', addresses: 'Eth', ethertype: 'T', ip: 'IP', udp: 'UDP',
    payload: 'hello world', fcs: 'FCS', padding: 'Pad' };
  var WIDTHS = { preamble: 30, sfd: 22, addresses: 34, ethertype: 14, ip: 30, udp: 36, payload: 84, fcs: 32, padding: 28 };
  var SPEEDS = [['slow', 8000], ['normal', 5500], ['quick', 4000]];
  var OFFSET = 260;               // the core's drawing starts this far right; the PC, cable and PHY sit left
  var BOX = [250, 40];

  function el(name, attrs, text) {
    var e = document.createElementNS(SVGNS, name);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (text != null) e.textContent = text;
    return e;
  }

  // the parts the frame shows: the Ethernet header as addresses and type, the preamble with its SFD
  function blocks(parts) {
    var out = [];
    parts.forEach(function (p) {
      if (p === 'preamble') out.push('preamble', 'sfd');
      else if (p === 'addresses') out.push('addresses', 'ethertype');
      else out.push(p);
    });
    return out;
  }

  function Journey(host, opts) {
    this.host = host;
    this.opts = opts;
    this.core = opts.core || 'baseline';
    this.step = 0;
    this.timer = null;
    this.speed = 1;
    this.packet = null;
    this.build();
  }

  Journey.prototype.places = function () {
    var m = {};
    var mods = this.opts.modules[this.core] || [];
    mods.forEach(function (x) { m[x.id] = { x: x.x + OFFSET, y: x.y, w: BOX[0], h: BOX[1], title: x.title, side: x.side, file: x.file }; });
    m.pc = { x: 12, y: 300, w: 150, h: 120, title: 'Your PC' };
    m.cable = { x: 172, y: 640, w: 120, h: 40, title: 'Cable' };
    m.phy_chip = { x: 172, y: 700, w: 120, h: 26, title: 'PHY chip' };
    return m;
  };

  Journey.prototype.build = function () {
    var self = this;
    var esc = this.opts.esc;
    var data = this.opts.journey.cores;
    this.host.innerHTML = '<div class="jr-head"><label>Core <select class="jr-core">' +
      Object.keys(data).map(function (k) { return '<option value="' + k + '">' + esc(data[k].title) + '</option>'; }).join('') +
      '</select></label> <span class="jr-ctl">' +
      '<button type="button" class="small-btn" data-j="start" title="First step">|&lt;</button>' +
      '<button type="button" class="small-btn" data-j="back" title="One step back">&lt;</button>' +
      '<button type="button" class="small-btn" data-j="play">Play</button>' +
      '<button type="button" class="small-btn" data-j="step" title="One step on">&gt;</button>' +
      '<label> Speed <select class="jr-speed">' + SPEEDS.map(function (s, i) {
        return '<option value="' + i + '"' + (i === 1 ? ' selected' : '') + '>' + s[0] + '</option>';
      }).join('') + '</select></label></span></div>' +
      '<div class="jr-figure"><svg class="jr-svg" role="img" aria-label="The journey of one datagram through the core"></svg></div>' +
      '<p class="jr-count" aria-live="polite"></p><p class="jr-cap1"></p><p class="jr-cap2"></p><p class="jr-times"></p>';
    this.svg = this.host.querySelector('.jr-svg');
    if (this.opts.compact) {
      // on the lab page the page's own Core control chooses the core
      this.host.querySelector('.jr-core').parentNode.hidden = true;
      this.host.classList.add('jr-compact');
    }
    this.host.querySelector('.jr-core').value = this.core;
    this.host.querySelector('.jr-core').addEventListener('change', function () { self.setCore(this.value); });
    this.host.querySelector('.jr-speed').addEventListener('change', function () {
      self.speed = Number(this.value);
      if (self.timer) { self.pause(); self.play(); }
    });
    this.host.querySelector('.jr-ctl').addEventListener('click', function (e) {
      var b = e.target.closest('[data-j]');
      if (!b) return;
      var what = b.getAttribute('data-j');
      if (what === 'play') { if (self.timer) self.pause(); else self.play(); return; }
      self.pause();
      if (what === 'start') self.go(0);
      else if (what === 'back') self.go(self.step - 1);
      else if (what === 'step') self.go(self.step + 1);
    });
    this.draw();
  };

  Journey.prototype.setCore = function (core) {
    if (core === this.core) return;
    this.pause();
    this.core = core;
    this.step = 0;
    this.packet = null;
    this.host.querySelector('.jr-core').value = core;
    this.draw();
  };

  // one packet of a stored run on the drawing: under every module the time this packet spent in it
  // and what the reference packet spent there (the median packet of its size in the run, or the
  // same size sent alone: `against`); a module where it lost time stands out, with the cause in
  // words. p is what /api/lab/packet gives.
  Journey.prototype.showTimes = function (p, core, against) {
    if (core && core !== this.core) this.setCore(core);
    this.packet = p;
    this.against = against || (p && p.against) || 'median';
    this.go(this.step);
    this.drawTimes();
  };

  Journey.prototype.drawTimes = function () {
    var g = this.timesLayer;
    if (!g) return;
    while (g.firstChild) g.removeChild(g.firstChild);
    Array.prototype.forEach.call(this.svg.querySelectorAll('.jr-box'), function (b) { b.classList.remove('jr-slow'); });
    var p = this.packet;
    var notes = this.host.querySelector('.jr-times');
    if (!p) { if (notes) notes.textContent = ''; return; }
    var places = this.places();
    var byMod = {};
    var order = [];
    p.rows.forEach(function (r) {
      if (!byMod[r.module]) { byMod[r.module] = []; order.push(r.module); }
      byMod[r.module].push(r);
    });
    var fmt = function (v) { return Math.abs(v) >= 100 ? v.toFixed(0) : v.toFixed(1); };
    var svg = this.svg;
    var slowList = [];
    var against = this.against === 'alone' && p.alone ? 'alone' : 'median';
    var refWord = against === 'alone' ? 'alone' : 'median';
    var vs = function (r) { return (r.vs && r.vs[against]) || { extra_ns: 0, cause: '', ref_fs: null }; };
    order.forEach(function (mod) {
      var pl = places[mod];
      if (!pl) return;
      var rs = byMod[mod];
      var slow = rs.filter(function (r) { return vs(r).extra_ns > 0.5; });
      var mine = rs.map(function (r) { return fmt(r.ns) + ' ns (' + fmt(r.ns / 8) + ' clk)'; }).join(' + ');
      var ref = rs.map(function (r) { var v = vs(r); return v.ref_fs == null ? '?' : fmt(v.ref_fs / 1e6); }).join(' + ');
      g.appendChild(el('text', { x: pl.x + pl.w / 2, y: pl.y + pl.h + 12, 'class': 'jr-time' + (slow.length ? ' jr-time-slow' : '') },
        mine + '  |  ' + refWord + ' ' + ref + ' ns'));
      if (slow.length) {
        var box = svg.querySelector('.jr-box[data-at="' + mod + '"]');
        if (box) box.classList.add('jr-slow');
        slow.forEach(function (r) { slowList.push([mod, vs(r)]); });
        var cause = vs(slow[0]).cause;
        g.appendChild(el('text', { x: pl.x + pl.w / 2, y: pl.y + pl.h + 25, 'class': 'jr-time jr-cause' },
          cause.length > 46 ? cause.slice(0, 44) + '...' : cause));
      }
    });
    if (notes) {
      var than = against === 'alone' ? 'when sent alone' : 'the median packet';
      notes.innerHTML = slowList.length ? '<b>Where packet ' + p.number + ' lost time against ' + than + ':</b> ' + slowList.map(function (x) {
        return x[0] + ', ' + x[1].cause;
      }).map(this.opts.esc).join('; ') + '.' : 'Packet ' + p.number + ' spent about as long as ' + than + ' in every module.';
    }
  };

  Journey.prototype.draw = function () {
    var svg = this.svg;
    var places = this.places();
    var core = this.opts.journey.cores[this.core];
    var waits = {};
    core.steps.forEach(function (s) { if (s.wait) waits[s.at] = true; });
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    svg.setAttribute('viewBox', '0 0 ' + (OFFSET + 910) + ' 750');
    svg.appendChild(el('rect', { x: OFFSET - 8, y: 4, width: 920, height: 742, rx: 6, 'class': 'jr-fpga' }));
    svg.appendChild(el('text', { x: OFFSET + 4, y: 22, 'class': 'jr-zone' }, 'FPGA: ' + core.top));
    var self = this;
    Object.keys(places).forEach(function (id) {
      var p = places[id];
      var g = el('g', { 'class': 'jr-box' + (waits[id] ? ' jr-wait' : '') + (p.side ? ' side-' + p.side : '') + (id === 'pc' ? ' jr-pc' : ''), 'data-at': id });
      g.appendChild(el('rect', { x: p.x, y: p.y, width: p.w, height: p.h, rx: 3 }));
      g.appendChild(el('text', { x: p.x + p.w / 2, y: p.y + (id === 'pc' ? 22 : p.h / 2 + 5) }, p.title));
      if (waits[id]) g.appendChild(el('text', { x: p.x + p.w - 6, y: p.y + 13, 'class': 'jr-wait-tag' }, 'holds a whole frame'));
      svg.appendChild(g);
    });
    // the cable runs from the PC to the PHY chip, the PHY chip to the pins at the bottom of the core
    svg.appendChild(el('path', { d: 'M162 400 L232 400 L232 640', 'class': 'jr-wire' }));
    svg.appendChild(el('path', { d: 'M292 713 L' + (places.phy ? places.phy.x : OFFSET + 325) + ' 713', 'class': 'jr-wire' }));
    this.marks = el('g', { 'class': 'jr-marks' });
    svg.appendChild(this.marks);
    this.timesLayer = el('g', { 'class': 'jr-times-layer' });
    svg.appendChild(this.timesLayer);
    this.frame = el('g', { 'class': 'jr-frame' });
    svg.appendChild(this.frame);
    this.go(this.step);
    this.drawTimes();
  };

  // where the frame sits for a step: above its place's box, centred
  Journey.prototype.spot = function (s, width) {
    var p = this.places()[s.at] || this.places().pc;
    var x = p.x + p.w / 2 - width / 2;
    var y = s.at === 'pc' ? p.y + 40 : p.y - 22;
    if (s.at === 'cable') { x = p.x + p.w / 2 - width / 2; y = s.side === 'tx' ? p.y + 6 : p.y - 26; }
    return [Math.max(4, x), Math.max(4, y)];
  };

  Journey.prototype.go = function (n) {
    var core = this.opts.journey.cores[this.core];
    var steps = core.steps;
    this.step = Math.max(0, Math.min(steps.length - 1, n));
    var s = steps[this.step];
    var parts = blocks(s.parts);
    var width = parts.reduce(function (a, p) { return a + (WIDTHS[p] || 30) + 2; }, 0);
    // the frame: one block per part, in the packet walk's colours
    var g = this.frame;
    while (g.firstChild) g.removeChild(g.firstChild);
    var x = 0;
    parts.forEach(function (p) {
      var w = WIDTHS[p] || 30;
      g.appendChild(el('rect', { x: x, y: 0, width: w, height: 18, rx: 2, 'class': 'jr-part f-' + p }));
      g.appendChild(el('text', { x: x + w / 2, y: 13, 'class': 'jr-part-label' }, LABELS[p] || p));
      x += w + 2;
    });
    var at = this.spot(s, width);
    g.setAttribute('transform', 'translate(' + at[0] + ' ' + at[1] + ')');
    // the place of this step stands out
    Array.prototype.forEach.call(this.svg.querySelectorAll('.jr-box'), function (b) {
      b.classList.toggle('jr-here', b.getAttribute('data-at') === s.at);
    });
    // T1 and T2 at the pins
    var m = this.marks;
    while (m.firstChild) m.removeChild(m.firstChild);
    var self = this;
    steps.forEach(function (st, i) {
      if (!st.mark || (i > self.step && !self.opts.compact)) return;
      var p = self.places()[st.at];
      if (!p) return;
      var mx = st.mark === 't1' ? p.x - 4 : p.x + p.w + 4;
      // with a packet's times under the boxes, the marks go above them
      var my = self.packet ? p.y - 6 : p.y + p.h + 16;
      m.appendChild(el('text', { x: mx, y: my, 'class': 'jr-mark', 'text-anchor': st.mark === 't1' ? 'start' : 'end' },
        st.mark.toUpperCase() + markTime(self.packet, st.mark)));
    });
    this.host.querySelector('.jr-count').textContent = 'Step ' + (this.step + 1) + ' of ' + steps.length +
      (s.wait ? ': the frame waits here until its last byte is in' : '');
    this.host.querySelector('.jr-cap1').textContent = s.caption[0];
    this.host.querySelector('.jr-cap2').textContent = s.caption[1] || '';
  };

  // T1 is where the lab's clock starts for a packet; T2 carries the packet's first in to first out
  function markTime(p, mark) {
    if (!p || mark !== 't2') return '';
    var d = (p.times.fo - p.times.fi) / 1e6;
    return ' = T1 + ' + (d >= 100 ? d.toFixed(1) : d.toFixed(3)) + ' ns';
  }

  Journey.prototype.play = function () {
    var self = this;
    var steps = this.opts.journey.cores[this.core].steps;
    if (this.step >= steps.length - 1) this.go(0);
    this.host.querySelector('[data-j=play]').textContent = 'Pause';
    this.timer = setInterval(function () {
      if (self.step >= steps.length - 1) { self.pause(); return; }
      self.go(self.step + 1);
    }, SPEEDS[this.speed][1]);
  };

  Journey.prototype.pause = function () {
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
    var b = this.host.querySelector('[data-j=play]');
    if (b) b.textContent = 'Play';
  };

  root.EBJourney = Journey;
  root.EBJourneyParts = { blocks: blocks, labels: LABELS, widths: WIDTHS, offset: OFFSET };
})(window);
