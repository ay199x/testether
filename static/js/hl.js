/* Verilog / SystemVerilog syntax highlighting. No dependencies. */
(function (root) {
  'use strict';

  var WORDS = ('module endmodule input output inout wire reg integer real time parameter localparam ' +
    'assign always initial begin end if else case casez casex endcase default for while repeat forever ' +
    'function endfunction task endtask generate endgenerate genvar posedge negedge or and not xor nand nor ' +
    'xnor signed unsigned defparam wait disable fork join event tri supply0 supply1 ' +
    'logic bit byte int shortint longint always_ff always_comb always_latch typedef enum struct union ' +
    'packed class endclass extends virtual interface endinterface modport package endpackage import ' +
    'program endprogram property endproperty sequence endsequence assert assume cover constraint rand ' +
    'randc new this super static automatic const return break continue foreach do unique priority ' +
    'string void clocking endclocking covergroup endgroup coverpoint bins local protected pure extern final')
    .split(' ');
  var KW = {};
  WORDS.forEach(function (w) { KW[w] = 1; });

  function esc(s) {
    return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  }

  // 1 comment, 2 string, 3 `directive, 4 $system task, 5 number, 6 identifier
  var TOKEN = /(\/\/[^\n]*|\/\*[\s\S]*?(?:\*\/|$))|("(?:\\.|[^"\\\n])*"?)|(`[A-Za-z_]\w*)|(\$[A-Za-z_]\w*)|(\d+'[sS]?[bBoOdDhH][0-9a-fA-FxXzZ_?]+|'[sS]?[bBoOdDhH][0-9a-fA-FxXzZ_?]+|\b\d[\d_]*(?:\.\d+)?\b)|([A-Za-z_]\w*)/g;

  function highlight(code) {
    var out = '';
    var last = 0;
    var m;
    TOKEN.lastIndex = 0;
    while ((m = TOKEN.exec(code)) !== null) {
      var text = m[0];
      if (m.index > last) out += esc(code.slice(last, m.index));
      var cls = m[1] ? 'c' : m[2] ? 's' : m[3] ? 'd' : m[4] ? 'y' : m[5] ? 'n' : (KW[text] ? 'k' : '');
      out += cls ? '<span class="tk-' + cls + '">' + esc(text) + '</span>' : esc(text);
      last = m.index + text.length;
    }
    return out + esc(code.slice(last));
  }

  root.EBEscape = esc;
  root.EBHighlight = highlight;
})(typeof window !== 'undefined' ? window : globalThis);
