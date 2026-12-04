/* Timing diagrams. One renderer draws both the waveform of a run (from a parsed VCD) and the
   small diagrams written in lessons as ```wave blocks (format in docs/LESSON_STYLE.md). */
(function (root) {
  'use strict';

  var RH = 30;        // row height
  var AXIS = 22;      // time labels under the rows
  var UNITS = { fs: 1e-6, ps: 1e-3, ns: 1, us: 1e3, ms: 1e6, s: 1e9 };
  var esc = function (s) { return root.EBEscape ? root.EBEscape(s) : String(s); };

  function unitNs(ts) {
    var m = /^(\d+)\s*(fs|ps|ns|us|ms|s)$/.exec(ts || '1ns');
    return m ? parseInt(m[1], 10) * UNITS[m[2]] : 1;
  }

  function trim(x) { return String(Math.round(x * 1000) / 1000); }

  function fmtTime(ns) {
    var a = Math.abs(ns);
    if (a >= 1e6) return trim(ns / 1e6) + ' ms';
    if (a >= 1e3) return trim(ns / 1e3) + ' us';
    return trim(ns) + ' ns';
  }

  function fmtVal(v, width, text) {
    if (v == null) return '';
    if (text || width === 1) return v;
    var first = v.charAt(0);
    var fill = (first === 'x' || first === 'z') ? first : '0';
    var s = v;
    while (s.length < width) s = fill + s;
    if (s.length > width) s = s.slice(s.length - width);
    while (s.length % 4) s = '0' + s;
    var hex = '';
    for (var i = 0; i < s.length; i += 4) {
      var nib = s.slice(i, i + 4);
      hex += nib.indexOf('x') >= 0 ? 'x' : nib.indexOf('z') >= 0 ? 'z' : parseInt(nib, 2).toString(16);
    }
    return hex;
  }

  // index of the last change at or before time t, or -1
  function at(ch, t) {
    var lo = 0;
    var hi = ch.length - 1;
    var ans = -1;
    while (lo <= hi) {
      var mid = (lo + hi) >> 1;
      if (ch[mid][0] <= t) { ans = mid; lo = mid + 1; } else hi = mid - 1;
    }
    return ans;
  }

  /* ---- the lesson format --------------------------------------------------------------- */
  // name  wave  [labels...]     one signal per line; each character is one clock cycle
  //   0 1 x z   a level          .   the previous value again
  //   =         a bus value; the next label is written inside it
  //   p n       a clock that rises (p) or falls (n) at the start of the cycle
  function parseWaveText(src) {
    var signals = [];
    var cycles = 0;
    var errors = [];
    String(src || '').replace(/\r\n?/g, '\n').split('\n').forEach(function (line, n) {
      var t = line.replace(/\s+#.*$/, '').trim();
      if (!t || t.charAt(0) === '#') return;
      var parts = t.split(/\s+/);
      if (parts.length < 2) { errors.push('line ' + (n + 1) + ': a name and a wave are needed'); return; }
      var name = parts[0];
      var wave = parts[1];
      var labels = parts.slice(2);
      var isBus = wave.indexOf('=') >= 0;
      var isClock = /^[pn]/.test(wave);
      var ch = [];
      var prev = null;
      var li = 0;
      for (var i = 0; i < wave.length; i++) {
        var c = wave.charAt(i);
        var t0 = i * 2;
        if (c === '.') {
          if (prev === 'p' || prev === 'n') {
            ch.push([t0, prev === 'p' ? '1' : '0']);
            ch.push([t0 + 1, prev === 'p' ? '0' : '1']);
          }
          continue;
        }
        if (c === 'p' || c === 'n') {
          ch.push([t0, c === 'p' ? '1' : '0']);
          ch.push([t0 + 1, c === 'p' ? '0' : '1']);
          prev = c;
        } else if (c === '=') {
          ch.push([t0, labels[li] != null ? labels[li] : '']);
          li++;
          prev = c;
        } else if (/[01xz]/.test(c)) {
          ch.push([t0, c]);
          prev = c;
        } else {
          errors.push('line ' + (n + 1) + ": '" + c + "' is not a wave character");
          return;
        }
      }
      cycles = Math.max(cycles, wave.length);
      signals.push({ name: name, short: name, scope: '', depth: 0, width: isBus ? 2 : 1,
        text: isBus, clock: isClock, ch: ch });
    });
    return { wave: { timescale: '1ns', end: Math.max(2, cycles * 2), signals: signals, cycleUnits: 2 },
      errors: errors };
  }

  /* ---- the viewer ------------------------------------------------------------------------ */
  function EBWave(host, opts) {
    this.opts = opts || {};
    this.host = host;
    this.wave = null;
    this.rows = [];
    this.chosen = null;
    this.cursor = null;
    var still = !!this.opts.still;
    host.innerHTML =
      (still ? '' : '<div class="wv-bar">' +
        '<button type="button" class="small-btn" data-act="fit">Fit</button>' +
        '<button type="button" class="small-btn" data-act="out" aria-label="Zoom out">&minus;</button>' +
        '<button type="button" class="small-btn" data-act="in" aria-label="Zoom in">+</button>' +
        '<button type="button" class="small-btn" data-act="pick" aria-expanded="false">Choose signals</button>' +
        '<span class="wv-info"></span></div><div class="wv-pick" hidden></div>') +
      '<div class="wv-body"><div class="wv-groups"></div><div class="wv-names"></div>' +
      '<div class="wv-plot"><canvas></canvas></div></div><p class="wv-empty"></p>';
    this.bar = host.querySelector('.wv-bar');
    this.info = host.querySelector('.wv-info');
    this.pick = host.querySelector('.wv-pick');
    this.body = host.querySelector('.wv-body');
    this.groups = host.querySelector('.wv-groups');
    this.names = host.querySelector('.wv-names');
    this.plot = host.querySelector('.wv-plot');
    this.canvas = host.querySelector('canvas');
    this.empty = host.querySelector('.wv-empty');
    if (!still) this.bind();
    var self = this;
    if (root.ResizeObserver) new ResizeObserver(function () { self.draw(); }).observe(this.plot);
    else root.addEventListener('resize', function () { self.draw(); });
  }

  EBWave.prototype.bind = function () {
    var self = this;
    this.bar.addEventListener('click', function (e) {
      var act = e.target.getAttribute('data-act');
      if (!act || !self.wave) return;
      if (act === 'fit') self.fit();
      else if (act === 'in') self.zoom(0.5);
      else if (act === 'out') self.zoom(2);
      else if (act === 'pick') {
        self.pick.hidden = !self.pick.hidden;
        e.target.setAttribute('aria-expanded', self.pick.hidden ? 'false' : 'true');
      }
    });
    this.pick.addEventListener('change', function (e) {
      var name = e.target.getAttribute('data-name');
      if (!name) return;
      self.chosen[name] = e.target.checked;
      self.pickRows();
      self.draw();
    });
    var drag = null;
    this.canvas.addEventListener('mousedown', function (e) {
      drag = { x: e.clientX, t0: self.t0, t1: self.t1 };
    });
    root.addEventListener('mouseup', function () { drag = null; });
    this.canvas.addEventListener('mousemove', function (e) {
      if (!self.wave) return;
      var box = self.canvas.getBoundingClientRect();
      var span = self.t1 - self.t0;
      if (drag) {
        var shift = (drag.x - e.clientX) / box.width * (drag.t1 - drag.t0);
        var t0 = Math.max(0, Math.min(drag.t0 + shift, self.end - (drag.t1 - drag.t0)));
        self.t0 = t0;
        self.t1 = t0 + (drag.t1 - drag.t0);
      }
      self.cursor = self.t0 + (e.clientX - box.left) / box.width * span;
      self.draw();
    });
    this.canvas.addEventListener('dblclick', function () { if (self.wave) self.fit(); });
    this.canvas.addEventListener('wheel', function (e) {
      if (!self.wave || !e.ctrlKey) return;
      e.preventDefault();
      var box = self.canvas.getBoundingClientRect();
      self.zoom(e.deltaY > 0 ? 1.25 : 0.8, (e.clientX - box.left) / box.width);
    }, { passive: false });
  };

  EBWave.prototype.setData = function (wave) {
    var ok = wave && wave.signals && wave.signals.length;
    // a net seen from two scopes is sent once; the second copy names the first by index
    if (ok) wave.signals.forEach(function (s) { if (s.alias != null) s.ch = wave.signals[s.alias].ch; });
    this.wave = ok ? wave : null;
    this.body.hidden = !ok;
    if (this.bar) this.bar.hidden = !ok;
    if (this.pick) this.pick.hidden = true;
    this.empty.hidden = !!ok;
    if (!ok) {
      this.empty.textContent = this.opts.emptyText ||
        'No waveform. A testbench draws one with $dumpfile("dump.vcd") and $dumpvars(0, tb).';
      return;
    }
    this.unit = wave.cycleUnits ? 0 : unitNs(wave.timescale);
    this.end = Math.max(wave.end, 1);
    this.cursor = null;
    var known = {};
    wave.signals.forEach(function (s) { known[s.name] = true; });
    var keep = this.chosen && Object.keys(this.chosen).some(function (n) { return known[n] && this.chosen[n]; }, this);
    if (!keep) {
      var chosen = {};
      if (wave['default'] && wave['default'].length) {
        // Submit's diagram: the rows it names (inputs, Yours, Ref, Mismatch); the rest stay in the chooser
        wave['default'].forEach(function (n) { chosen[n] = true; });
      } else {
        var minDepth = Math.min.apply(null, wave.signals.map(function (s) { return s.depth; }));
        wave.signals.forEach(function (s) { chosen[s.name] = s.depth === minDepth; });
      }
      this.chosen = chosen;
    }
    this.findClock();
    if (this.pick) this.buildPicker();
    this.pickRows();
    this.fit();
    if (this.opts.still) return;
    if (wave.start != null) this.openAt(wave.start);
    else this.startWindow();
  };

  // opens a window with time t a quarter of the way in: the first mismatch of a Submit
  EBWave.prototype.openAt = function (t) {
    var W = this.plot.clientWidth || 800;
    var k = Math.max(8, Math.floor(W / 25));
    var t1 = this.end;
    this.rows.forEach(function (s) {
      var i = Math.max(0, at(s.ch, t));
      if (i + k < s.ch.length) t1 = Math.min(t1, s.ch[i + k][0]);
    });
    var span = Math.max(t1 - t, 2);
    if (this.edges && this.edges.length > 2) span = Math.max(span, 8 * (this.edges[2] - this.edges[1]));
    span = Math.min(span, this.end);
    var t0 = Math.max(0, Math.min(t - span / 4, this.end - span));
    this.t0 = t0;
    this.t1 = t0 + span;
    this.draw();
  };

  // A long run drawn whole is a grey smear. Start on the first stretch instead, where the
  // busiest visible signal changes about once every 25 pixels; Fit shows the whole run.
  EBWave.prototype.startWindow = function () {
    var W = this.plot.clientWidth || 800;
    var k = Math.max(8, Math.floor(W / 25));
    var t = this.end;
    this.rows.forEach(function (s) {
      if (s.ch.length > k) t = Math.min(t, s.ch[k][0]);
    });
    if (this.edges && this.edges.length > 2) {
      // never fewer than a few clock periods
      t = Math.max(t, this.edges[Math.min(this.edges.length - 1, 6)]);
    }
    if (t < this.end) {
      this.t0 = 0;
      this.t1 = Math.max(t, 2);
      this.partial = true;
      this.draw();
    }
  };

  // grid lines follow the rising edges of the clock when there is one
  EBWave.prototype.findClock = function () {
    var w = this.wave;
    this.edges = null;
    if (w.cycleUnits) {
      var e = [];
      for (var t = 0; t <= w.end; t += w.cycleUnits) e.push(t);
      this.edges = e;
      return;
    }
    var best = null;
    w.signals.forEach(function (s) {
      if (s.width !== 1 || !/^(clk|clock)$|_clk$|^clk_/i.test(s.short)) return;
      if (!best || s.depth < best.depth) best = s;
    });
    if (!best) return;
    var edges = [];
    for (var i = 1; i < best.ch.length; i++) {
      if (best.ch[i][1] === '1' && best.ch[i - 1][1] === '0') edges.push(best.ch[i][0]);
    }
    if (edges.length >= 2) this.edges = edges;
  };

  EBWave.prototype.buildPicker = function () {
    var html = '';
    var scope = null;
    var chosen = this.chosen;
    this.wave.signals.forEach(function (s) {
      if (s.scope !== scope) {
        if (scope !== null) html += '</div>';
        scope = s.scope;
        html += '<div class="wv-scope"><strong>' + esc(scope) + '</strong>';
      }
      html += '<label><input type="checkbox" data-name="' + esc(s.name) + '"' +
        (chosen[s.name] ? ' checked' : '') + '> ' + esc(s.short) +
        (s.width > 1 && !s.text ? ' [' + s.width + ']' : '') + '</label>';
    });
    this.pick.innerHTML = html + '</div>';
  };

  // within a scope: clocks first, then resets, then the rest in the order the file gives
  function rank(s) {
    if (/^(clk|clock)$|_clk$|^clk_/i.test(s.short)) return 0;
    if (/^(rst|reset|arst)(_n)?$|_rst$|^rst_/i.test(s.short)) return 1;
    return 2;
  }

  EBWave.prototype.pickRows = function () {
    var chosen = this.chosen;
    var order = {};
    this.wave.signals.forEach(function (s, i) { order[s.name] = i; });
    this.rows = this.wave.signals.filter(function (s) { return chosen[s.name]; });
    if (!this.wave.cycleUnits) {
      this.rows.sort(function (a, b) {
        if (a.scope !== b.scope) return order[a.name] - order[b.name];
        return rank(a) - rank(b) || order[a.name] - order[b.name];
      });
    }
    var html = '<div class="wv-axis-space"></div>';
    var groups = '';
    var still = !!this.opts.still;
    this.rows.forEach(function (s) {
      html += '<div class="wv-name' + (s.mismatch ? ' wv-bad' : '') + '" title="' + esc(s.name) + '">' + esc(s.short) +
        (still ? '' : '<span class="wv-v"></span>') + '</div>';
    });
    // one bracket per scope, labelled with the last part of its name
    var start = 0;
    var many = this.rows.some(function (s) { return s.scope !== this.rows[0].scope; }, this);
    for (var i = 1; i <= this.rows.length; i++) {
      if (i === this.rows.length || this.rows[i].scope !== this.rows[start].scope) {
        var label = (this.rows[start].scope || '').split('.').pop();
        if (label && label !== 'Mismatch' && (many || !still)) {
          groups += '<div class="wv-group" style="top:' + (6 + start * RH + 4) + 'px;height:' +
            ((i - start) * RH - 8) + 'px"><span>' + esc(label) + '</span></div>';
        }
        start = i;
      }
    }
    this.groups.innerHTML = groups;
    this.groups.style.display = groups ? '' : 'none';
    this.names.innerHTML = html;
  };

  EBWave.prototype.fit = function () {
    this.t0 = 0;
    this.t1 = this.end;
    this.draw();
  };

  EBWave.prototype.zoom = function (factor, anchor) {
    var span = this.t1 - this.t0;
    var next = Math.max(Math.min(span * factor, this.end), this.end / 1e6, 2);
    var a = anchor == null ? 0.5 : anchor;
    var centre = this.t0 + span * a;
    var t0 = Math.max(0, Math.min(centre - next * a, this.end - next));
    this.t0 = t0;
    this.t1 = t0 + next;
    this.draw();
  };

  EBWave.prototype.label = function (t) {
    if (this.wave.cycleUnits) return String(Math.round(t / this.wave.cycleUnits));
    return fmtTime(t * this.unit);
  };

  EBWave.prototype.draw = function () {
    if (!this.wave) return;
    var W = this.plot.clientWidth;
    if (W <= 0) return;
    var rows = this.rows;
    var H = 6 + rows.length * RH + AXIS;
    var dpr = root.devicePixelRatio || 1;
    var cv = this.canvas;
    cv.width = Math.round(W * dpr);
    cv.height = Math.round(H * dpr);
    cv.style.width = W + 'px';
    cv.style.height = H + 'px';
    var g = cv.getContext('2d');
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, W, H);

    var cs = getComputedStyle(this.host);
    var grid = cs.getPropertyValue('--wave-grid').trim() || '#e1e1e1';
    var muted = cs.getPropertyValue('--muted').trim() || '#aaaaaa';
    var xfill = cs.getPropertyValue('--wave-x').trim() || '#c8c8c8';
    var label = cs.getPropertyValue('--wave-label').trim() || '#0041c4';
    var bad = cs.getPropertyValue('--wave-bad').trim() || '#ff6666';
    var cursorColour = cs.getPropertyValue('--bar-hover').trim() || '#0288d1';
    var t0 = this.t0;
    var t1 = this.t1;
    var span = t1 - t0;
    var PADX = 4;
    var PW = W - 2 * PADX;
    function X(t) { return PADX + (t - t0) / span * PW; }
    var plotBottom = 6 + rows.length * RH;

    // grid: one dotted line per clock period, labels spaced at least 44px apart
    var lines = [];
    if (this.edges) {
      var k = Math.max(0, at(this.edges, t0));
      for (; k < this.edges.length && this.edges[k] <= t1; k++) if (this.edges[k] >= t0) lines.push(this.edges[k]);
      if (lines.length > PW / 5) lines = [];
    }
    if (!lines.length) {
      var raw = span / Math.max(2, Math.floor(PW / 70));
      var pow = Math.pow(10, Math.floor(Math.log(raw) / Math.LN10));
      var step = pow * 10;
      [1, 2, 5].some(function (q) { if (q * pow >= raw) { step = q * pow; return true; } return false; });
      for (var tk = Math.ceil(t0 / step) * step; tk <= t1; tk += step) lines.push(tk);
    }
    g.lineWidth = 1;
    g.strokeStyle = grid;
    g.setLineDash([1, 3]);
    g.font = '11px Arial, Helvetica, sans-serif';
    g.textBaseline = 'middle';
    g.textAlign = 'center';
    g.fillStyle = muted;
    var lastLabel = -1e9;
    for (var li = 0; li < lines.length; li++) {
      var gx = Math.round(X(lines[li])) + 0.5;
      g.beginPath(); g.moveTo(gx, 2); g.lineTo(gx, plotBottom); g.stroke();
      if (gx - lastLabel >= 44) {
        var txt = this.label(lines[li]);
        var half = g.measureText(txt).width / 2;
        if (gx + half <= W) {
          g.fillText(txt, Math.max(gx, half), plotBottom + AXIS / 2 + 1);
          lastLabel = gx;
        }
      }
    }
    g.setLineDash([]);
    g.textAlign = 'left';

    var hatch = g.createPattern((function () {
      var c = document.createElement('canvas');
      c.width = 6; c.height = 6;
      var h = c.getContext('2d');
      h.strokeStyle = xfill; h.lineWidth = 1;
      h.beginPath(); h.moveTo(0, 6); h.lineTo(6, 0); h.stroke();
      return c;
    })(), 'repeat');

    g.font = '12px Arial, Helvetica, sans-serif';
    var dropped = 0;   // bus values too wide for their cell; a lesson diagram should have none
    for (var r = 0; r < rows.length; r++) {
      var sig = rows[r];
      var ch = sig.ch;
      var top = 6 + r * RH + 6;
      var bot = 6 + (r + 1) * RH - 6;
      var mid = (top + bot) / 2;
      var bus = sig.width > 1;
      var k2 = at(ch, t0);
      var prev = k2 > 0 ? ch[k2 - 1][1] : null;
      var dense = null;
      if (k2 < 0) k2 = 0;
      for (; k2 < ch.length && ch[k2][0] < t1; k2++) {
        var v = ch[k2][1];
        var a = Math.max(ch[k2][0], t0);
        var b = k2 + 1 < ch.length ? Math.min(ch[k2 + 1][0], t1) : t1;
        if (b <= a) { prev = v; continue; }
        var xa = X(a);
        var xb = X(b);
        if (xb - xa < (bus ? 3 : 1.5)) {
          if (dense) dense[1] = xb; else dense = [xa, xb];
          prev = v;
          continue;
        }
        if (dense) { g.fillStyle = '#888888'; g.fillRect(dense[0], top, Math.max(1, dense[1] - dense[0]), bot - top); dense = null; }
        var isX = !sig.text && v.indexOf('x') >= 0 || v === 'x';
        var isZ = !isX && (!sig.text && v.indexOf('z') >= 0 || v === 'z');
        var startsHere = ch[k2][0] >= t0;
        var s2 = Math.min(3, (xb - xa) / 2);
        g.strokeStyle = '#000000';
        g.lineWidth = 1;
        if (bus) {
          g.beginPath();
          g.moveTo(xa, mid); g.lineTo(xa + s2, top); g.lineTo(xb - s2, top); g.lineTo(xb, mid);
          g.lineTo(xb - s2, bot); g.lineTo(xa + s2, bot); g.closePath();
          if (isX) { g.fillStyle = hatch; g.fill(); }
          g.stroke();
          if (!isX) {
            var text = isZ ? 'z' : fmtVal(v, sig.width, sig.text);
            var tw = g.measureText(text).width;
            if (xb - xa > tw + 8) { g.fillStyle = '#000000'; g.fillText(text, xa + (xb - xa - tw) / 2, mid + 0.5); }
            else if (text) {
              // a label that does not fit at 12px gets one more chance at 10px before it is dropped
              g.font = '10px Arial, Helvetica, sans-serif';
              tw = g.measureText(text).width;
              if (xb - xa > tw + 5) { g.fillStyle = '#000000'; g.fillText(text, xa + (xb - xa - tw) / 2, mid + 0.5); }
              else dropped++;
              g.font = '12px Arial, Helvetica, sans-serif';
            }
          }
        } else {
          var y = v === '1' ? top : v === '0' ? bot : mid;
          if (isX) { g.fillStyle = hatch; g.fillRect(xa, top, xb - xa, bot - top); }
          g.beginPath();
          if (prev !== null && prev !== v && startsHere) {
            var py = prev === '1' ? top : prev === '0' ? bot : mid;
            var e2 = Math.min(1.5, (xb - xa) / 3);
            g.moveTo(xa - e2, py);
            g.lineTo(xa + e2, y);
            g.lineTo(xb, y);
          } else {
            g.moveTo(xa, y);
            g.lineTo(xb, y);
          }
          g.strokeStyle = isZ ? label : sig.mismatch ? bad : '#000000';
          if (sig.mismatch && v === '1') {
            g.fillStyle = bad;
            g.globalAlpha = 0.25;
            g.fillRect(xa, top, xb - xa, bot - top);
            g.globalAlpha = 1;
          }
          g.lineWidth = sig.mismatch ? 2 : 1;
          g.stroke();
          g.lineWidth = 1;
        }
        prev = v;
      }
      if (dense) { g.fillStyle = '#888888'; g.fillRect(dense[0], top, Math.max(1, dense[1] - dense[0]), bot - top); }
    }

    this.host.setAttribute('data-dropped', String(dropped));
    if (this.opts.still) return;
    var values = this.names.querySelectorAll('.wv-v');
    var cur = this.cursor;
    if (cur != null && cur >= t0 && cur <= t1) {
      var cx = Math.round(X(cur)) + 0.5;
      g.strokeStyle = cursorColour;
      g.lineWidth = 1;
      g.beginPath(); g.moveTo(cx, 0); g.lineTo(cx, plotBottom); g.stroke();
    }
    for (var i = 0; i < rows.length; i++) {
      var idx = cur == null ? -1 : at(rows[i].ch, cur);
      if (values[i]) values[i].textContent = idx < 0 ? '' : fmtVal(rows[i].ch[idx][1], rows[i].width, rows[i].text);
    }
    if (this.info) {
      var whole = t0 <= 0 && t1 >= this.end;
      this.info.textContent = (cur != null ? 'Cursor at ' + this.label(cur) + '. ' : '') +
        this.label(t0) + ' to ' + this.label(t1) + (whole ? '' : ' of ' + this.label(this.end)) +
        '. Drag to pan, Ctrl + wheel to zoom' + (whole ? '.' : ', Fit to see the whole run.') +
        (this.wave.truncated ? ' The waveform was cut short because it was very large.' : '');
    }
  };

  // The narrowest plot in which every bus value of a whole-run diagram keeps its label at the
  // 10px size: draw() drops a label whose cell is not wider than the text plus 5px.
  EBWave.prototype.minPlotWidth = function () {
    var span = this.t1 - this.t0;
    if (!this.wave || span <= 0) return 0;
    var g = this.canvas.getContext('2d');
    g.font = '10px Arial, Helvetica, sans-serif';
    var need = 0;
    this.rows.forEach(function (sig) {
      if (sig.width <= 1) return;
      var ch = sig.ch;
      for (var k = 0; k < ch.length; k++) {
        var v = ch[k][1];
        var a = ch[k][0];
        var b = k + 1 < ch.length ? ch[k + 1][0] : span;
        var isX = !sig.text && v.indexOf('x') >= 0 || v === 'x';
        if (b <= a || isX) continue;
        var text = v === 'z' ? 'z' : fmtVal(v, sig.width, sig.text);
        if (text) need = Math.max(need, (g.measureText(text).width + 6) * span / (b - a));
      }
    });
    return need ? Math.ceil(need) + 8 : 0;
  };

  // draws every ```wave block inside an element (they come out of the Markdown renderer)
  function renderBlocks(container) {
    var blocks = container.querySelectorAll('.lesson-wave[data-src]:not(.drawn)');
    Array.prototype.forEach.call(blocks, function (el) {
      var parsed = parseWaveText(el.getAttribute('data-src'));
      el.classList.add('drawn');
      if (parsed.errors.length) {
        el.innerHTML = '<p class="wave-error">' + esc(parsed.errors.join('; ')) + '</p>';
        return;
      }
      // about 46 px per cycle and room for the names, never wider than the column. In a narrow
      // column the plot keeps the width its labels need and the box scrolls sideways.
      var cycles = Math.round(parsed.wave.end / parsed.wave.cycleUnits);
      el.style.width = 'min(100%, ' + (130 + 46 * cycles) + 'px)';
      var w = new EBWave(el, { still: true });
      w.setData(parsed.wave);
      var need = w.minPlotWidth();
      if (need) w.plot.style.minWidth = need + 'px';
    });
  }

  root.EBWave = EBWave;
  root.EBWaveText = { parse: parseWaveText, render: renderBlocks };
  root.EBWaveFormat = { fmtVal: fmtVal, fmtTime: fmtTime, unitNs: unitNs, at: at };
})(typeof window !== 'undefined' ? window : globalThis);
