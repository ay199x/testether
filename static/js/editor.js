/* The code editor: CodeMirror 5 (static/vendor/codemirror, MIT) set up as the reference site
   sets it up (theme "neat", indent 4), with our keys on top.

   EBEditor: one editor with one document per tab, so that every tab keeps its own text, cursor
   and undo history. EBViewer: a read-only editor that grows with its text (the solution).

   Keys: Ctrl+Enter runs, Ctrl+S saves, Ctrl+Shift+F gives the editor the whole window, Tab and
   Shift+Tab indent and unindent the selection, and Esc then Tab leaves the editor, so the
   keyboard is never trapped. */
(function (root) {
  'use strict';

  var CM = root.CodeMirror;
  var SPECIAL = /[\t\u00a0\u0000-\u0019\u00ad\u200b-\u200f\u2028\u2029\ufeff]/g;

  function keys(opts) {
    var run = function () { if (opts.onRun) opts.onRun(); };
    var save = function () { if (opts.onSave) opts.onSave(); };
    var full = function (cm) { if (!opts.onFull) return CM.Pass; opts.onFull(); };
    return {
      'Ctrl-Enter': run, 'Cmd-Enter': run, 'Ctrl-S': save, 'Cmd-S': save,
      'Shift-Ctrl-F': full, 'Shift-Cmd-F': full,
      Tab: function (cm) {
        if (cm.getOption('readOnly')) return CM.Pass;
        if (cm.somethingSelected()) { cm.indentSelection('add'); return; }
        var col = cm.getCursor().ch;
        cm.replaceSelection('    '.slice(0, 4 - (col % 4)), 'end');
      },
      'Shift-Tab': function (cm) {
        if (cm.getOption('readOnly')) return CM.Pass;
        cm.indentSelection('subtract');
      }
    };
  }

  // Esc arms the next Tab to move the focus on instead of indenting. In a read-only document
  // Tab always moves the focus on: there is nothing to indent.
  function escapeThenTab(cm) {
    var armed = false;
    cm.on('keydown', function (cm, e) {
      if (e.key === 'Escape') { armed = true; return; }
      if (e.key === 'Tab' && (armed || cm.getOption('readOnly'))) { e.codemirrorIgnore = true; armed = false; return; }
      if (e.key !== 'Shift') armed = false;
    });
  }

  function base(opts, extra) {
    var o = {
      lineNumbers: true, theme: 'neat', mode: 'verilog', indentUnit: 4, tabSize: 4,
      indentWithTabs: false, matchBrackets: true, specialChars: SPECIAL,
      extraKeys: keys(opts), inputStyle: 'textarea', spellcheck: false
    };
    for (var k in extra) o[k] = extra[k];
    return o;
  }

  function label(cm, text) {
    var input = cm.getInputField();
    input.setAttribute('aria-label', text);
    input.setAttribute('autocapitalize', 'off');
    input.setAttribute('autocomplete', 'off');
  }

  function EBEditor(host, opts) {
    this.opts = opts || {};
    this.docs = {};
    this.meta = {};
    this.current = null;
    host.classList.add('ed');
    this.cm = CM(host, base(this.opts, { value: '' }));
    escapeThenTab(this.cm);
  }

  // adds (or replaces) the document of one tab. Each document reports its own changes, so a
  // tab that is not open (filled by Copy into the tab, say) is saved too.
  EBEditor.prototype.add = function (name, text, meta) {
    var self = this;
    var doc = CM.Doc(text || '', 'verilog');
    this.docs[name] = doc;
    this.meta[name] = meta || {};
    doc.on('change', function () {
      if (!self.meta[name].readOnly && !self.quiet && self.opts.onChange) self.opts.onChange(name, doc.getValue());
    });
  };

  EBEditor.prototype.show = function (name) {
    if (!this.docs[name]) return;
    this.current = name;
    var m = this.meta[name];
    this.cm.swapDoc(this.docs[name]);
    this.cm.setOption('readOnly', m.readOnly ? true : false);
    label(this.cm, m.label || 'Code editor');
    this.cm.getWrapperElement().classList.toggle('readonly', !!m.readOnly);
    this.refresh();
  };

  EBEditor.prototype.get = function (name) { return this.docs[name] ? this.docs[name].getValue() : ''; };

  // sets a tab's text as one edit, so that Undo can bring the old text back
  EBEditor.prototype.set = function (name, text, quiet) {
    var doc = this.docs[name];
    if (!doc) return;
    this.quiet = !!quiet;
    doc.setValue(text);
    this.quiet = false;
  };

  EBEditor.prototype.focus = function () { this.cm.focus(); };

  // puts the cursor at the start of a line (1 = the first) of the open tab and shows it
  EBEditor.prototype.goto = function (line) {
    var at = { line: Math.max(0, line - 1), ch: 0 };
    this.cm.focus();
    this.cm.setCursor(at);
    this.cm.scrollIntoView(at, 80);
  };
  EBEditor.prototype.refresh = function () { this.cm.refresh(); };

  function EBViewer(host, text, opts) {
    opts = opts || {};
    host.classList.add('ed', 'ed-auto');
    this.cm = CM(host, base(opts, { value: text || '', readOnly: true, viewportMargin: Infinity }));
    this.cm.getWrapperElement().classList.add('readonly');
    escapeThenTab(this.cm);
    label(this.cm, opts.label || 'Read-only code');
  }
  EBViewer.prototype.refresh = function () { this.cm.refresh(); };

  root.EBEditor = EBEditor;
  root.EBViewer = EBViewer;
})(window);
