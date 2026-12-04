/* A small Markdown renderer for lessons. Supports headings, paragraphs, fenced code,
   lists, tables, block quotes used as callouts, ```wave timing diagrams, and quiz blocks:

   :::quiz
   Question
   :::answer
   Answer
   :::
*/
(function (root) {
  'use strict';

  var esc = root.EBEscape;

  function code(text, lang) {
    var verilog = /^(verilog|sv|systemverilog|v)$/.test(lang || '');
    return verilog && root.EBHighlight ? root.EBHighlight(text) : esc(text);
  }

  function inline(text) {
    // lift code spans out first so that bold and italic can wrap around them
    var spans = [];
    var s = text.replace(/`([^`]+)`/g, function (all, body) {
      spans.push('<code>' + esc(body) + '</code>');
      return '\u0001' + (spans.length - 1) + '\u0002';
    });
    s = esc(s);
    s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    s = s.replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?![*\w])/g, '$1<em>$2</em>');
    s = s.replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
    s = s.replace(/\[([^\]]+)\]\((#\/[^)\s]*)\)/g, '<a href="$2">$1</a>');
    return s.replace(/\u0001(\d+)\u0002/g, function (all, n) { return spans[Number(n)]; });
  }

  function cells(line) {
    return line.trim().replace(/^\||\|$/g, '').split('|').map(function (c) { return c.trim(); });
  }

  function startsBlock(line) {
    return /^(#{1,4} |```|>|:::|\s*[-*] |\s*\d+\. |---+\s*$)/.test(line) || /^\|.*\|\s*$/.test(line);
  }

  var NOTE = /^<p><strong>(Warning|Key insight|For advanced readers|Tip|Rule|Best practice|In the real code)/;
  var ICON_WARN = '<svg class="callout-icon" viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="9" fill="#222222"/>' +
    '<rect x="8.8" y="4.2" width="2.4" height="7.6" rx="1" fill="#ffffff"/><circle cx="10" cy="14.6" r="1.4" fill="#ffffff"/></svg>';
  var ICON_INFO = '<svg class="callout-icon" viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="9" fill="#222222"/>' +
    '<circle cx="10" cy="5.6" r="1.4" fill="#ffffff"/><rect x="8.8" y="8.2" width="2.4" height="7.6" rx="1" fill="#ffffff"/></svg>';

  function render(src) {
    var lines = String(src || '').replace(/\r\n?/g, '\n').split('\n');
    var out = [];
    var i = 0;
    var m;
    while (i < lines.length) {
      var line = lines[i];
      if (!line.trim()) { i++; continue; }

      if ((m = /^```\s*(\w*)\s*$/.exec(line))) {
        var buf = [];
        i++;
        while (i < lines.length && !/^```\s*$/.test(lines[i])) buf.push(lines[i++]);
        i++;
        if (m[1] === 'wave') {
          out.push('<div class="timingbox lesson-wave" data-src="' + esc(buf.join('\n')).replace(/"/g, '&quot;') + '"></div>');
        } else {
          out.push('<pre class="code"><code>' + code(buf.join('\n'), m[1]) + '</code></pre>');
        }
        continue;
      }

      if (/^:::quiz\s*$/.test(line)) {
        var q = [];
        var a = [];
        var answering = false;
        i++;
        while (i < lines.length && !/^:::\s*$/.test(lines[i])) {
          if (/^:::answer\s*$/.test(lines[i])) answering = true;
          else (answering ? a : q).push(lines[i]);
          i++;
        }
        i++;
        out.push('<div class="box box-hint quiz"><div class="quiz-q">' + render(q.join('\n')) + '</div>' +
          '<button type="button" class="hint-toggle" data-quiz aria-expanded="false">Answer...</button>' +
          '<div class="hint-body" hidden>' + render(a.join('\n')) + '</div></div>');
        continue;
      }

      if ((m = /^(#{1,4}) (.*)$/.exec(line))) {
        out.push('<h' + m[1].length + '>' + inline(m[2]) + '</h' + m[1].length + '>');
        i++;
        continue;
      }

      if (/^---+\s*$/.test(line)) { out.push('<hr>'); i++; continue; }

      if (/^>/.test(line)) {
        var quote = [];
        while (i < lines.length && /^>/.test(lines[i])) quote.push(lines[i++].replace(/^> ?/, ''));
        var inner = render(quote.join('\n'));
        var kind = NOTE.exec(inner);
        var cls = kind ? ' callout-' + kind[1].toLowerCase().replace(/[^a-z]+/g, '-') : '';
        var icon = kind && /Warning|Rule/.test(kind[1]) ? ICON_WARN : ICON_INFO;
        out.push('<div class="callout' + cls + '">' + icon + inner + '</div>');
        continue;
      }

      if (/^\|.*\|\s*$/.test(line) && i + 1 < lines.length && /^\|[\s:|-]+\|\s*$/.test(lines[i + 1])) {
        var head = cells(line);
        var rows = [];
        i += 2;
        while (i < lines.length && /^\|.*\|\s*$/.test(lines[i])) rows.push(cells(lines[i++]));
        out.push('<table><thead><tr>' +
          head.map(function (c) { return '<th>' + inline(c) + '</th>'; }).join('') +
          '</tr></thead><tbody>' +
          rows.map(function (r) {
            return '<tr>' + r.map(function (c) { return '<td>' + inline(c) + '</td>'; }).join('') + '</tr>';
          }).join('') + '</tbody></table>');
        continue;
      }

      if ((m = /^\s*([-*]|\d+\.) /.exec(line))) {
        var ordered = /\d/.test(m[1]);
        var itemRe = ordered ? /^\s*\d+\. (.*)$/ : /^\s*[-*] (.*)$/;
        var items = [];
        while (i < lines.length) {
          var im = itemRe.exec(lines[i]);
          if (im) { items.push(im[1]); i++; }
          else if (items.length && /^\s{2,}\S/.test(lines[i])) { items[items.length - 1] += ' ' + lines[i].trim(); i++; }
          else break;
        }
        var tag = ordered ? 'ol' : 'ul';
        out.push('<' + tag + '>' + items.map(function (it) { return '<li>' + inline(it) + '</li>'; }).join('') + '</' + tag + '>');
        continue;
      }

      var para = [];
      while (i < lines.length && lines[i].trim() && !(para.length && startsBlock(lines[i]))) {
        para.push(lines[i++].trim());
      }
      out.push('<p>' + inline(para.join(' ')) + '</p>');
    }
    return out.join('\n');
  }

  root.EBMarkdown = render;
})(typeof window !== 'undefined' ? window : globalThis);
