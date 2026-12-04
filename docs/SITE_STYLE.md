# Site style

The pages follow the look of HDLBits (https://hdlbits.01xz.net), measured from its computed
styles at window widths 1280 and 800. Every new page (stack map, packet walk, latency lab) is
built from the values and parts below, with the classes in `static/css/style.css`. Nothing here
is copied from that site's files: the values were read off the rendered pages and the CSS is
our own.

## Fonts

The reference draws body text with Roboto Light (weight 300), headings with Open Sans Bold
(700), code with Roboto Mono and result panels with Raleway. All four are bundled under
`static/fonts/` (SIL Open Font License 1.1, from the google/fonts repository, the licence beside
each) and declared with `@font-face` at the top of the stylesheet, so they look the same on every
machine and need no network. No font differs from the reference.

| Use | Stack | Weight | Notes |
|---|---|---|---|
| Body (`--sans`) | Roboto (bundled), then "Segoe UI", "Noto Sans", Ubuntu, Arial, sans-serif | 300 | italic from the bundled italic file |
| Headings (`--head`) | "Open Sans" (bundled), then "Segoe UI", "Noto Sans", Ubuntu, Arial, sans-serif | 700 | |
| Code (`--mono`) | "Roboto Mono" (bundled), then Consolas, "Cascadia Mono", "DejaVu Sans Mono", "Liberation Mono", monospace | 400 | the editor too; `font-variant-ligatures: none` everywhere |
| Result panels (`--panel`) | Raleway (bundled), then "Segoe UI", "Noto Sans", Ubuntu, Arial, sans-serif | 400 | headings inside keep `--head`; messages keep `--mono` |
| Buttons in boxes | body stack | 400 | |
| Timing diagrams | Arial, Helvetica, sans-serif | 400 | 14px names, 12px bus values, 11px time labels |

## Sizes

Root size 16px. Line height 1.6 for text.

| Element | Size / line height | Margin |
|---|---|---|
| Page title `h1` | 44px / 44px | 0 |
| Page section (`h2` on home and problem sets) | 37px / 37px | 29.6px 0 14.8px |
| Lesson section, box title (`h3` look) | 27px / 27px | 21.6px 0 10.8px |
| Lesson subsection | 23px / 23px | 19px 0 9px |
| Contents title | 19.2px | 15.36px 0 7.68px |
| Paragraph | 16px / 25.6px | 11.2px 0 4px |
| Inline code | 16px mono, padding 2px 5px 1px | |
| Code block | 15px mono / 25.6px, padding 3.76px 0 3.76px 15px | 0 0 8px |
| Sidebar | 12.8px / 20.48px | |
| Previous/next strip under the title | 16px / 25.6px, padding-top 4.2px, 2px rule under it | 6px 0 16px |
| Small grey labels ("Previous", "Next") | 12.8px | |
| Result title `h2` | 32px | 25.6px 0 12.8px |
| Result section `h3` | 24px | 19.2px 0 9.6px |
| Result explanation | 16px | 16px 0 16px 16px |
| Result messages | 12.96px mono | 12.96px 0 |
| Editor of the problem page | 12px mono / 18px; A- and A+ step through 12, 13, 14, 15, 16, 18, 20 px, lines 1.5 times the size, remembered in the browser | |
| Read-only code in the solution box | 13px mono / 20.8px | |
| Editor tab | 15px `--head` 700 / 20px, file name 11.5px mono 400 | padding 5px 14px 4px |
| Editor controls (A-, A+, Full window) | 12.8px body / 18px, 1px `--box-border`, `--tab-idle` | padding 1px 7px, 3px apart |
| Line under the tabs (contract, used design) | 12.8px / 20px | 6px 0 5px |
| Divider | 7px thick, 1px #dddddd edges, grip 28px of 3px dots | |
| Footer | 12px, list items 9.72px | |

## Colours

| Token | Value | Where |
|---|---|---|
| `--ink` | #222222 | text |
| `--link` | #008cba | links |
| `--link-hover` | #0078a0 | links under the pointer |
| `--bar` | #01579b | top bar |
| `--bar-hover` | #0288d1 | top bar item under the pointer |
| `--bar-button` | #008cba | Search button, small blue buttons |
| `--rule-blue` | #c6e9f2 | 2px rule under and over the previous/next strip |
| `--side-current` | #b3e5fc | current problem in the sidebar |
| `--side-hover` | #d9f3ff | sidebar row under the pointer |
| `--box-border` | #999999 | 1px border of every box |
| `--box-grey` | #f9f9f9 | plain box (module ports, used designs) |
| `--box-hint` | #f4f8ff | hint and quiz boxes |
| `--box-code` | #fff8e8 | the design box and the testbench box |
| `--box-note` | #fafafa, border #cccccc | lesson callouts |
| `--toc` | #f8f8f8 | Contents box |
| `--code-bg` / `--code-border` | #f8f8f8 / #dfdfdf | inline code |
| `--go` / `--go-edge` | #5da423 / #457a1a | the action buttons (2px outset border) |
| `--quiet-button` | #909090 | Show solution |
| `--muted` | #aaaaaa | "Previous", "Next", time axis labels |
| `--mark-none` | #d8d8d8 | mark: not tried |
| `--mark-tried` | #ffb300 | mark: tried, not done |
| `--mark-done` | #4caf50 | mark: done |
| `--result-bg` | #f6f6f6 | result panel |
| `--msg-error` | #ff0000, bold | compile errors, TEST FAILED |
| `--msg-tool` | #77aa77 | tool messages inside "Show simulator messages" |
| `--msg-box` | white, border #a7d7f9 | the message box |
| `--plain-link` | #0000ee, underlined | links inside result panels, "Hint..." (#0000ff) |
| `--wave-bad` | 3px #ff6666 | timing diagram box after a failure |
| `--wave-good` | 1px #cccccc | timing diagram box after a pass |
| `--wave-label` | #0041c4 | signal names and group labels in timing diagrams |
| `--wave-grid` | #e1e1e1, dotted | one line per clock period |
| `--tab-idle` | #eeeeee | an editor tab that is not open (the open one takes `--box-code`) |
| `--lab-slow-bg` | #fff3e0 | a row of the lab's table of one packet where it took longer than the reference |
| `--lab-less-bg` / `--lab-less` | #edf6ea / #3d7a21 | a row where it took less than the reference: the row's background, and its words |
| Editor | gutter #f7f7f7, gutter rule #dddddd, line numbers #999999 | |
| Editor tokens | keyword #0000ff bold, comment #aa8866, string #aa2222, number #33aa33, directive #555555, system task #007777 bold | the "neat" theme of CodeMirror has the same values; lesson code uses our highlighter |

## Layout

- **Top bar**: 45px high, full width. Our name as plain text at the left (20.8px, weight 300,
  white), then the menus, then the search box at the right. Menu items are 15px bold white,
  padding 0 35px 0 15px, with a small down triangle (5px, white at 40%) 15px from the right edge.
  The open menu is a column of 45px rows in the bar colour.
- **Problem page: a split view** (the user's own arrangement; the look inside it is the
  reference's). It fills the window under the bar. The left pane, scrolling on its own, holds
  everything to read: title, previous/next strip, lesson, task, hints, solution, and the strip of
  neighbouring problems; it starts 32px under the bar, padding 0 24px 0 15px. A vertical divider
  follows, then the right pane: one code box (`--box-code`) with the editor's tabs, the line under
  them, the editor and one row of the four action buttons, then, once there is a result, a
  horizontal divider and the result of the last action, scrolling on its own. The proportions
  come from the measurements below (M5): the reading pane takes 38% of the width, so the code
  pane is the wider one. The result takes no room until the first result; then it opens at 38%
  of the right pane's height, a "Close the result" link at its top right closes it again (a
  "Show the result" link beside the buttons brings it back), and the editor always takes all the
  height the result does not. Both divider positions are remembered in the browser (keys
  `eb-read-share`, `eb-result-share`; the keys of the old layout are removed when the page
  starts), and a double click puts a divider back. **Full window** (a control at the right of the
  tabs, and Ctrl + Shift + F with the focus in the editor or not) gives the code pane the whole
  window, bar included, and brings the page back. At rest the editor shows 33 lines and 94
  columns at 1280 x 800 and 49 lines and 149 columns at 1920 x 1080 (floors in the page pass: 30
  and 90, 45 and 110). The problem tree is not a column here: a **Problems** button in the bar
  (after our name, 15px bold white, three white bars at its left) opens it as a drawer over the
  left edge.
- **Page without sidebar** (home, problem sets): one column, at most 1200px wide, centred,
  15px padding each side.
- **Below 1025px** the menus fold into a "MENU" button with three bars at the right of the bar.
- **Below 1000px** the problem page stacks: the reading pane first (30px each side), then the
  code box with a 440px editor, then the result. The dividers are hidden.

## Measured proportions of two coding sites (M5)

Measured on 2026-11-18 in a browser at 1280 x 800 and 1920 x 1080, on LeetCode's "Two Sum" and
LeetGPU's "Vector Addition", without signing in. Only proportions and sizes were taken from them;
the look stays ours. Lines and columns are what the editor shows at rest; columns are the text
area's width (without the line numbers and a scrollbar) over the measured character width.

| Site, window | Editor pane share of the width | Editor : console, share of the pane's height | Code font | Lines | Columns |
|---|---|---|---|---|---|
| LeetCode, 1280 x 800 | 626 px, 49% (reading 49%) | at rest the console is folded to its 36px header; opened, 348 : 386 px (47 : 52%) | Consolas 13px on 18px lines (7.15 px a character) | 30 at rest (a visitor's sign-in strip takes about 80 px), 11 opened | 78 |
| LeetCode, 1920 x 1080 | 946 px, 49% | folded at rest; opened, 452 : 562 px (44 : 55%) | same | 46 at rest, 16 opened | 123 |
| LeetGPU, 1280 x 800 | 745 px, 58% (reading 495 px, 39%) | 503 : 213 px (70 : 29%), the console always open | Consolas 14px on 19px lines (7.70 px) | 24 | 86 |
| LeetGPU, 1920 x 1080 | 1129 px, 59% (reading 751 px, 39%) | 699 : 297 px (70 : 30%) | same | 34 | 136 |

- Neither site lets a visitor run code: LeetCode shows "log in / sign up to run or submit", and
  LeetGPU's Run opens "Sign In To Continue". So "after a run" was measured as LeetCode's console
  opened by its own control (what a run does there), and LeetGPU's console, which keeps its share
  whether or not anything ran.
- What we took: the reading pane at LeetGPU's share, rounded down (38%); the console folded at
  rest, as LeetCode does, and opened under the 40% cap (38%), nearer LeetGPU's 30% than
  LeetCode's 52%; 12px Roboto Mono on 18px lines, whose characters are 7.20 px wide, as wide as
  LeetCode's 13px Consolas. That gives us 33 lines and 94 columns at 1280 x 800 and 49 lines and
  149 columns at 1920 x 1080, more than either site shows at rest.

## Parts

- **Problem tree** (in the drawer): one row per stage with a triangle (right when closed, down when open). The open
  stage is bold. Problem rows are indented 12.8px, links #008cba with padding 2.56px 0 2.56px 3.2px,
  and the marks before the title. The current problem's row is #b3e5fc and bold. Hover #d9f3ff.
- **Marks**: a circle outline when not tried, an amber circle with a bar when tried, a green circle
  with a tick when done. Each problem has two: design, then testbench. Drawn as inline SVG.
- **Problem drawer**: 300px wide (at most 90% of the window), white, 1px `--box-border` on the
  right and a soft shadow, from the bar to the bottom of the window, scrolling on its own; a
  "Problems" title in the Contents-title size and a Close link. Esc, a click outside or choosing a
  problem closes it.
- **Editor tabs**: Design and Testbench, then one read-only tab per used design (italic, weight
  400). Each tab has a 1px `--box-border` frame and sits on a 1px line of the same grey; the open
  tab takes `--box-code` and hides that line under it, the others are `--tab-idle`, and the one
  under the pointer `--side-hover`. Left and right arrows move between tabs. The row of tabs
  never wraps (9-07 uses 21 designs): it scrolls sideways, and the open tab is kept in sight. At
  its right sit A-, A+ and Full window (pressed: `--box-code`, labelled "Back to the page").
- **Line under the tabs**: on the left a short note in #555555 (the testbench contract while the
  Testbench tab is open, the name of the used design on its tab); on the right the links "Copy my
  testbench from..." (Testbench tab only) and "Reset to the starter code" (not on read-only tabs).
- **Editor**: CodeMirror 5 with the "neat" theme, one document per tab. 1px `--box-border`
  frame, #777777 while it has the focus; 4px of padding above and below the lines.
- **Dividers**: `--box-grey` with 1px #dddddd edges and a dotted grip in `--muted`; `--side-hover`
  under the pointer and while dragged, and a 2px `--bar-hover` outline when focused. Arrow keys
  move them.
- **Title**: `h1` with the design mark after it at the same size, 0.3em gap.
- **Previous/next strip** under the title: a left arrow, the previous problem's link, a grey
  "Previous"; at the right a grey "Next", the next problem's link and a right arrow. 2px
  `--rule-blue` under it, 16px gap below. At the end of the page the same rule sits above a centred
  line of neighbouring problems.
- **Boxes**: 1px `--box-border`, padding 8.45px 16px, margin 10px 0, background by kind (plain,
  hint, code, solution white). The box title is the 27px heading.
- **Action buttons**: `--go` with a 2px outset `--go-edge` border, white 16px text, padding
  8.45px 16px, an inset white line along the top. Disabled buttons at 60% opacity.
- **Small buttons** (Load, Search): `--bar-button`, white 12.8px text, padding 3.84px 9.6px.
- **Hint box**: a "Hint..." link-styled button (blue, underlined) opens the hint below it.
  One box per hint; each opens only after the one before it.
- **Solution box**: white box, title "Solution", a grey "Show solution" button floated right.
- **Contents box**: floated right on long pages, `--toc` background, 1px #999 border, padding
  19.2px, 12.8px text, numbered entries. It floats only where its column (the reading pane on a
  problem page) is at least 700px wide; narrower, it sits in the flow.
- **Result panel**: `--result-bg`, 1px #999 border, padding 16px, text in `--panel`. A 32px title
  ("Status: Success!", "Status: Incorrect", "Status: Compile Error"), an indented explanation,
  then messages in a `pre`, then "Timing diagram" with a short explanation and the diagram
  in a white box with the pass or fail border. Tool output is folded behind a plain link.
- **Submit's timing diagram** shows the inputs once, each output as Yours and as Ref, and a
  Mismatch row, each group with its rotated label; the Mismatch row is drawn in `--wave-bad`, 2px,
  with a light fill where it is high. It opens a quarter of the way before the first mismatch.
- **Lesson diagrams** are about 46px wide per cycle plus 130px for the names, never wider than
  their column. A bus value that does not fit its cell at 12px is drawn at 10px. A lesson diagram
  never draws a cell narrower than its label needs at 10px: in a column too narrow for that, the
  plot keeps the width its labels need and the diagram's box scrolls sideways (in the 38% reading
  pane at 1280 px, seven of the 52 diagrams of M4 do). The lesson view checks that no label is
  dropped and no box is wider than its column.
- **Timing diagram**: white, signal names right-aligned in `--wave-label`, traces 1px black with
  slanted edges, bus values in a hexagon with the value inside, a dotted grid line per clock
  period, time labels 11px `--muted` along the bottom. Groups (testbench, design) carry a rotated
  label with a brace, as the reference does for inputs, yours and ref.
- **Lesson callouts**: `--box-note` box, 0.9em text, an icon floated left, margin 1em.
- **Quiz**: a hint-style box with the question and an "Answer..." link-styled button.
- **Tables**: collapsed borders, a 1px black rule under the header row, cells padded 0.2em 0.6em.
- **Forms on the core pages** (latency lab, stack map): a row of labels, each with its control
  after the word (Scenario, Variant, Core, Run, Lay over, Delay, Frames in the lab), the controls
  in the browser's own style at the body size; the action under them as a green button with its
  busy line beside it. The two cores are named in words everywhere a learner sees them: "Stage 10
  core (store and forward)" and "Stage 11 core (cut-through)".
- **Lab tables**: right-aligned numbers in ns with the count of 8 ns clocks under each in a small
  grey line; a percentile with too few packets beyond it is an italic grey cell "needs N".
- **The lab's table of one packet** (Where the time goes): above it a form row "Compare with" and
  a select, "the same size sent alone" (the default wherever a stored Alone run of that size
  exists; otherwise that option is disabled and says so) or "the median packet of this run". The
  table has the columns Module, This packet (ns, with its clocks), Median of its size, Sent alone
  (the median packet of the Alone run; "none" where there is no such run) and Where it went, whose
  heading names the reference chosen. A row longer than the reference by more than half a
  nanosecond takes `--lab-slow-bg` and its words `--wait-logic`, a shorter one `--lab-less-bg` and
  `--lab-less`; its words start with the difference in bold ("6896.0 ns less"), then each part of
  it on a line of its own, a signed amount first, the parts adding up to the difference. The
  sentence above the table gives both comparisons; the journey's marks follow the select.
- **Lab plots** (canvas, the width of their box, 1px `#e4e4e4` border, white): the first run in
  `--lat-a` as bars or a line, a run laid over it in `--lat-b` as a line; axes and labels 11px
  `#555555`; the axis title under the plot names the delay shown. The histogram says its bin width
  in words beside it and never bins finer than the run's timestamps; the percentile curve has an
  axis of nines (50, 90, 99, 99.9, ...); delay against packet number draws, for each column of
  pixels, the least to the greatest delay of its packets; the size sweep draws its points and the
  fitted line, and states the slope in ns per byte under the plot.
- **The journey** (stack map and lab): an SVG in the boxes of the stack map (`--box-grey`,
  `--box-border`), the FPGA as a pale rounded frame with its top module's name, the PC, cable and
  PHY chip at the left; the frame is a row of small blocks in the packet walk's field colours
  (`--f-*`), each with a short label, moving with a 1.6 s ease (none when the reader prefers
  reduced motion); the place of the current step gets `--side-current` with a 2px `--bar` border;
  a box that holds a whole frame has a dashed `--mark-tried` border and the tag "holds a whole
  frame". Controls as the packet walk's (first, back, Play/Pause, on, speed); two caption lines
  under it. With a packet picked, each module carries its time under its box in 11px mono, and a
  module where the packet lost time a 2.5px `--wait-logic` border, its time in bold
  `--wait-logic` and its cause under it; T1 and T2 at the pins in bold `--bar`.
- **State diagrams** (under the stack map): states as rounded boxes top to bottom in 12px bold
  mono, the step to the next state straight down, every other arrow round the left side with its
  condition left of all of them at the height where it leaves, and a state that loops carries the
  loop on its right with "waits for the wire" in `--wait-wire` or "waits on our own logic" in
  `--wait-logic` and what it waits for under it in grey. During the packet walk the current state
  is filled `--side-current` with a 2.4px `--bar` border.
- **Wiring view**: each instance a box inside its parent's box (`--box-grey` and white by depth),
  its instance name bold and its module in grey mono after it; a box with parts has a small
  +/- toggle; logic written directly in a module is a dashed chip "logic: N cells"; a block that
  holds a whole frame has a 2px dashed `--mark-tried` border and the tag "holds a frame". A click
  opens the box's ports, file and problem in a panel at the right, as the stack map's.

## Rules for new pages

- Use the tokens above; add a token rather than a new literal colour.
- Headings use `--head` at weight 700; body text stays at weight 300.
- Anything that acts on code is a green action button in a box; navigation is a link.
- No pop-up dialogs. Ask inside the page, next to the control that asked.
- Every page has a hash address (`#/...`) so that back, forward and bookmarks work.
