/* EtherBits front end. Plain JavaScript, no build step, works offline. */
(function () {
  'use strict';

  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };
  var esc = window.EBEscape;
  var md = window.EBMarkdown;
  var SIM_NAMES = { iverilog: 'Icarus Verilog', xsim: 'Vivado xsim' };

  var S = {
    state: null, prob: null, bufs: { design: '', tb: '' }, busy: false, solution: null,
    saveTimer: null, dirty: false, ed: null, tabs: [], tab: 'design', openStages: {}, routeKey: '', job: null
  };

  // ---- talking to the server ---------------------------------------------------------
  function request(method, url, body) {
    var opts = { method: method };
    if (body) {
      opts.headers = { 'Content-Type': 'application/json' };
      opts.body = JSON.stringify(body);
    }
    return fetch(url, opts).then(function (r) {
      return r.json().then(function (j) {
        if (!r.ok) throw new Error(j.error || ('The server answered ' + r.status));
        return j;
      });
    });
  }
  function get(url) { return request('GET', url); }
  function post(url, body) { return request('POST', url, body); }

  // everything a learner starts runs on the simulator the server picks: Vivado's xsim, or Icarus
  // Verilog where Vivado is not found (or where the settings name it). The page offers no choice.
  function simName() {
    var st = S.state;
    return (st && (st.sim_label || SIM_NAMES[st.default_sim])) || 'the simulator';
  }

  // ---- small pieces ---------------------------------------------------------------------
  var MARKS = {
    none: '<svg viewBox="0 0 16 16"><circle cx="8" cy="8" r="6.6" fill="none" stroke="var(--mark-none)" stroke-width="1.3"/></svg>',
    tried: '<svg viewBox="0 0 16 16"><circle cx="8" cy="8" r="7.4" fill="var(--mark-tried)"/><rect x="4" y="7" width="8" height="2" fill="#ffffff"/></svg>',
    done: '<svg viewBox="0 0 16 16"><circle cx="8" cy="8" r="7.4" fill="var(--mark-done)"/><path d="M4.6 8.3l2.3 2.3 4.6-4.8" fill="none" stroke="#ffffff" stroke-width="1.9"/></svg>'
  };
  var ARROW_L = '<svg class="arrow" viewBox="0 0 14 14" aria-hidden="true"><path d="M13 7H2.5M7 2L2 7l5 5" fill="none" stroke="#222222" stroke-width="2.2"/></svg>';
  var ARROW_R = '<svg class="arrow" viewBox="0 0 14 14" aria-hidden="true"><path d="M1 7h10.5M7 2l5 5-5 5" fill="none" stroke="#222222" stroke-width="2.2"/></svg>';

  function mark(kind, title) {
    return '<span class="mark" role="img" aria-label="' + esc(title) + '" title="' + esc(title) + '">' + MARKS[kind] + '</span>';
  }
  function designKind(p) { return p.design_solved ? 'done' : p.attempts ? 'tried' : 'none'; }
  function tbKind(p) { return p.tb_ok ? 'done' : p.tb_caught ? 'tried' : 'none'; }
  function designTitle(p) {
    return 'Design: ' + (p.design_solved ? 'accepted' : p.attempts ? 'tried, not accepted yet' : 'not tried');
  }
  function tbTitle(p) {
    return 'Testbench: catches ' + p.tb_caught + ' of ' + p.tb_total + ' planted bugs';
  }
  function marks(p) { return mark(designKind(p), designTitle(p)) + mark(tbKind(p), tbTitle(p)); }
  // a problem as the learner sees it named: its number in the course, then its title
  function probName(p) { return p ? (p.number ? p.number + '. ' : '') + p.title : ''; }

  function allProblems() {
    var out = [];
    S.state.stages.forEach(function (st, si) {
      st.problems.forEach(function (p) { p.stageIndex = si; out.push(p); });
    });
    return out;
  }
  function findItem(id) {
    return allProblems().filter(function (p) { return p.id === id; })[0] || null;
  }

  // ---- top bar ------------------------------------------------------------------------------
  function closeMenus(except) {
    $$('#menus > li.open').forEach(function (li) {
      if (li === except) return;
      li.classList.remove('open');
      $('button', li).setAttribute('aria-expanded', 'false');
    });
  }

  function setupBar() {
    $('#menus').addEventListener('click', function (e) {
      var top = e.target.closest('#menus > li > button');
      if (top) {
        var li = top.parentNode;
        var open = !li.classList.contains('open');
        closeMenus(li);
        li.classList.toggle('open', open);
        top.setAttribute('aria-expanded', open ? 'true' : 'false');
        if (open) { var first = $('.drop a, .drop button', li); if (first && e.detail === 0) first.focus(); }
        return;
      }
      if (e.target.closest('.drop a')) closeMenus();
    });
    document.addEventListener('click', function (e) {
      if (!e.target.closest('#menus')) closeMenus();
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && $('#menus > li.open')) {
        var li = $('#menus > li.open');
        closeMenus();
        $('button', li).focus();
      }
    });
    $('#menu-toggle').addEventListener('click', function () {
      var open = !$('#bar').classList.contains('open');
      $('#bar').classList.toggle('open', open);
      this.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
    $('#search').addEventListener('submit', function (e) {
      e.preventDefault();
      var q = $('#search-q').value.trim();
      if (q) location.hash = '#/search/' + encodeURIComponent(q);
    });
  }

  function loadState() {
    return get('/api/state').then(function (st) {
      S.state = st;
      // the name comes from one setting, "name" in config.json
      $('#brand').textContent = st.name;
      $('#search-q').placeholder = 'Search ' + st.name;
      if ($('#foot-name')) $('#foot-name').textContent = st.name;
      var next = allProblems().filter(function (p) { return !p.design_solved; })[0] || allProblems()[0];
      $('#m-next').href = next ? '#/p/' + next.id : '#/problems';
    });
  }

  // ---- sidebar ------------------------------------------------------------------------------
  function sideHtml() {
    var cur = S.prob ? S.prob.id : null;
    var html = '<ul class="tree">';
    S.state.stages.forEach(function (st, si) {
      var hasCur = st.problems.some(function (p) { return p.id === cur; });
      var open = hasCur || S.openStages[si];
      html += '<li class="' + (open ? 'open' : '') + '"><button type="button" class="stage-row" data-stage="' + si +
        '" aria-expanded="' + (open ? 'true' : 'false') + '">' + esc(st.title) + '</button><ul>';
      if (!st.problems.length) html += '<li class="empty">No problems yet</li>';
      st.problems.forEach(function (p) {
        var here = p.id === cur;
        html += '<li class="prob' + (here ? ' current' : '') + '"><a href="#/p/' + p.id + '"' +
          (here ? ' aria-current="page"' : '') + '>' + marks(p) + esc(probName(p)) + '</a></li>';
      });
      html += '</ul></li>';
    });
    var here = location.hash;
    html += '<li class="open pages"><span class="stage-row plain">The whole core</span><ul>' +
      '<li class="prob' + (here === '#/stack' ? ' current' : '') + '"><a href="#/stack">Stack map and packet walk</a></li>' +
      '<li class="prob' + (here === '#/latency' ? ' current' : '') + '"><a href="#/latency">Latency lab</a></li></ul></li>';
    return html + '</ul>';
  }

  function refreshSide() {
    var side = $('#drawer-side');
    if (side && !$('#tree-drawer').hidden) side.innerHTML = sideHtml();
  }

  // ---- shared page bits -----------------------------------------------------------------------
  function setPage(html, title) {
    $('#page').innerHTML = html;
    document.title = title ? title + ' - ' + S.state.name : S.state.name;
    $$('.lesson-wave', $('#page')).length && window.EBWaveText.render($('#page'));
  }

  function tocHtml(container, route) {
    var heads = $$('h2, h3', container).filter(function (h) { return !h.closest('.box, .callout, .toc'); });
    if (heads.filter(function (h) { return h.tagName === 'H2'; }).length < 4) return '';
    var n1 = 0;
    var n2 = 0;
    var html = '<div class="toc" role="navigation" aria-label="Contents"><h2>Contents</h2><ol>';
    var inSub = false;
    heads.forEach(function (h, i) {
      h.setAttribute('data-head', i);
      h.setAttribute('tabindex', '-1');
      var num;
      if (h.tagName === 'H2') {
        if (inSub) { html += '</ol></li>'; inSub = false; } else if (n1) html += '</li>';
        n1++; n2 = 0; num = String(n1);
        html += '<li><a href="' + route + '" data-goto="' + i + '"><span class="num">' + num + '</span>' + esc(h.textContent) + '</a>';
      } else {
        if (!inSub) { html += '<ol>'; inSub = true; }
        n2++; num = n1 + '.' + n2;
        html += '<li><a href="' + route + '" data-goto="' + i + '"><span class="num">' + num + '</span>' + esc(h.textContent) + '</a></li>';
      }
    });
    html += inSub ? '</ol></li>' : '</li>';
    return html + '</ol></div>';
  }

  function insertToc(container, route) {
    var toc = tocHtml(container, route);
    if (!toc) return;
    var first = $('h2', container);
    first.insertAdjacentHTML('beforebegin', toc);
  }

  // ---- home, help and search ------------------------------------------------------------------
  function toolsHtml() {
    var st = S.state;
    var lines = [];
    // what is missing, in one line (the server words it: no Vivado, no simulator, settings of another machine)
    if (st.missing) lines.push('<b class="tools-missing">' + esc(st.missing) + '</b>');
    if (st.sims.length) {
      lines.push('Every run starts on ' + esc(simName()) + '.' + (st.sim_note ? ' ' + esc(st.sim_note) : ''));
    }
    if (st.vivado) lines.push('Vivado found. Synthesize targets ' + esc(st.part) + ' (' + esc(st.board) + ').');
    return '<div class="box box-plain tools-box' + (st.sims.length && !st.missing ? '' : ' bad') + '">' +
      lines.map(function (l) { return '<p>' + l + '</p>'; }).join('') + '</div>';
  }

  function showHome() {
    var first = allProblems()[0];
    var text = S.state.welcome.replace(/\(#\/first\)/g, '(' + (first ? '#/p/' + first.id : '#/problems') + ')');
    setPage('<div class="single"><div class="doc">' + md(text) + toolsHtml() + '</div></div>');
  }

  function showKeys() {
    setPage('<div class="single"><div class="doc"><h1>Keyboard</h1>' + md([
      '| Keys | What they do |', '|---|---|',
      '| Ctrl + Enter | Run my testbench, from either tab of the editor |',
      '| Ctrl + S | Save both files now (they also save as you type) |',
      '| Tab, Shift + Tab | Indent or unindent the selected lines |',
      '| Esc, then Tab | Leave the editor and move to the next control |',
      '| Ctrl + Shift + F | Give the editor the whole window, and bring the page back (also the Full window button) |',
      '| Left and right arrows | Move between the tabs of the editor, when a tab has the focus |',
      '| Arrow keys | Move a divider between the panes, when it has the focus; a double click puts it back |',
      '| Esc | Close an open menu or the problem tree |'
    ].join('\n')) + '</div></div>', 'Keyboard');
  }

  function showSearch(q) {
    var needle = q.toLowerCase();
    var hits = allProblems().filter(function (p) {
      return (probName(p) + ' ' + S.state.stages[p.stageIndex].title).toLowerCase().indexOf(needle) >= 0;
    });
    $('#search-q').value = q;
    setPage('<div class="single"><div class="doc"><h1>Search results</h1><p>' +
      (hits.length ? hits.length + ' problem' + (hits.length > 1 ? 's' : '') + ' match <b>' + esc(q) + '</b>.'
        : 'No problem title matches <b>' + esc(q) + '</b>.') + '</p><ul class="search-results">' +
      hits.map(function (p) {
        return '<li><a href="#/p/' + p.id + '">' + esc(probName(p)) + '</a>' + marks(p) +
          ' <small>' + esc(S.state.stages[p.stageIndex].title) + '</small></li>';
      }).join('') + '</ul></div></div>', 'Search');
  }

  // ---- problem sets ----------------------------------------------------------------------------
  function showSets() {
    var st = S.state;
    var html = '<div class="single sets"><div class="doc"><h1>Problem sets</h1>' +
      '<p class="legend">Each problem has two marks. The first is the design: it turns green when Submit design ' +
      'accepts it. The second is the testbench: it turns green when Run my testbench finds that it catches every planted bug. ' +
      'Amber means tried but not finished.</p>';
    html += '<div class="toc" role="navigation" aria-label="Contents"><h2>Contents</h2><ol>' +
      st.stages.map(function (s, i) {
        return '<li><a href="#/problems" data-goto="' + i + '"><span class="num">' + (i + 1) + '</span>' + esc(s.title) + '</a></li>';
      }).join('') + '</ol></div>';
    st.stages.forEach(function (s, i) {
      html += '<h2 data-head="' + i + '" tabindex="-1">' + esc(s.title) + '</h2>';
      if (!s.problems.length) {
        html += '<p class="none">No problems in this stage yet.</p>';
        return;
      }
      html += '<ul>' + s.problems.map(function (p) {
        return '<li><a href="#/p/' + p.id + '">' + esc(probName(p)) + '</a>' + marks(p) + '</li>';
      }).join('') + '</ul>';
    });
    setPage(html + '</div></div>', 'Problem sets');
  }

  // ---- problem page: reading on the left, code on the right ---------------------------------------
  // Proportions from the measured LeetGPU and LeetCode pages (docs/SITE_STYLE.md): the reading
  // pane takes at most 40% of the width, and the result takes no room until there is one.
  var READ_KEY = 'eb-read-share';      // share of the width given to the reading pane
  var RESULT_KEY = 'eb-result-share';  // share of the code pane's height given to an open result
  var FONT_KEY = 'eb-code-size';       // editor font size in px
  var READ_DEFAULT = 0.38;
  var READ_MIN = 0.2;
  var READ_MAX = 0.7;
  var RESULT_DEFAULT = 0.38;
  var RESULT_MIN = 0.15;
  var RESULT_MAX = 0.8;
  var FONT_SIZES = [12, 13, 14, 15, 16, 18, 20];
  var OLD_KEYS = ['eb-split', 'eb-editor'];   // positions kept by the old layout, dropped at start
  var STACK_BELOW = 1000;            // px: below this the panes stack, reading first

  function stored(key, def, lo, hi) {
    var v = NaN;
    try { v = parseFloat(localStorage.getItem(key)); } catch (e) { v = NaN; }
    return isNaN(v) ? def : Math.min(hi, Math.max(lo, v));
  }
  function store(key, v) { try { localStorage.setItem(key, String(v)); } catch (e) { /* private mode */ } }

  function stripHtml(p) {
    var list = allProblems();
    var at = list.map(function (x) { return x.id; }).indexOf(p.id);
    var prev = at > 0 ? list[at - 1] : null;
    var next = at >= 0 && at + 1 < list.length ? list[at + 1] : null;
    var html = '<nav class="strip" aria-label="Previous and next problem"><span class="prev">' + ARROW_L;
    html += prev ? '<a href="#/p/' + prev.id + '">' + esc(probName(prev)) + '</a>' + mark(designKind(prev), designTitle(prev))
      : '<a href="#/problems"><i>Problem sets</i></a>';
    html += '<small>Previous</small></span><span class="next"><small>Next</small>';
    html += next ? '<a href="#/p/' + next.id + '">' + esc(probName(next)) + '</a>' + mark(designKind(next), designTitle(next)) + ARROW_R
      : '<a href="#/problems"><i>Problem sets</i></a>' + ARROW_R;
    return html + '</span></nav>';
  }

  function bottomHtml(p) {
    var list = allProblems();
    var at = list.map(function (x) { return x.id; }).indexOf(p.id);
    var before = list.slice(Math.max(0, at - 3), at);
    var after = list.slice(at + 1, at + 4);
    var link = function (x) { return '<a href="#/p/' + x.id + '">' + esc(probName(x)) + '</a>' + mark(designKind(x), designTitle(x)); };
    return '<nav class="bottom-strip" aria-label="Nearby problems">' +
      before.map(function (x) { return link(x) + ' · '; }).join('') +
      '<span class="here">' + esc(probName(p)) + mark(designKind(findItem(p.id) || p.progress), designTitle(p.progress)) + '</span>' +
      after.map(function (x) { return ' · ' + link(x); }).join('') + '</nav>';
  }

  function hintsHtml(p) {
    var html = '';
    for (var i = 0; i < p.hints_total; i++) {
      var shown = i < p.hints.length;
      var ready = i === p.hints.length;
      html += '<section class="box box-hint hint" data-i="' + i + '">' +
        '<button type="button" class="hint-toggle" data-act="hint" data-i="' + i + '" aria-expanded="' + (shown ? 'true' : 'false') + '"' +
        (shown || ready ? '' : ' disabled title="Open the hint before this one first"') + '>Hint...</button>' +
        ' <small class="quiet-note">' + (i + 1) + ' of ' + p.hints_total + '</small>' +
        '<div class="hint-body"' + (shown ? '' : ' hidden') + '>' + (shown ? md(p.hints[i]) : '') + '</div></section>';
    }
    return html;
  }

  function solutionHtml() {
    return '<section class="box" id="box-solution"><button type="button" class="quiet-btn" data-act="solution">Show solution</button>' +
      '<h3>Solution</h3><div class="ask" id="ask-solution" hidden></div><div id="sol-body"></div><div style="clear:both"></div></section>';
  }

  // the tabs of the editor: Design, Testbench, then one read-only tab per used design
  function tabList(p) {
    var tabs = [
      { id: 'design', label: 'Design', file: 'design' + p.ext, label2: 'Design code, design' + p.ext },
      { id: 'tb', label: 'Testbench', file: 'tb' + p.ext, label2: 'Testbench code, tb' + p.ext }
    ];
    (p.uses || []).forEach(function (u, i) {
      tabs.push({ id: 'use' + i, label: u.top || u.id, file: 'read only', readOnly: true, use: u,
        label2: 'Read-only code of ' + (u.top || u.id) });
    });
    return tabs;
  }

  function codePaneHtml(p) {
    var tabs = tabList(p);
    return '<section class="pane-code" id="pane-code" aria-label="Code">' +
      '<div class="box box-code code-box" id="code-box">' +
      '<div class="tabbar"><div class="tablist" id="tablist" role="tablist" aria-label="Files">' + tabs.map(function (t, i) {
        return '<button type="button" role="tab" class="tab' + (t.readOnly ? ' tab-ro' : '') + '" id="tab-' + t.id + '" data-tab="' + t.id +
          '" aria-controls="ed-host" aria-selected="' + (i === 0 ? 'true' : 'false') + '" tabindex="' + (i === 0 ? '0' : '-1') + '"' +
          (t.use ? ' title="' + esc((t.use.mine ? 'Your accepted design for ' : 'The reference design for ') + probName(t.use) + ', compiled together with yours') + '"' : '') +
          '>' + esc(t.label) + ' <small>' + esc(t.file) + '</small></button>';
      }).join('') + '</div>' +
      '<div class="ed-ctl" role="group" aria-label="Editor size">' +
      '<button type="button" class="ctl" id="font-dn" aria-label="Smaller code" title="Smaller code">A-</button>' +
      '<button type="button" class="ctl" id="font-up" aria-label="Larger code" title="Larger code">A+</button>' +
      '<button type="button" class="ctl" id="full-btn" aria-pressed="false" title="Give the editor the whole window (Ctrl + Shift + F)">Full window</button>' +
      '</div></div>' +
      '<div class="tab-tools" id="tab-tools">' +
      '<span class="tab-note" id="tab-note"></span>' +
      '<span class="tab-links"><button type="button" class="linkish" id="copy-tb" data-act="copytb" hidden>Copy my testbench from...</button>' +
      '<button type="button" class="linkish" id="reset-tab" data-act="reset">Reset to the starter code</button></span></div>' +
      '<div class="ask" id="ask-code" hidden></div>' +
      '<div class="pick-tb" id="pick-tb" hidden></div>' +
      '<div class="ed-host" id="ed-host" role="tabpanel" aria-labelledby="tab-design"></div>' +
      '<div class="btn-row" id="btn-row">' +
      '<button type="button" class="go" id="btn-submit" title="Runs the reference testbench on your design">Submit design</button>' +
      '<button type="button" class="go" id="btn-synth">Synthesize</button>' +
      '<button type="button" class="go" id="btn-run" title="Runs your testbench on your design, then grades it on the reference design and on every planted bug (Ctrl + Enter)">Run my testbench</button>' +
      '<button type="button" class="small-btn quiet stop-btn" id="btn-stop" hidden title="Ends the simulations still running">Stop</button>' +
      '<button type="button" class="linkish res-show" id="res-show" hidden>Show the result</button>' +
      '<span class="busy" id="busy" role="status" aria-live="polite"></span></div></div>' +
      '<div class="divider divider-h" id="div-h" role="separator" tabindex="0" aria-orientation="horizontal" hidden ' +
      'aria-label="Height of the result. Arrow keys move it, double click puts it back" title="Drag to share the height between the editor and the result; double click to put it back"></div>' +
      '<div class="result-area" id="result-area" hidden><div class="res-bar">' +
      '<button type="button" class="linkish" id="res-close" title="The editor takes the room back; Show the result opens it again">Close the result</button></div>' +
      '<div class="result" id="res" hidden tabindex="-1"></div></div>' +
      '</section>';
  }

  function contractHtml() {
    return 'Your testbench: module <code>tb</code>, calls <code>$dumpfile("dump.vcd")</code>, prints <code>TEST PASSED</code> or ' +
      '<code>TEST FAILED</code> once, then calls <code>$finish</code>.';
  }

  function showProblem(id) {
    return get('/api/problem?id=' + encodeURIComponent(id)).then(function (p) {
      S.prob = p;
      S.solution = null;
      S.dirty = false;
      S.tabs = tabList(p);
      var item = findItem(p.id) || {};
      var mk = mark(designKind(Object.assign({}, p.progress, item)), designTitle(Object.assign({}, p.progress, item)));
      var html = '<div class="split" id="split"><section class="pane-read" id="pane-read" aria-label="Lesson and task"><div class="read-inner">' +
        '<h1 class="title">' + esc(probName(p)) + mk + '</h1>' + stripHtml(p) +
        (p.errors && p.errors.length ? '<div class="box box-plain tools-box bad"><p>This problem file is incomplete: ' +
          esc(p.errors.join('; ')) + '</p></div>' : '') +
        '<div class="doc" id="doc">' + md(p.lesson) + '<h2>Task</h2>' + md(p.task) +
        (p.source ? '<div class="callout callout-in-the-real-code"><p><strong>In the real code:</strong> ' + esc(p.source) + '</p></div>' : '') +
        '</div>' + hintsHtml(p) + solutionHtml() + bottomHtml(p) + '</div></section>' +
        '<div class="divider divider-v" id="div-v" role="separator" tabindex="0" aria-orientation="vertical" aria-controls="pane-read" ' +
        'aria-label="Width of the reading pane. Arrow keys move it, double click puts it back" title="Drag to share the width; double click to put it back"></div>' +
        codePaneHtml(p) + '</div>';
      setPage(html, probName(p));
      insertToc($('#doc'), '#/p/' + p.id);
      S.ed = new window.EBEditor($('#ed-host'), {
        onChange: function (name, v) { onEdit(name, v); }, onRun: run, onSave: saveNow,
        onFull: function () { setFull(!S.full); } });
      S.tabs.forEach(function (t) {
        var text = t.id === 'design' ? p.design : t.id === 'tb' ? p.tb : t.use.code;
        S.ed.add(t.id, text, { readOnly: !!t.readOnly, label: t.label2 });
      });
      S.bufs = { design: p.design, tb: p.tb };
      $('#btn-submit').addEventListener('click', submit);
      $('#btn-synth').addEventListener('click', synthesize);
      $('#btn-run').addEventListener('click', run);
      $('#btn-stop').addEventListener('click', stopRun);
      $('#font-dn').addEventListener('click', function () { stepFont(-1); });
      $('#font-up').addEventListener('click', function () { stepFont(1); });
      $('#full-btn').addEventListener('click', function () { setFull(!S.full); });
      $('#res-close').addEventListener('click', function () { openResult(false); $('#res-show').focus(); });
      $('#res-show').addEventListener('click', function () { openResult(true); $('#res').focus({ preventScroll: true }); });
      S.resOpen = false;
      S.hasResult = false;
      setupDividers();
      layout();
      selectTab('design');
      updateButtons();
    });
  }

  function selectTab(name, focus) {
    var t = S.tabs.filter(function (x) { return x.id === name; })[0];
    if (!t || !S.ed) return;
    S.tab = name;
    $$('.tabbar [role="tab"]').forEach(function (b) {
      var on = b.getAttribute('data-tab') === name;
      b.setAttribute('aria-selected', on ? 'true' : 'false');
      b.tabIndex = on ? 0 : -1;
    });
    $('#ed-host').setAttribute('aria-labelledby', 'tab-' + name);
    // the tab row scrolls sideways when the used designs do not fit; keep the open tab in sight
    var tb = $('#tab-' + name);
    var list = $('#tablist');
    if (tb && list) {
      if (tb.offsetLeft < list.scrollLeft) list.scrollLeft = tb.offsetLeft;
      else if (tb.offsetLeft + tb.offsetWidth > list.scrollLeft + list.clientWidth) list.scrollLeft = tb.offsetLeft + tb.offsetWidth - list.clientWidth;
    }
    S.ed.show(name);
    var note = $('#tab-note');
    if (name === 'tb') note.innerHTML = contractHtml();
    else if (t.use) note.textContent = (t.use.mine ? 'Your accepted design for ' : 'The reference design for ') + probName(t.use) + ', compiled together with yours.';
    else if (S.prob.design_given) note.textContent = 'The design is given: this problem is about the testbench.';
    else note.textContent = 'Your design, module ' + (S.prob.top || '') + '.';
    note.classList.toggle('contract', name === 'tb');
    $('#copy-tb').hidden = name !== 'tb';
    $('#reset-tab').hidden = !!t.readOnly;
    $('#pick-tb').hidden = true;
    $('#ask-code').hidden = true;
    if (focus) S.ed.focus();
  }

  function tabKeys(e) {
    var tab = e.target.closest('[role="tab"]');
    if (!tab) return;
    var all = $$('.tabbar [role="tab"]');
    var i = all.indexOf(tab);
    var to = e.key === 'ArrowRight' ? i + 1 : e.key === 'ArrowLeft' ? i - 1 : e.key === 'Home' ? 0 : e.key === 'End' ? all.length - 1 : null;
    if (to === null) return;
    e.preventDefault();
    to = (to + all.length) % all.length;
    selectTab(all[to].getAttribute('data-tab'));
    all[to].focus();
  }

  function stacked() { return window.innerWidth < STACK_BELOW; }

  // sizes the panes from the remembered shares. The editor takes all the height the result
  // does not; CodeMirror needs a refresh after every change.
  function layout() {
    var split = $('#split');
    if (!split || !S.ed) return;
    var read = $('#pane-read');
    var area = $('#result-area');
    document.body.classList.toggle('full-editor', !!S.full);
    if (stacked() && !S.full) {
      split.classList.add('stacked');
      document.body.classList.remove('split-mode');
      read.style.flexBasis = '';
      area.style.height = '';
    } else {
      split.classList.remove('stacked');
      document.body.classList.add('split-mode');
      var share = stored(READ_KEY, READ_DEFAULT, READ_MIN, READ_MAX);
      read.style.flexBasis = (share * 100).toFixed(2) + '%';
      $('#div-v').setAttribute('aria-valuenow', String(Math.round(share * 100)));
      if (S.resOpen) {
        var rshare = stored(RESULT_KEY, RESULT_DEFAULT, RESULT_MIN, RESULT_MAX);
        area.style.height = Math.round($('#pane-code').clientHeight * rshare) + 'px';
        $('#div-h').setAttribute('aria-valuenow', String(Math.round(rshare * 100)));
      } else {
        area.style.height = '';
      }
    }
    applyFont();
    S.ed.refresh();
    waves.forEach(function (w) { w.draw(); });
  }

  // the result opens with the first result, and can be closed to give the editor its room back
  function openResult(open) {
    if (!$('#result-area')) return;
    S.resOpen = open;
    $('#result-area').hidden = !open;
    $('#div-h').hidden = !open;
    $('#res-show').hidden = open || !S.hasResult;
    layout();
  }

  // one control, with a key, gives the editor the whole window and brings the page back
  function setFull(on) {
    var btn = $('#full-btn');
    if (!btn) return;
    S.full = !!on;
    btn.setAttribute('aria-pressed', S.full ? 'true' : 'false');
    btn.textContent = S.full ? 'Back to the page' : 'Full window';
    layout();
  }

  function codeSize() {
    var v = stored(FONT_KEY, FONT_SIZES[0], FONT_SIZES[0], FONT_SIZES[FONT_SIZES.length - 1]);
    return FONT_SIZES.filter(function (s) { return s <= v; }).pop();
  }

  function applyFont() {
    var host = $('#ed-host');
    if (!host) return;
    var size = codeSize();
    host.style.setProperty('--ed-size', size + 'px');
    host.style.setProperty('--ed-line', Math.round(size * 1.5) + 'px');
    $('#font-dn').disabled = size <= FONT_SIZES[0];
    $('#font-up').disabled = size >= FONT_SIZES[FONT_SIZES.length - 1];
  }

  function stepFont(d) {
    var i = Math.max(0, Math.min(FONT_SIZES.length - 1, FONT_SIZES.indexOf(codeSize()) + d));
    store(FONT_KEY, FONT_SIZES[i]);
    layout();
  }

  function setupDividers() {
    var dv = $('#div-v');
    var dh = $('#div-h');
    function drag(el, onMove) {
      el.addEventListener('pointerdown', function (e) {
        if ((stacked() && !S.full) || e.button !== 0) return;
        e.preventDefault();
        el.setPointerCapture(e.pointerId);
        el.classList.add('dragging');
        var move = function (ev) { onMove(ev); layout(); };
        var up = function () {
          el.classList.remove('dragging');
          el.removeEventListener('pointermove', move);
          el.removeEventListener('pointerup', up);
          el.removeEventListener('pointercancel', up);
        };
        el.addEventListener('pointermove', move);
        el.addEventListener('pointerup', up);
        el.addEventListener('pointercancel', up);
      });
    }
    drag(dv, function (ev) {
      var box = $('#split').getBoundingClientRect();
      store(READ_KEY, Math.min(READ_MAX, Math.max(READ_MIN, (ev.clientX - box.left) / box.width)));
    });
    drag(dh, function (ev) {
      var box = $('#pane-code').getBoundingClientRect();
      store(RESULT_KEY, Math.min(RESULT_MAX, Math.max(RESULT_MIN, (box.bottom - ev.clientY) / box.height)));
    });
    // sign +1: the arrow that moves the divider right or down makes the stored share larger
    function nudge(key, def, lo, hi, step, sign) {
      return function (e) {
        var d = { ArrowLeft: -step, ArrowUp: -step, ArrowRight: step, ArrowDown: step }[e.key];
        if (e.key === 'Home') d = -1;
        if (e.key === 'End') d = 1;
        if (d == null) return;
        e.preventDefault();
        store(key, Math.min(hi, Math.max(lo, stored(key, def, lo, hi) + sign * d)));
        layout();
      };
    }
    dv.addEventListener('keydown', nudge(READ_KEY, READ_DEFAULT, READ_MIN, READ_MAX, 0.02, 1));
    // the result sits under its divider: moving the divider down makes the result smaller
    dh.addEventListener('keydown', nudge(RESULT_KEY, RESULT_DEFAULT, RESULT_MIN, RESULT_MAX, 0.03, -1));
    dv.addEventListener('dblclick', function () { store(READ_KEY, READ_DEFAULT); layout(); });
    dh.addEventListener('dblclick', function () { store(RESULT_KEY, RESULT_DEFAULT); layout(); });
    dv.setAttribute('aria-valuemin', String(READ_MIN * 100));
    dv.setAttribute('aria-valuemax', String(READ_MAX * 100));
    dh.setAttribute('aria-valuemin', String(RESULT_MIN * 100));
    dh.setAttribute('aria-valuemax', String(RESULT_MAX * 100));
  }

  function updateButtons() {
    if (!S.prob || !$('#btn-run')) return;
    ['#btn-run', '#btn-submit'].forEach(function (sel) { $(sel).disabled = S.busy; });
    $('#btn-stop').hidden = !S.job;
    var synth = $('#btn-synth');
    synth.disabled = S.busy || !S.state.vivado;
    synth.title = S.state.vivado
      ? 'Runs Vivado for ' + S.state.part + ' and reports LUTs, flip-flops and the longest path'
      : 'Vivado was not found: run setup';
  }

  // ---- the problem tree, opened from the top bar on problem pages ----------------------------------------
  function openTree(open) {
    var drawer = $('#tree-drawer');
    var btn = $('#tree-btn');
    if (open) {
      $('#drawer-side').innerHTML = sideHtml();
      drawer.hidden = false;
      btn.setAttribute('aria-expanded', 'true');
      var here = $('.prob.current a', drawer) || $('a, button', drawer);
      if (here) { here.focus(); here.scrollIntoView({ block: 'nearest' }); }
    } else if (!drawer.hidden) {
      drawer.hidden = true;
      btn.setAttribute('aria-expanded', 'false');
    }
  }

  function setupTree() {
    $('#tree-btn').addEventListener('click', function () { openTree($('#tree-drawer').hidden); });
    $('#tree-drawer').addEventListener('click', function (e) {
      var stage = e.target.closest('[data-stage]');
      if (stage) {
        var si = Number(stage.getAttribute('data-stage'));
        var li = stage.parentNode;
        var open = !li.classList.contains('open');
        li.classList.toggle('open', open);
        stage.setAttribute('aria-expanded', open ? 'true' : 'false');
        S.openStages[si] = open;
        return;
      }
      if (e.target.closest('[data-close]')) { openTree(false); $('#tree-btn').focus(); return; }
      if (e.target.closest('a')) openTree(false);
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && !$('#tree-drawer').hidden) { openTree(false); $('#tree-btn').focus(); }
    });
    document.addEventListener('click', function (e) {
      if (!e.target.closest('#tree-drawer') && !e.target.closest('#tree-btn')) openTree(false);
    });
  }

  // ---- routing ------------------------------------------------------------------------------------
  function route() {
    flushSave();
    if (S.job) { post('/api/stop', { job: S.job }).catch(function () {}); S.job = null; S.busy = false; }
    S.run = null;
    closeMenus();
    openTree(false);
    $('#bar').classList.remove('open');
    $('#menu-toggle').setAttribute('aria-expanded', 'false');
    var h = location.hash || '#/';
    var m;
    var done;
    waves = [];
    S.ed = null;
    S.full = false;
    S.prob = (m = /^#\/p\/([\w.-]+)$/.exec(h)) ? S.prob : null;
    document.body.classList.toggle('on-problem', !!m);
    document.body.classList.remove('split-mode', 'full-editor');
    // the problem tree is reached from the problem pages and from the pages that show the core
    $('#tree-btn').hidden = !m && h !== '#/stack' && h !== '#/latency';
    if (m) {
      done = showProblem(m[1]).catch(function (e) {
        setPage('<div class="single"><div class="doc"><h1>Problem not found</h1><p>' + esc(e.message) +
          '</p><p><a href="#/problems">Back to the problem sets</a></p></div></div>', 'Not found');
      });
    } else if (h === '#/problems') {
      showSets();
    } else if (h === '#/keys') {
      showKeys();
    } else if (h === '#/stack' && window.EBCorePages) {
      done = window.EBCorePages.stack(api);
    } else if (h === '#/latency' && window.EBCorePages) {
      done = window.EBCorePages.latency(api);
    } else if ((m = /^#\/search\/(.*)$/.exec(h))) {
      showSearch(decodeURIComponent(m[1]));
    } else {
      showHome();
    }
    if (h !== S.routeKey) window.scrollTo(0, 0);
    S.routeKey = h;
    return done;
  }

  // ---- saving ---------------------------------------------------------------------------------------
  function onEdit(which, value) {
    if (which !== 'design' && which !== 'tb') return;
    S.bufs[which] = value;
    S.dirty = true;
    clearTimeout(S.saveTimer);
    S.saveTimer = setTimeout(flushSave, 800);
  }

  function flushSave() {
    clearTimeout(S.saveTimer);
    if (!S.prob || !S.dirty) return Promise.resolve();
    S.dirty = false;
    return post('/api/save', { id: S.prob.id, design: S.bufs.design, tb: S.bufs.tb })
      .catch(function () { S.dirty = true; });
  }

  function saveNow() {
    if (!S.ed) return;
    S.bufs.design = S.ed.get('design');
    S.bufs.tb = S.ed.get('tb');
    S.dirty = true;
    flushSave().then(function () {
      var b = $('#busy');
      if (b && !S.busy) { b.textContent = 'Saved both files.'; setTimeout(function () { if (!S.busy && b.textContent === 'Saved both files.') b.textContent = ''; }, 1500); }
    });
  }

  // ---- results ----------------------------------------------------------------------------------------
  var waves = [];

  function lineClass(line) {
    if (/TEST FAILED|\berror\b|\bERROR\b|\bError\b|syntax error|FATAL/.test(line)) return 'm-err';
    if (/TEST PASSED/.test(line)) return 'm-pass';
    // what the simulator itself says, rather than the testbench
    if (/^VCD (info|warning):|\$finish called|^-- (compile|elaborate) --$/.test(line)) return 'm-tool';
    return '';
  }

  function msgsHtml(text) {
    if (!text || !text.trim()) return '';
    return '<pre class="msgs">' + text.replace(/\n$/, '').split('\n').map(function (l) {
      var c = lineClass(l);
      return c ? '<span class="' + c + '">' + esc(l) + '</span>' : esc(l);
    }).join('\n') + '</pre>';
  }

  function toolBox(text, label) {
    if (!text || !text.trim()) return '';
    return ' <button type="button" class="plain-link" data-toggle aria-expanded="false">' + esc(label) + '</button>' +
      '<div class="msgbox" hidden><pre>' + esc(text) + '</pre></div>';
  }

  function head(action) { return '<h2>' + esc(probName(S.prob)) + ' &mdash; ' + esc(action) + '</h2>'; }
  function status(word, expl) { return '<h2>Status: ' + esc(word) + '</h2>' + (expl ? '<p class="expl">' + expl + '</p>' : ''); }
  // every result names the simulator and its version; where Vivado was not found, its first
  // line says so
  function simNote(res) {
    return res && res.sim_note ? '<p class="sim-note">' + esc(res.sim_note) + '</p>' : '';
  }
  function ranOn(res, what) {
    return res.sim ? 'Ran ' + what + ' on ' + (res.sim_label || SIM_NAMES[res.sim]) + ' in ' + res.secs + ' s.' : '';
  }

  function fmtNs(t, wave) {
    var u = window.EBWaveFormat.unitNs(wave && wave.timescale);
    return window.EBWaveFormat.fmtTime(t * u);
  }

  function waveSection(res, good, about) {
    if (!res.wave || !res.wave.signals || !res.wave.signals.length) return '';
    return '<h3>Timing diagram</h3><p class="expl">' + about + '</p>' +
      '<div class="timingbox' + (good ? '' : ' bad') + '" data-wave></div>' + (res.after || '');
  }

  function compareText(res) {
    var c = res.compare;
    if (!c || !c.compared) {
      return 'This is what the reference testbench recorded in dump.vcd while it ran your design. Move the pointer over it to read values at that time.';
    }
    var t = 'The reference testbench ran your design and the reference design. <b>Inputs</b> are what it drove, <b>Yours</b> are your outputs and <b>Ref</b> the reference design\'s, and <b>Mismatch</b> is high wherever an output differs. ';
    t += c.first == null
      ? (res.solved ? 'There is no mismatch.'
        : 'No output of the top module differs in the part the reference testbench recorded: the difference comes after it stopped recording, or lies in another module of your file. Its messages above say what it found.')
      : 'The diagram opens at the first mismatch, at ' + esc(fmtNs(c.first, res.wave)) +
      (c.instances.length > 1 ? ', in instance ' + esc(c.first_scope) : '') + '.';
    if (c.shown && c.shown.length < c.instances.length) t += ' The other instances are in Choose signals, with every internal signal.';
    else t += ' Choose signals adds any internal signal.';
    return t;
  }

  function compareAfter(res) {
    var c = res.compare;
    if (!c || !c.compared || !c.inputs_differ) return '';
    return '<p class="expl after-wave">After ' + esc(fmtNs(c.inputs_differ_at, res.wave)) + ' the testbench drove your design and the reference design differently, because it reacts to their outputs. Differences after that moment may come from the testbench rather than from your design.</p>';
  }

  function stoppedExpl(res) {
    var line = (res.log || '').split('\n').filter(function (l) { return /^Stopped:/.test(l); })[0];
    var text = line ? line.replace(/^Stopped:\s*/, '') : 'The run was stopped.';
    return esc(text.charAt(0).toUpperCase() + text.slice(1));
  }
  function withoutStopped(text) {
    return (text || '').split('\n').filter(function (l) { return !/^Stopped:/.test(l); }).join('\n');
  }

  // compile errors, each a link that puts the cursor on its line in the tab that holds the file
  function errorsHtml(errors) {
    if (!errors || !errors.length) return '';
    return '<ul class="errs">' + errors.map(function (e) {
      return '<li><button type="button" class="plain-link err-link" data-err-tab="' + esc(e.tab) + '" data-err-line="' + e.line +
        '" title="Show this line in the editor">' + esc(e.file + ', line ' + e.line) + '</button>: ' + esc(e.message) + '</li>';
    }).join('') + '</ul>';
  }

  function submitResult(res) {
    var html = simNote(res) + head('Submit design');
    if (res.error) return html + status('Could not run', esc(res.error));
    html += '<p class="steps">' + esc(ranOn(res, 'the reference testbench')) +
      (res.compare && res.compare.compared && !res.compare.cached ? ' The reference design\'s run was simulated too, once; it is kept for later Submits.' : '') +
      (res.compiled ? toolBox(res.build_log, 'Show simulator messages...') : '') + '</p>';
    var good = res.verdict === 'pass';
    if (!res.compiled) {
      html += status('Compile Error', 'Your design did not compile together with the reference testbench. Start with the first error.') +
        errorsHtml(res.errors) + msgsHtml(res.log);
      return html;
    }
    if (res.timed_out) {
      html += status('Simulation Error', stoppedExpl(res)) + msgsHtml(withoutStopped(res.run_log));
    } else {
      html += res.solved
        ? status('Success!', 'The reference testbench passed your design.' +
          (res.progress && !res.progress.tb_ok ? ' Next: write a testbench that catches the planted bugs, then press Run my testbench, which grades it too.' : ''))
        : status('Incorrect', 'Your design compiled and ran, but the reference testbench found a difference. Its messages and the timing diagram below show where.');
      html += msgsHtml(res.run_log);
    }
    res.after = compareAfter(res);
    html += waveSection(res, good && !res.timed_out, compareText(res));
    return html;
  }

  // A testbench that writes out_frames.hex gets its frames back as a capture for Wireshark.
  function captureLine(cap) {
    if (!cap.url) {
      return '<p class="steps">Your testbench wrote out_frames.hex, but it holds no frame: each frame ends with a line whose bit 8 is set.</p>';
    }
    return '<p class="steps capture"><a href="' + esc(cap.url) + '" download>Download capture (.pcap)</a> ' +
      esc(cap.frames + (cap.frames === 1 ? ' frame' : ' frames') + ' from out_frames.hex, without FCS; Wireshark and tcpdump open it.') + '</p>';
  }

  // ---- Run my testbench: the learner's run first, then the grading, row by row ----------------
  // S.run holds what has come so far: yours (the learner's testbench on the learner's design),
  // rows (the reference design, then each planted bug) and summary (the grade, at the end).
  function bugTotal() { return S.prob && S.prob.progress ? S.prob.progress.tb_total : 0; }

  function verdictTop(R) {
    var y = R.yours;
    var line1;
    if (!y) line1 = status('Running', 'Running your testbench on your design on ' + esc(simName()) + '...');
    else if (y.error) line1 = status('Could not run', esc(y.error));
    // a run stopped while it was still being built has not compiled either: Stop comes first
    else if (y.cancelled) line1 = status('Stopped', 'You stopped the run.');
    else if (!y.compiled) line1 = status('Compile Error', 'Your design and your testbench did not compile together. Start with the first error below.');
    else if (y.timed_out) line1 = status('Simulation Error', stoppedExpl(y));
    else if (y.verdict === 'pass') line1 = status('TEST PASSED', 'Your testbench printed TEST PASSED on your design.');
    else if (y.verdict === 'fail') line1 = status('TEST FAILED', 'Your testbench printed TEST FAILED on your design. Either the design or the testbench is wrong: the messages and the timing diagram show where.');
    else line1 = status('No verdict', 'The run finished without printing TEST PASSED or TEST FAILED. A testbench prints one of them before it calls $finish.');
    var s = R.summary;
    var n = bugTotal();
    var done = Object.keys(R.rows).length;
    var line2;
    if (s && s.reason === 'shell') line2 = 'Your testbench: still the bare shell, so there is nothing to grade yet. Build it from the plan in the lesson\'s testing section.';
    else if (s && s.reason === 'tb_compile') line2 = 'Your testbench: does not compile with the reference design either, so it was not graded.';
    else if (s && s.reason === 'rejects_ref') line2 = 'Your testbench: accepts the reference design: <b>no</b>. A testbench has to pass a correct design before it can be graded.';
    else if (s && s.reason === 'stopped') line2 = 'Your testbench: stopped before the grading finished, so no mark changed.';
    else if (s && s.reason === 'error') line2 = 'Your testbench: not graded. ' + esc(s.error || '');
    else if (s && s.graded) line2 = 'Your testbench: accepts the reference design: <b>yes</b>; catches <b>' + s.caught + ' of ' + s.total + '</b> planted bugs.' +
      (s.ok ? ' Every planted bug is caught.' : '');
    else if (!y) line2 = 'Your testbench: graded next, on the reference design and on ' + n + ' planted bugs.';
    else line2 = 'Your testbench: grading, ' + done + ' of ' + (n + 1) + ' checks done...';
    return line1 + '<p class="expl v-tb">' + line2 + '</p>';
  }

  function yoursHtml(y) {
    var html = '<h3>Your testbench on your design</h3>';
    if (y.error) return html + '<p class="expl">' + esc(y.error) + '</p>';
    html += '<p class="steps">' + esc(ranOn(y, 'your testbench on your design')) + (y.compiled ? toolBox(y.build_log, 'Show simulator messages...') : '') + '</p>';
    if (!y.compiled) return html + errorsHtml(y.errors) + msgsHtml(y.log);
    html += msgsHtml(y.timed_out ? withoutStopped(y.run_log) : y.run_log);
    if (y.capture) html += captureLine(y.capture);
    html += waveSection(y, y.verdict === 'pass' && !y.timed_out, 'This is what your testbench recorded in dump.vcd. Move the pointer over it to read values at that time.');
    return html;
  }

  function rowWhy(r) {
    if (r.error) return r.error;
    if (r.cancelled) return 'stopped';
    if (!r.compiled) return 'did not compile';
    if (r.timed_out) return 'stopped before it finished';
    return r.verdict === 'pass' ? 'printed TEST PASSED' : r.verdict === 'fail' ? 'printed TEST FAILED' : 'no verdict';
  }

  function gradeHtml(R) {
    var n = bugTotal();
    var s = R.summary;
    var ref = R.rows.ref;
    if (!R.yours || (s && (s.reason === 'shell' || s.reason === 'error') && !ref)) return '';
    var html = '<h3>Grading your testbench</h3><p class="expl">Your testbench runs on the reference design, which it must pass, ' +
      'and on ' + n + ' designs that each have one planted bug, which it must fail.</p><ul class="bugs checks">';
    var kept = ' <small class="quiet-note">(files unchanged since an earlier run: its result is kept)</small>';
    if (ref) {
      var refOk = ref.verdict === 'pass';
      html += '<li>' + mark(refOk ? 'done' : 'tried', refOk ? 'Accepted' : 'Rejected') + '<b>Reference design</b>: ' +
        (refOk ? 'accepted, your testbench printed TEST PASSED' : 'rejected, your testbench ' + esc(rowWhy(ref))) + (ref.cached ? kept : '') +
        (refOk ? '' : errorsHtml(ref.errors) + msgsHtml(ref.log)) + '</li>';
    } else {
      html += '<li class="pending">' + mark('none', 'Waiting') + '<b>Reference design</b>: waiting</li>';
    }
    var stopHere = s && !s.graded && s.reason !== 'stopped';
    if (!stopHere) {
      for (var i = 0; i < n; i++) {
        var r = R.rows[i];
        if (r && r.cancelled) {
          html += '<li class="pending">' + mark('none', 'Stopped') + '<b>Planted bug ' + (i + 1) + '</b>: stopped</li>';
        } else if (r) {
          html += '<li>' + mark(r.caught ? 'done' : 'tried', r.caught ? 'Caught' : 'Missed') + '<b>' + (r.caught ? 'Caught' : 'Missed') +
            '</b> ' + esc(r.desc) + (r.caught && r.verdict !== 'fail' ? ' <small class="quiet-note">(' + esc(rowWhy(r)) + ')</small>' : '') +
            (r.cached ? kept : '') + '</li>';
        } else {
          html += '<li class="pending">' + mark('none', 'Waiting') + '<b>Planted bug ' + (i + 1) + '</b>: ' +
            (s && s.reason === 'stopped' ? 'stopped' : 'waiting') + '</li>';
        }
      }
    }
    html += '</ul>';
    if (s && s.graded && !s.ok) html += '<p class="expl">Missed means your testbench still printed TEST PASSED on a design with that bug. Each line says what the bug is: a check aimed at it catches it.</p>';
    return html;
  }

  function renderRun(R, first) {
    var el = $('#res');
    if (!el) return;
    if (first || !$('#run-top', el)) {
      showResult('<div id="run-note"></div>' + head('Run my testbench') + '<div id="run-top"></div><div id="run-yours"></div><div id="run-grade"></div>', null, true);
    }
    $('#run-note').innerHTML = simNote(R.yours);
    $('#run-top').innerHTML = verdictTop(R);
    if (R.yours && !R.yoursDrawn) {
      R.yoursDrawn = true;
      $('#run-yours').innerHTML = yoursHtml(R.yours);
      var host = $('#run-yours [data-wave]');
      if (host && R.yours.wave) {
        var w = new window.EBWave(host, {});
        w.setData(R.yours.wave);
        waves.push(w);
      }
    }
    $('#run-grade').innerHTML = gradeHtml(R);
    $('#res').setAttribute('data-state', R.state);
  }

  function addStep(R, st) {
    if (st.kind === 'yours') R.yours = st;
    else if (st.kind === 'ref') R.rows.ref = st;
    else if (st.kind === 'bug') R.rows[st.index] = st;
    else if (st.kind === 'summary') R.summary = st;
  }

  function run() {
    if (!S.prob || S.busy || !S.ed) return;
    var body = snapshot();
    var pid = S.prob.id;
    var R = { pid: pid, yours: null, rows: {}, summary: null, state: 'running', count: 0 };
    S.run = R;
    setBusy('Running your testbench on ' + simName() + '...');
    renderRun(R, true);
    post('/api/run', body).then(function (r) {
      if (S.run !== R) return;
      S.job = r.job;
      updateButtons();
      (function poll() {
        get('/api/run?job=' + encodeURIComponent(r.job) + '&since=' + R.count).then(function (st) {
          if (S.run !== R || !S.prob || S.prob.id !== pid) return;
          st.steps.forEach(function (x) { addStep(R, x); });
          R.count = st.count;
          R.state = st.state;
          if (R.yours && st.state === 'running') $('#busy').textContent = 'Grading your testbench on ' + simName() + '...';
          renderRun(R, false);
          if (st.state === 'running') { setTimeout(poll, 300); return; }
          S.job = null;
          setBusy('');
          if (R.summary && R.summary.progress) refreshProgress(R.summary.progress);
        }).catch(function (e) { if (S.run === R) { S.job = null; fail(e); setBusy(''); } });
      })();
    }).catch(function (e) { if (S.run === R) { S.job = null; fail(e); setBusy(''); } });
  }

  // the Stop control: ends whatever of the run is still going
  function stopRun() {
    if (!S.job) return;
    var job = S.job;
    $('#busy').textContent = 'Stopping...';
    post('/api/stop', { job: job }).catch(function () { /* the run may have ended meanwhile */ });
  }

  function gotoError(tab, line) {
    if (!S.ed) return;
    selectTab(tab);
    S.ed.goto(Number(line));
  }

  function synthResult(st) {
    var r = st.result || {};
    var html = head('Synthesize');
    if (st.state === 'running') {
      return html + status('Running', 'Vivado is synthesizing for ' + esc(S.state.part) + '. ' + Math.round(st.elapsed || 0) + ' s so far.');
    }
    if (st.state !== 'done') {
      return html + status('Vivado did not finish', esc((r.errors || [])[0] || '')) + msgsHtml((r.errors || []).join('\n')) +
        '<p class="steps">' + toolBox(r.log_tail || '', 'Show Vivado messages...') + '</p>';
    }
    var rows = [['LUTs', r.luts], ['Flip-flops', r.ffs], ['Block RAM tiles', r.bram], ['DSP blocks', r.dsp]];
    var slow = false;
    (r.clocks || []).forEach(function (c) {
      var mhz = Math.round(10000 / c.period) / 10;
      var path;
      if (c.no_paths) path = 'no path from one flip-flop to another, so nothing to time';
      else if (c.path_ns == null) path = 'not reported';
      else path = c.path_ns.toFixed(2) + ' ns of the ' + c.period + ' ns period' +
        (c.wns < 0 ? ', too slow by ' + (-c.wns).toFixed(2) + ' ns' : '');
      if (c.wns != null && c.wns < 0) slow = true;
      rows.push(['Clock ' + c.name, c.period + ' ns (' + mhz + ' MHz)']);
      rows.push(['Longest path on ' + c.name, path]);
    });
    html += '<p class="steps">Vivado took ' + esc(String(r.secs)) + ' s. ' + toolBox(r.log_tail || '', 'Show Vivado messages...') + '</p>';
    html += status(slow ? 'Too slow' : 'Synthesized',
      (r.clocked ? ((r.clocks || []).length > 1 ? 'The clocks are taken as unrelated: paths between them are not timed. ' : '')
        : 'This design has no clock port, so timing was not checked. ') +
      ((r.params || []).length ? 'Built with ' + esc(r.params.join(', ')) + ', which simulation leaves at the defaults. ' : '') +
      'Numbers for ' + esc(r.top) + ' on ' + esc(r.part) + ', after synthesis and before place and route.');
    html += '<table class="report"><tbody>' + rows.map(function (row) {
      return '<tr><th>' + esc(row[0]) + '</th><td>' + esc(row[1] == null ? 'not reported' : String(row[1])) + '</td></tr>';
    }).join('') + '</tbody></table>';
    return html;
  }

  function showResult(html, res, scroll) {
    var el = $('#res');
    if (!el) return;
    S.hasResult = true;
    if (!S.resOpen) openResult(true);     // opened first, so that a diagram has its width
    el.hidden = false;
    el.innerHTML = html;
    waves = [];
    var host = $('[data-wave]', el);
    if (host && res && res.wave) {
      var w = new window.EBWave(host, {});
      w.setData(res.wave);
      waves.push(w);
    }
    if (scroll) {
      var area = $('#result-area');
      if (stacked()) el.scrollIntoView({ block: 'start' });
      else area.scrollTop = 0;
    }
  }

  function running(action, text) {
    showResult(head(action) + '<p class="running">' + esc(text) + '</p>');
  }

  function fail(e) {
    showResult(head('Error') + status('Could not run', esc(e && e.message ? e.message : String(e)) +
      ' If the server was stopped, start it again with python etherbits.py and reload this page.'), null, true);
  }

  function setBusy(text) {
    S.busy = !!text;
    var b = $('#busy');
    if (b) b.textContent = text || '';
    updateButtons();
  }

  function refreshProgress(progress) {
    if (progress && S.prob) S.prob.progress = progress;
    return loadState().then(function () {
      refreshSide();
      var t = $('.title .mark');
      var item = S.prob && findItem(S.prob.id);
      if (t && item) t.outerHTML = mark(designKind(item), designTitle(item));
    }).catch(function () {});
  }

  // ---- actions --------------------------------------------------------------------------------------
  function snapshot() {
    S.bufs.design = S.ed.get('design');
    S.bufs.tb = S.ed.get('tb');
    // each action saves only the file it runs, so save both now
    S.dirty = true;
    flushSave();
    return { id: S.prob.id, design: S.bufs.design, tb: S.bufs.tb };
  }

  function act(url, action, label, render) {
    if (!S.prob || S.busy || !S.ed) return;
    var body = snapshot();
    var pid = S.prob.id;
    setBusy(label);
    running(action, label);
    post(url, body).then(function (res) {
      if (!S.prob || S.prob.id !== pid) return;
      showResult(render(res), res, true);
      if (res.progress) refreshProgress(res.progress);
    }).catch(function (e) { fail(e); }).then(function () { setBusy(''); });
  }

  function submit() { act('/api/submit', 'Submit design', 'Running the reference testbench on ' + simName() + '...', submitResult); }

  function synthesize() {
    if (!S.prob || S.busy || !S.ed) return;
    var body = snapshot();
    var pid = S.prob.id;
    setBusy('Starting Vivado...');
    running('Synthesize', 'Starting Vivado...');
    post('/api/synth', body).then(function (r) {
      if (r.error) { showResult(head('Synthesize') + status('Could not start Vivado', esc(r.error)), null, true); setBusy(''); return; }
      (function poll() {
        get('/api/synth?job=' + r.job).then(function (st) {
          if (!S.prob || S.prob.id !== pid) { setBusy(''); return; }
          if (st.state === 'running') {
            $('#busy').textContent = 'Vivado is synthesizing. ' + Math.round(st.elapsed) + ' s so far.';
            showResult(synthResult(st));
            setTimeout(poll, 2000);
          } else {
            showResult(synthResult(st), null, true);
            setBusy('');
          }
        }).catch(function (e) { fail(e); setBusy(''); });
      })();
    }).catch(function (e) { fail(e); setBusy(''); });
  }

  // questions are asked inside the page, next to the control that asked
  function ask(where, text, yes, no, onYes) {
    var box = $('#ask-' + where);
    var back = document.activeElement;
    box.innerHTML = '<p>' + text + '</p><button type="button" class="small-btn" data-ask="yes">' + esc(yes) +
      '</button><button type="button" class="small-btn quiet" data-ask="no">' + esc(no) + '</button>';
    box.hidden = false;
    $('[data-ask="yes"]', box).focus();
    box.onclick = function (e) {
      var a = e.target.getAttribute('data-ask');
      if (!a) return;
      box.hidden = true;
      box.innerHTML = '';
      if (a === 'yes') onYes(); else if (back && back.focus) back.focus();
    };
  }

  function fileName(which) { return (which === 'design' ? 'design' : 'tb') + S.prob.ext; }

  function resetFile() {
    var which = S.tab;
    if (which !== 'design' && which !== 'tb') return;
    ask('code', 'Replace ' + esc(fileName(which)) + ' with the starter code? Undo (Ctrl + Z) in the editor brings your version back until you leave the page.', 'Replace it', 'Keep mine', function () {
      post('/api/reset', { id: S.prob.id, which: which }).then(function (r) {
        S.ed.set(which, which === 'design' ? r.design : r.tb);
        S.bufs[which] = S.ed.get(which);
        selectTab(which, true);
      }).catch(function (e) { fail(e); });
    });
  }

  // the learner's own testbench from an earlier problem; the site never hands one out
  function copyTestbench() {
    var box = $('#pick-tb');
    if (!box.hidden) { box.hidden = true; return; }
    get('/api/mytbs?id=' + encodeURIComponent(S.prob.id)).then(function (r) {
      if (!r.items.length) {
        box.innerHTML = '<p>You have not saved a testbench of your own for an earlier problem yet. Testbenches are saved as you type.</p>';
      } else {
        box.innerHTML = '<p>Copy the testbench you wrote for:</p><ul>' + r.items.map(function (it) {
          return '<li><button type="button" class="linkish" data-from="' + esc(it.id) + '">' + esc(probName(it)) + '</button></li>';
        }).join('') + '</ul>';
      }
      box.hidden = false;
      var first = $('button', box);
      if (first) first.focus();
    }).catch(function (e) { fail(e); });
  }

  function copyFrom(id, title) {
    $('#pick-tb').hidden = true;
    ask('code', 'Replace ' + esc(fileName('tb')) + ' with your testbench from <b>' + esc(title) + '</b>? Undo (Ctrl + Z) brings this one back.', 'Copy it', 'Keep this one', function () {
      get('/api/mytb?id=' + encodeURIComponent(id)).then(function (r) {
        S.ed.set('tb', r.tb);
        selectTab('tb', true);
      }).catch(function (e) { fail(e); });
    });
  }

  function renderSolution() {
    var s = S.solution;
    $('#sol-body').innerHTML = (s.notes ? '<div class="doc">' + md(s.notes) + '</div>' : '') +
      '<h4>design' + esc(s.ext) + '</h4><div id="sol-design"></div>' +
      '<p><button type="button" class="small-btn" data-act="copy" data-which="design">Copy into the Design tab</button></p>' +
      '<h4>Model testbench, tb' + esc(s.ext) + '</h4><div id="sol-tb"></div>' +
      '<p><button type="button" class="small-btn" data-act="copy" data-which="tb">Copy into the Testbench tab</button></p>';
    new window.EBViewer($('#sol-design'), s.design, { label: 'Reference design, read only' });
    new window.EBViewer($('#sol-tb'), s.tb, { label: 'Model testbench, read only' });
    var btn = $('#box-solution [data-act="solution"]');
    if (btn) btn.remove();
  }

  function showSolution() {
    var go = function () {
      post('/api/solution', { id: S.prob.id }).then(function (r) {
        S.solution = r;
        renderSolution();
        var h = $('#sol-body h4');
        if (h) h.scrollIntoView({ block: 'nearest' });
      }).catch(function (e) { fail(e); });
    };
    if (S.prob.progress.design_solved) go();
    else ask('solution', 'Your design has not been accepted yet. Looking is fine, but afterwards close it and type your own version rather than copying.', 'Show the solution', 'Not now', go);
  }

  function copySolution(which) {
    var tab = which === 'design' ? 'the Design tab' : 'the Testbench tab';
    ask('solution', 'Replace the code in ' + tab + ' with this one? Undo (Ctrl + Z) in the editor brings yours back.', 'Replace it', 'Keep mine', function () {
      S.ed.set(which, which === 'design' ? S.solution.design : S.solution.tb);
      selectTab(which, true);
    });
  }

  function revealHint(i) {
    var box = $('.hint[data-i="' + i + '"]');
    var body = $('.hint-body', box);
    var btn = $('[data-act="hint"]', box);
    if (i < S.prob.hints.length) {
      body.hidden = !body.hidden;
      btn.setAttribute('aria-expanded', body.hidden ? 'false' : 'true');
      return;
    }
    post('/api/hint', { id: S.prob.id }).then(function (r) {
      S.prob.hints = r.hints;
      body.innerHTML = md(r.hints[i]);
      body.hidden = false;
      btn.setAttribute('aria-expanded', 'true');
      var next = $('.hint[data-i="' + (i + 1) + '"] [data-act="hint"]');
      if (next) { next.disabled = false; next.removeAttribute('title'); }
    }).catch(function (e) { fail(e); });
  }

  function pageClick(e) {
    var t = e.target;
    var go = t.closest('[data-goto]');
    if (go) {
      e.preventDefault();
      var target = $('[data-head="' + go.getAttribute('data-goto') + '"]');
      if (target) { target.scrollIntoView({ block: 'start' }); target.focus({ preventScroll: true }); }
      return;
    }
    var tog = t.closest('[data-toggle]');
    if (tog) {
      var box = tog.nextElementSibling;
      box.hidden = !box.hidden;
      tog.setAttribute('aria-expanded', box.hidden ? 'false' : 'true');
      tog.textContent = tog.textContent.replace(/^(Show|Hide)/, box.hidden ? 'Show' : 'Hide');
      return;
    }
    var quiz = t.closest('[data-quiz]');
    if (quiz) {
      var ans = quiz.nextElementSibling;
      ans.hidden = !ans.hidden;
      quiz.setAttribute('aria-expanded', ans.hidden ? 'false' : 'true');
      return;
    }
    var err = t.closest('[data-err-tab]');
    if (err) { gotoError(err.getAttribute('data-err-tab'), err.getAttribute('data-err-line')); return; }
    var tab = t.closest('[role="tab"][data-tab]');
    if (tab) { selectTab(tab.getAttribute('data-tab')); return; }
    var from = t.closest('[data-from]');
    if (from) { copyFrom(from.getAttribute('data-from'), from.textContent); return; }
    var a = t.closest('[data-act]');
    if (!a || !S.prob) return;
    var what = a.getAttribute('data-act');
    if (S.busy && what !== 'hint') return;
    if (what === 'reset') resetFile();
    else if (what === 'copytb') copyTestbench();
    else if (what === 'solution') showSolution();
    else if (what === 'copy') copySolution(a.getAttribute('data-which'));
    else if (what === 'hint') revealHint(Number(a.getAttribute('data-i')));
  }

  // what static/js/core.js (the stack map, the packet walk, the latency lab) may use
  var api = {
    get: get, post: post, esc: esc, md: md, setPage: setPage, simName: simName,
    state: function () { return S.state; }, SIM_NAMES: SIM_NAMES, probName: probName,
    problem: function (id) { return findItem(id); },
    stored: function (key, def) { try { var v = localStorage.getItem(key); return v === null ? def : v; } catch (e) { return def; } },
    store: function (key, v) { try { localStorage.setItem(key, String(v)); } catch (e) { /* private mode */ } }
  };

  // ---- start --------------------------------------------------------------------------------------------
  function init() {
    // the simulator menu of the old pages is gone: forget its choice
    try { localStorage.removeItem('eb-sim'); } catch (e) { /* private mode */ }
    // divider positions kept by the old layout are dropped, so that everyone gets the new defaults
    try { OLD_KEYS.forEach(function (k) { localStorage.removeItem(k); }); } catch (e) { /* private mode */ }
    document.addEventListener('keydown', function (e) {
      // Ctrl + Shift + F; inside the editor CodeMirror handles it first and marks it handled
      if (e.defaultPrevented || !S.ed || !(e.ctrlKey || e.metaKey) || !e.shiftKey || e.altKey) return;
      if (e.code !== 'KeyF' && e.key !== 'F' && e.key !== 'f') return;
      e.preventDefault();
      setFull(!S.full);
    });
    setupBar();
    setupTree();
    $('#page').addEventListener('click', pageClick);
    $('#page').addEventListener('keydown', tabKeys);
    window.addEventListener('hashchange', route);
    var pending = null;
    window.addEventListener('resize', function () {
      if (pending) return;
      pending = setTimeout(function () { pending = null; layout(); }, 60);
    });
    window.addEventListener('beforeunload', function () {
      if (S.prob && S.dirty && navigator.sendBeacon) {
        navigator.sendBeacon('/api/save', JSON.stringify({ id: S.prob.id, design: S.bufs.design, tb: S.bufs.tb }));
      }
    });
    loadState().then(function () {
      route();
    }).catch(function (e) {
      $('#page').innerHTML = '<div class="single"><h1>The server did not answer</h1><p>' + esc(e.message) + '</p></div>';
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
