# How lessons and problems are written

The model is `problems/00-toolbox/03-generate-loops.ebp`. Read it before writing anything.
The teaching style follows learncpp.com: a story that starts from a problem, not a list of facts.

## Shape of a lesson

1. **Start with a problem the reader can feel.** Show code that works but hurts (copy-paste,
   a bug that hides, a design that cannot grow). Never open with a definition.
2. **Introduce the new thing as the cure**, in the smallest piece of code that shows it.
3. **Trace what actually happens.** Show what the tool turns the code into, or walk a few clock
   cycles in a table or waveform. For anything with bits and XORs, work a tiny example by hand
   (3 or 4 bits wide) before the real width.
4. **Show where it stops working.** Give the failing code and let the reader say why it fails.
5. **Answer the natural objection** ("why bother?", "isn't that the same as ...?").
6. **Teach the testbench idea this problem needs** in its own section near the end, and give
   the plan for the learner's testbench there in words: what to drive, what to check, and in
   which order (see "Testbenches" below).
7. **Summary** as a short list, then one or two quiz questions with hidden answers.

Length: 700 to 1100 words, 5 to 9 code snippets of 3 to 15 lines. Each snippet is followed by
prose that says what it does. One idea per lesson. If you need two, make two problems.

## Voice

- Second person, conversational, medium sentences. Explain the reason behind every rule.
- Plain words. Define a term the first time it appears, in bold, and never use it before that.
- Tie the lesson to Ethernet whenever it is honest to do so (8 ns per byte, 12 idle bytes, ...).
- No filler, no jokes that need culture to land, no "simply" or "just".
- Callouts are block quotes that start with a bold label. Use only these labels:
  `Rule`, `Warning`, `Key insight`, `For advanced readers`, `In the real code`. At most four per lesson.
- Mention Forencich's file where the same construct appears (`rtl/axis_gmii_tx.v`, ...), after
  checking it in `ref/verilog-ethernet`.

## Markdown that the site renders

Headings (`##`, `###`), paragraphs, bold, italic, inline code, fenced code (use ```` ```verilog ````),
lists (one level), tables, block quotes, and quiz blocks:

    :::quiz
    Question
    :::answer
    Answer
    :::

Timing diagrams use a ```` ```wave ```` block. No images, no HTML.

    ```wave
    clk   pppppp
    rst   1.0...
    d     x.==== 0f 3c a5 ff
    q     0..=== f0 c3 5a
    ```

- One signal per line: the name, then the wave, then (for buses) the values to write inside it.
- Each character of the wave is one clock cycle:

  | Character | Meaning |
  |---|---|
  | `0` `1` | low, high |
  | `x` | unknown (drawn hatched) |
  | `z` | high impedance (drawn as a line in the middle) |
  | `.` | the value of the cycle before, unchanged |
  | `=` | a bus takes a new value; the next value from the list after the wave is written in it |
  | `p` | a clock cycle that starts with a rising edge (`n`: with a falling edge); `.` after it repeats it |

- A line starting with `#` is a comment. Signals may have waves of different lengths.
- For data on both clock edges (stage 5), a column may stand for half a cycle or a quarter of one.
  The clock is then drawn as levels, `1010...` or `1100...`, instead of `p`, and the text says how
  long a column is.
- The diagram is drawn by the same code and in the same style as the timing diagram under a
  result, with a dotted line at each cycle and the cycle numbers along the bottom.
- Keep it short: a diagram that needs more than about 16 cycles or 6 signals belongs in a
  testbench, not in a lesson. `tests/lint_problems.py` parses every block with the site's rules
  and fails one that cannot be drawn or has more than 16 cycles (where the clock is drawn as
  levels, its periods are the cycles).

## The task

- Say exactly what to build: module name, a parameter table, a port table, numbered behaviour rules.
- One sentence on why this module matters for the Ethernet core.
- List the planted bugs in words, so the learner knows what the testbench must catch. That list
  is the testbench's to-do list.
- The learner adds about 20 to 40 lines to the starter. More than that means the problem is too big.
- When the learner's part of the design is under about 15 lines, the task says that the weight of
  the problem is on the testbench.

## Starter files

- The starter design has the full module header and one comment where the code goes. It must
  compile, and it must fail the reference testbench (`selftest` checks that it compiles and runs
  against it, and does not pass). A problem that extends the last one may start from the last
  problem's reference design.
- The starter testbench is the bare shell, exactly three lines: `module tb;`, one comment line,
  `endmodule`. The learner writes every testbench from scratch, so that the course teaches
  verification as much as design. `selftest` checks the shell and that it compiles next to the
  starter design; Run my testbench on the shell says that there is nothing to grade yet.
- The one exception is a UVM problem (`uvm: yes`): its starter testbench is a skeleton of the
  package, agents, environment and test, with the bodies to fill in. It must compile with the
  reference design.
- The site never hands out a testbench. A learner who wants to start from an earlier one uses
  *Copy my testbench from...*, which copies the learner's own saved testbench of an earlier
  problem. A lesson whose testbench grows from the last problem's says so in its plan.

## Testbenches

- The learner's testbench: the testing section of the lesson gives the plan in words (what to
  drive, what to check, in which order) and shows every new technique as a snippet. Every
  system task and testbench construct the model testbench uses (`task`, `repeat`, `fork`,
  `wait`, `disable`, `@`, delays, `$random`, `realtime`, arrays, queues and so on) appears first
  in a lesson snippet of the same problem or of an earlier one. `tests/lint_problems.py` checks
  this ("taught before used").
- Reference testbench (`@@ ref tb`): directed cases first so that every planted bug is caught
  for certain, then random stimulus against a model written inside the testbench. Print at most
  six mismatch lines, each with time, inputs, got and expected. Test at least two parameter
  settings for any parameterized module, including the smallest legal one.
- Model testbench (`@@ solution tb`): the testbench we wish the learner had written. Short,
  commented by intent, and it must catch every planted bug.
- Expected values come from a different formulation than the design, never from a copy of it.
- No behaviour that the Verilog standard leaves open: no reliance on `$random` values for
  catching a bug, no out-of-range selects, no races at the clock edge.
- All Verilog is plain ASCII, comments and `$display` strings included, so that every simulator
  on Windows and on Linux reads and prints the same bytes. Lesson text may use any character.

## Planted bugs

- Three or four per problem. Each is a complete design with exactly one realistic mistake:
  off by one, a missing case, a signal ignored, a wrong width, a reset that is incomplete.
- At least one must survive a lazy testbench (single parameter value, no corner cases, no
  backpressure). The description is one plain sentence and is shown to the learner after grading.
- Every planted bug stays inside defined behaviour so that all simulators agree on it.

## Hints and solution notes

- Three hints: a nudge, then the idea, then nearly the answer. Hint 2 always includes a
  testbench hint.
- Solution notes say why the design is shaped that way and what each part of the model
  testbench is aimed at. A `For advanced readers` note may point at how Forencich does it.

## Meta block

    title:   shown in the sidebar
    top:     design module name (used by Synthesize)
    clock:   clock port name, or none. Several ports may be listed, each with its own period in
             ns if it differs from config.json: `s_clk m_clk=10`. Synthesize declares them
             asynchronous to each other and reports the longest path of each.
    lang:    verilog (default) or sv
    sim:     any (default) or xsim
    uvm:     yes when the testbench needs -L uvm
    design:  given for a testbench-only problem: the starter design is the finished design, and
             selftest checks that instead of the starter failing
    uses:    earlier problem ids whose designs this one builds on, for example 07-memories
             (the number may be left off). They are compiled next to design.v: the learner's
             accepted design when there is one, otherwise the reference. selftest always uses
             the reference. The page shows each as a read-only tab of the editor.
    synth_params:  parameters of the top module that Synthesize sets and simulation does not,
             as name=value pairs, for example TARGET=XILINX (the vendor primitives of stage 5)
    time_limit:  simulated time after which a run is stopped, for example 5ms (default 1ms, added
             in M1). Set it to about ten times what the reference testbench needs.
    wall_limit:  seconds of real time a run may take, for example 60s, when the reference run is
             slow for a good reason (added in M5; only 09-lfsr-full has one). It only raises the
             limit in config.json (20 s for Icarus, 240 s for xsim). Size it so that a correct
             design passes on a machine three times slower than the build machine.
    source:  one sentence on where this appears in verilog-ethernet

Input files for a testbench go in `@@ data <file name>` sections (from stage 6): each is written
next to the sources of every run, the learner's and selftest's alike, and is not compiled.
Frames use the hex format of `tools/frames.py` (one byte per line, bit 8 set on the last byte of
a frame); build them with that script and check new kinds against scapy
(`tests/check_frames.py`). A testbench that writes `out_frames.hex` in the same format gets a
capture to download.

## Conventions for new problems

Followed by every problem from stage 0 problem 6 on.

- **Design files.** The first lines are `` `resetall ``, `` `timescale 1ns / 1ps ``,
  `` `default_nettype none ``; the last line, after `endmodule`, is `` `resetall `` (as in
  verilog-ethernet; the simulator prelude makes this safe).
- **RTL.** `_reg` / `_next` pairs, one `always @*` with defaults first, one clocked block with
  `if (rst)` at the end resetting only control registers, `localparam` state names `STATE_*`.
  Keep Forencich's module, port and register names where the module is the same thing, and the
  synthesis attributes the real file puts on registers and memories, with one "In the real
  code" note in the lesson that introduces them.
- **Testbenches.** `` `timescale 1ns / 1ps ``, `module tb`, `always #4 clk = ~clk;`, drive on
  `negedge`, a check task, an `errors` counter, `$display("t=%0d ns: ...")`,
  `$dumpfile("dump.vcd"); $dumpvars(0, tb);`, the verdict `TEST PASSED` or
  `TEST FAILED: ...` printed once, then `$finish`. Compare with `!==`.
- **Reference testbench.** Directed cases that catch every planted bug for certain, then random
  stimulus (`integer seed = N; $random(seed)`) against a model written differently; at most six
  mismatch lines; two parameter settings (the smallest legal one included) for a parameterized
  module. Set `time_limit` for a long one. It may stop dumping (`$dumpoff`) after its directed
  part so that the diagram stays whole; mismatches in the random part are then reported in text.
- **Model testbench.** Short stories, one per planted bug, commented by intent, using only what
  the lessons have shown.
- **Starter testbench.** The bare shell (see "Starter files").
- **Lesson.** 700 to 1100 words, 5 to 9 code snippets of at most 15 lines, at most 4 callouts,
  `## Summary` and one or two quizzes, `wave` blocks with short labels, a testing section that
  ends with the plan for the learner's testbench. A diagram that shows what the design does is
  confirmed against a simulation of the solution; a number or claim is checked by a script or
  against the real file.
- **Task.** Port table, numbered rules, why it matters, the planted bugs listed.
- **Hints and bugs.** Three hints, hint 2 with a testbench hint. Three or four planted bugs,
  each one mistake in one rule.
- **Per problem.** `python tests/lint_problems.py <id>` clean; `selftest --only <id> --sim
  iverilog` while iterating, then `--sim all`; every lesson diagram drawn at 1280 and 800 px with
  no label dropped (`python tests/browser/lesson_view.py <id>`).
- **Exceptions.** A rule may be waived only in `WAIVERS` in `tests/lint_problems.py`, with the
  reason beside it. Today the only entry is the eleven snippets of the first lesson.
