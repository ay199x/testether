/* The latency lab's plots, drawn on canvas: the histogram (a linear or a logarithmic count axis,
   the bin width stated), the percentile curve on an axis of nines, delay against packet number,
   and delay against frame size with its fitted line. Each takes one or two series:
   {label, color, values (ns, in packet order), sizes}. Plain JavaScript. */
(function (root) {
  'use strict';

  var PL = 64, PR = 14, PT = 12, PB = 40;
  var NINES = [[0, '0'], [Math.log10(2), '50'], [1, '90'], [2, '99'], [3, '99.9'], [4, '99.99'], [5, '99.999']];

  function setup(cv, height) {
    var dpr = window.devicePixelRatio || 1;
    var W = Math.max(320, cv.parentNode.clientWidth - 2);
    var H = height || 280;
    cv.width = Math.round(W * dpr);
    cv.height = Math.round(H * dpr);
    cv.style.width = W + 'px';
    cv.style.height = H + 'px';
    var g = cv.getContext('2d');
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, W, H);
    g.font = '11px Arial, sans-serif';
    return { g: g, W: W, H: H, PW: W - PL - PR, PH: H - PT - PB };
  }

  function niceStep(span, n) {
    var raw = span / Math.max(1, n);
    var p = Math.pow(10, Math.floor(Math.log10(raw || 1)));
    var f = raw / p;
    return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p;
  }

  function fmt(v) {
    var a = Math.abs(v);
    if (a >= 10000) return Math.round(v).toLocaleString('en-US');
    if (a >= 100) return v.toFixed(0);
    if (a >= 10) return v.toFixed(1);
    return v.toFixed(2);
  }

  function axes(c, x0, x1, y0, y1, xlabel, ylabel, xticks, yticks) {
    var g = c.g;
    g.strokeStyle = '#999999';
    g.lineWidth = 1;
    g.beginPath(); g.moveTo(PL, PT); g.lineTo(PL, PT + c.PH); g.lineTo(PL + c.PW, PT + c.PH); g.stroke();
    g.fillStyle = '#555555';
    g.textAlign = 'center';
    (xticks || []).forEach(function (t) {
      var x = PL + c.PW * (t[0] - x0) / ((x1 - x0) || 1);
      g.fillText(t[1], x, PT + c.PH + 15);
      g.strokeStyle = '#e1e1e1';
      g.beginPath(); g.moveTo(x, PT); g.lineTo(x, PT + c.PH); g.stroke();
    });
    g.fillText(xlabel, PL + c.PW / 2, c.H - 6);
    g.textAlign = 'right';
    (yticks || []).forEach(function (t) {
      var y = PT + c.PH - c.PH * (t[0] - y0) / ((y1 - y0) || 1);
      g.fillText(t[1], PL - 6, y + 4);
      g.strokeStyle = '#eeeeee';
      g.beginPath(); g.moveTo(PL, y); g.lineTo(PL + c.PW, y); g.stroke();
    });
    g.save();
    g.translate(12, PT + c.PH / 2);
    g.rotate(-Math.PI / 2);
    g.textAlign = 'center';
    g.fillText(ylabel, 0, 0);
    g.restore();
  }

  function ticks(lo, hi, n) {
    var step = niceStep(hi - lo, n);
    var out = [];
    for (var v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) out.push([v, fmt(v)]);
    return out;
  }

  function empty(c, text) {
    c.g.fillStyle = '#555555';
    c.g.font = '14px Arial, sans-serif';
    c.g.fillText(text, 20, 40);
  }

  // the finest step between two different delays: no bin is narrower than it
  function resolution(series) {
    var res = Infinity;
    series.forEach(function (s) {
      var v = s.values.slice().sort(function (a, b) { return a - b; });
      for (var i = 1; i < v.length; i++) {
        var d = v[i] - v[i - 1];
        if (d > 1e-9 && d < res) res = d;
      }
    });
    return res === Infinity ? 1 : res;
  }

  function histogram(cv, series, opts) {
    var c = setup(cv, 280);
    var all = [];
    series.forEach(function (s) { all = all.concat(s.values); });
    if (!all.length) { empty(c, 'No packets to draw.'); return null; }
    var lo = Math.min.apply(null, all);
    var hi = Math.max.apply(null, all);
    var res = resolution(series);
    var width = Math.max(niceStep(Math.max(hi - lo, 8), 60), res);
    lo = Math.floor(lo / width) * width;
    var bins = Math.max(1, Math.ceil((hi - lo) / width + 1e-9));
    if (bins > 400) { width = niceStep(hi - lo, 300); bins = Math.ceil((hi - lo) / width + 1e-9); }
    var counts = series.map(function (s) {
      var cnt = [];
      for (var i = 0; i < bins; i++) cnt.push(0);
      s.values.forEach(function (v) { cnt[Math.min(bins - 1, Math.floor((v - lo) / width))] += 1; });
      return cnt;
    });
    var top = 1;
    counts.forEach(function (cnt) { cnt.forEach(function (n) { if (n > top) top = n; }); });
    var log = opts && opts.log;
    var yv = function (n) { return log ? (n > 0 ? Math.log10(n) + 1 : 0) : n; };
    var ytop = yv(top);
    var yt = log ? [[1, '1'], [2, '10'], [3, '100'], [4, '1,000'], [5, '10,000'], [6, '100,000']].filter(function (t) { return t[0] <= ytop + 1e-9; })
      : ticks(0, top, 4);
    axes(c, lo, lo + bins * width, 0, ytop, 'delay, ns (' + (opts && opts.what || '') + ')', log ? 'packets (log)' : 'packets',
      ticks(lo, lo + bins * width, 6), yt);
    var bw = c.PW / bins;
    counts.forEach(function (cnt, k) {
      var g = c.g;
      g.globalAlpha = k === 0 ? 0.75 : 1;
      g.fillStyle = series[k].color;
      g.strokeStyle = series[k].color;
      g.lineWidth = 2;
      if (k === 0) {
        cnt.forEach(function (n, i) {
          if (!n) return;
          var h = c.PH * yv(n) / (ytop || 1);
          g.fillRect(PL + i * bw + 0.5, PT + c.PH - h, Math.max(1, bw - 1), h);
        });
      } else {
        g.beginPath();
        cnt.forEach(function (n, i) {
          var y = PT + c.PH - c.PH * yv(n) / (ytop || 1);
          if (i === 0) g.moveTo(PL, y); else g.lineTo(PL + i * bw, y);
          g.lineTo(PL + (i + 1) * bw, y);
        });
        g.stroke();
      }
      g.globalAlpha = 1;
    });
    return { binWidth: width, resolution: res, lo: lo, bins: bins };
  }

  function percentileCurve(cv, series, opts) {
    var c = setup(cv, 280);
    var maxX = 0;
    var all = [];
    series.forEach(function (s) { all = all.concat(s.values); maxX = Math.max(maxX, Math.log10(Math.max(2, s.values.length))); });
    if (!all.length) { empty(c, 'No packets to draw.'); return; }
    var lo = Math.min.apply(null, all);
    var hi = Math.max.apply(null, all);
    var pad = Math.max(1, (hi - lo) * 0.05);
    axes(c, 0, maxX, lo - pad, hi + pad, 'percentile (an axis of nines)', 'delay, ns',
      NINES.filter(function (t) { return t[0] <= maxX + 1e-9; }), ticks(lo - pad, hi + pad, 5));
    series.forEach(function (s) {
      var v = s.values.slice().sort(function (a, b) { return a - b; });
      var g = c.g;
      g.strokeStyle = s.color;
      g.lineWidth = 2;
      g.beginPath();
      var n = v.length;
      var step = Math.max(1, Math.floor(n / 4000));
      for (var i = 0; i < n; i += (i < n - 2000 ? step : 1)) {
        var x = -Math.log10(1 - i / n);
        var px = PL + c.PW * x / (maxX || 1);
        var py = PT + c.PH - c.PH * (v[i] - lo + pad) / ((hi - lo + 2 * pad) || 1);
        if (i === 0) g.moveTo(px, py); else g.lineTo(px, py);
      }
      g.stroke();
    });
  }

  function overTime(cv, series, opts) {
    var c = setup(cv, 240);
    var all = [];
    var n = 0;
    series.forEach(function (s) { all = all.concat(s.values.filter(function (v) { return v != null; })); n = Math.max(n, s.values.length); });
    if (!all.length) { empty(c, 'No packets to draw.'); return; }
    var lo = Math.min.apply(null, all);
    var hi = Math.max.apply(null, all);
    var pad = Math.max(1, (hi - lo) * 0.05);
    axes(c, 1, n, lo - pad, hi + pad, 'packet number', 'delay, ns', ticks(1, n, 6), ticks(lo - pad, hi + pad, 5));
    series.forEach(function (s) {
      var g = c.g;
      g.fillStyle = s.color;
      var per = Math.max(1, Math.ceil(s.values.length / c.PW));
      // each column of pixels shows the least and the greatest delay of its packets
      for (var x0 = 0; x0 < s.values.length; x0 += per) {
        var mn = Infinity, mx = -Infinity;
        for (var k = x0; k < Math.min(s.values.length, x0 + per); k++) {
          var v = s.values[k];
          if (v == null) continue;
          if (v < mn) mn = v;
          if (v > mx) mx = v;
        }
        if (mn === Infinity) continue;
        var px = PL + c.PW * (x0 / Math.max(1, n - 1));
        var y1 = PT + c.PH - c.PH * (mx - lo + pad) / ((hi - lo + 2 * pad) || 1);
        var y0 = PT + c.PH - c.PH * (mn - lo + pad) / ((hi - lo + 2 * pad) || 1);
        g.fillRect(px, y1, Math.max(1, c.PW / Math.ceil(s.values.length / per)), Math.max(1.5, y0 - y1));
      }
    });
    return { lo: lo - pad, hi: hi + pad, n: n };
  }

  // least squares through (size, delay) points: {slope, intercept}
  function fit(points) {
    var n = points.length;
    if (n < 2) return null;
    var sx = 0, sy = 0, sxx = 0, sxy = 0;
    points.forEach(function (p) { sx += p[0]; sy += p[1]; sxx += p[0] * p[0]; sxy += p[0] * p[1]; });
    var d = n * sxx - sx * sx;
    if (!d) return null;
    var slope = (n * sxy - sx * sy) / d;
    return { slope: slope, intercept: (sy - slope * sx) / n };
  }

  function bySize(cv, series) {
    var c = setup(cv, 260);
    var xs = [], ys = [];
    series.forEach(function (s) { s.points.forEach(function (p) { xs.push(p[0]); ys.push(p[1]); }); });
    if (!xs.length) { empty(c, 'No sizes to draw.'); return []; }
    var x1 = Math.max.apply(null, xs) * 1.05;
    var y1 = Math.max.apply(null, ys) * 1.1;
    axes(c, 0, x1, 0, y1, 'frame size, bytes with the FCS', 'delay, ns', ticks(0, x1, 6), ticks(0, y1, 5));
    var fits = [];
    series.forEach(function (s) {
      var g = c.g;
      var f = fit(s.points);
      fits.push(f);
      g.fillStyle = s.color;
      s.points.forEach(function (p) {
        g.beginPath();
        g.arc(PL + c.PW * p[0] / x1, PT + c.PH - c.PH * p[1] / y1, 3.5, 0, 2 * Math.PI);
        g.fill();
      });
      if (f) {
        g.strokeStyle = s.color;
        g.setLineDash([5, 4]);
        g.beginPath();
        g.moveTo(PL, PT + c.PH - c.PH * f.intercept / y1);
        g.lineTo(PL + c.PW, PT + c.PH - c.PH * (f.intercept + f.slope * x1) / y1);
        g.stroke();
        g.setLineDash([]);
      }
    });
    return fits;
  }

  root.EBLatPlots = { histogram: histogram, percentileCurve: percentileCurve, overTime: overTime, bySize: bySize,
    fit: fit, geometry: { PL: PL, PR: PR, PT: PT, PB: PB } };
})(window);
