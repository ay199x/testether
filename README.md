# EtherBits

![One datagram's journey through the course's stage 10 core, from the PC and back](docs/journey.svg)

A local website for learning to build a 1G Ethernet core in Verilog, one small problem at a time.
Each problem has a lesson, a task, hints and a solution. You write the design and its testbench
in the browser and run them on a simulator installed on your machine.

The course builds toward a UDP echo server (MAC, ARP, IPv4, UDP) for the AMD Kria KR260,
with every module written by you. It then takes the waits out of it one at a time, measures each
step in simulation, and ends on the board, with the latency measured at the FPGA's pins and from
cable to cable.

102 problems in 12 stages: a Verilog toolbox, AXI-Stream and FIFOs, frames and CRC-32, the MAC,
RGMII, the Ethernet layer, ARP, IPv4, UDP, the whole core, and the fast version.
`docs/CURRICULUM.md` lists them all.

## What you need

- Windows or Linux. The same folder runs on both.
- Python 3.8 or newer: python.org's, Anaconda's or Miniconda's. Nothing to `pip install`.
- Vivado, for its simulator (`xvlog`, `xelab` and `xsim`, part of every Vivado install).
  Everything you start on the site runs on it, and every result names it and its version.
  Vivado itself runs the Synthesize button and the board flow.
- Optional: **Icarus Verilog** (`iverilog` and `vvp`, version 12 or newer). The checks below run
  every problem on it too, as a second opinion. The site uses it only where Vivado is not found
  (each result then says so in its first line) or where `workspace/settings.json` names it.

| | Windows | Linux |
|---|---|---|
| Icarus Verilog (optional) | `winget install --id Icarus.Verilog -e`, or the installer at bleyer.org/icarus | `sudo apt install iverilog` (Ubuntu 24.04 and later ship version 12), or build it from source |

Vivado costs nothing for the default board in the free edition of every current release; see
"Vivado versions and licences" below for what each release asks for. Nothing needs to be on your
`PATH`: the first start finds the tools in their usual install places (see Start).

On Windows, keep this folder in a short path without spaces, for example `C:\work\etherbits`:
some of Vivado's tools handle spaces and very long paths badly. The launcher and the simulator
cope with a space.

## Start

| | Windows | Linux |
|---|---|---|
| Start the site | double-click `run.bat` | double-click the desktop entry (below), or `sh run.sh` in a terminal |
| The same, typed in a prompt | `run.bat`, or `python etherbits.py` | `sh run.sh`, or `python3 etherbits.py` |
| Where the tools are, and whether they work | `run.bat doctor` | `sh run.sh doctor` |
| Vivado in a place of its own | `run.bat setup --vivado D:\tools\Xilinx\2025.1.1\Vivado` | `sh run.sh setup --vivado /home/me/tools/Xilinx/2025.1/Vivado` |

The launcher finds a Python by itself, with nothing added to `PATH`: the one setup recorded, the
`py` launcher (Windows), a `python` or `python3` that really runs (not the stand-in of that name
that Windows keeps for the Store), or the usual Anaconda and Miniconda folders. On a
machine's first start it runs setup, which finds Vivado and Icarus (on `PATH` or in their usual
install places: `C:\Xilinx\<release>\Vivado` and `C:\iverilog` on Windows,
`/tools/Xilinx/<release>/Vivado` and `/usr` on Linux), tries Vivado's simulator, and writes what
it found into `workspace/settings.json`. Then the site opens in your browser at
http://127.0.0.1:8000, reachable from this machine only. The window says where the site is. To
stop it, close the window: that stops the site and every simulation it started. Starting it again
while it runs only opens the browser on it.

When something is missing, the window says what in one sentence and stays open until you press a
key: no Python, or one older than 3.8 (install a newer one); the port taken by another program
(`run.bat serve --port 8010`, or `sh run.sh serve --port 8010`); Vivado not found (run setup with
its folder, as in the table). The site's home page says it too.

**A shortcut on the Desktop.** Windows: right-click `run.bat`, Send to, Desktop (create shortcut).
Linux: a double-click on `run.sh` opens it in a text editor, so setup writes
`workspace/etherbits.desktop`, a desktop entry with this machine's paths. Copy it to the Desktop,
right-click it and choose Allow Launching; a double-click then opens a terminal that runs the
launcher.

**Moving to another machine.** Copy the whole folder, `workspace/` included (it holds your code
and your marks), and start it there. `workspace/settings.json` records the machine and system
that wrote it, so the other machine does not use it: its first start runs setup again, and every
setting of the machine starts from its default (one xsim run at a time, the xsim flow its smoke
test finds). Your code and marks stay as they were.

Your code and progress are kept under `workspace/`. The welcome page says how a problem works;
start with stage 0.

## Check the problems on your machine

    python etherbits.py selftest                    # xsim (Icarus where Vivado is missing)
    python etherbits.py selftest --sim all          # every simulator that was found
    python etherbits.py selftest --sim all --jobs 4 # four simulations side by side

For each problem this runs the reference design against the reference and model testbenches,
checks that both testbenches reject every planted bug, and checks the starter files: the
starter design compiles and fails the reference testbench, and the starter testbench is the bare
shell and compiles next to it. The result is printed and written to `selftest_report.txt`.
`--jobs` only changes the speed, not the result: a run that the wall-clock limit stops while
other jobs share the machine runs again on its own, under the same limit, once they are done,
and the report notes it. Keep `--jobs` at 1 on a Vivado licence that limits how many simulations
may run at once; the site itself starts at most `xsim_jobs` xsim runs at once (see Settings).

`python tests/test_server.py` checks the server itself without a simulator.
`python tests/check_watchdog.py` checks the time limit, and `python tests/check_compare.py` the
Yours and Ref diagram of Submit, on every simulator that was found. `python tests/lint_problems.py`
checks the measurable rules of the lessons, among them that every `wave` diagram can be drawn
and has at most 16 cycles.

The scripts under `tests/browser/` drive the pages in a headless Chrome: every page on both
simulators at two window widths, a pass with the keyboard alone, every lesson's timing
diagrams, and the pages of the whole core (stack map, packet walk, latency lab, export) on both
simulators. They need Google Chrome or Chromium (found on `PATH`, in the usual install folder, or
through the `CHROME` environment variable) and are optional: `python tests/browser/run_all.py`.
The page pass also measures the editor's room at 1280 x 800 and 1920 x 1080. Under a failed check
a pass prints the page's requests that failed or did not answer 200, and a pass refuses to start
while its Chrome debugging port already answers (another pass, or a Chrome left open).

`python tests/check_frames.py` compares `tools/frames.py` and `tools/pcap.py` with scapy, byte
for byte, and decodes a capture they wrote. It needs scapy, which is not in the standard
library: install it in a virtual environment (`python -m venv venv`, then `pip install scapy`
inside it) and run the script with that environment's Python.

The benches under `tests/interop/` run the course's solutions next to the real verilog-ethernet
modules in the same simulation (the CRC, both halves of the MAC, the MAC with its FIFOs, the
RGMII interface, and every module of the Ethernet, ARP, IPv4 and UDP layers) and need a clone of
that repository in `ref/verilog-ethernet`: `python tests/interop/run_all.py`. Two of them run
whole stacks: `tests/interop/stack/udp_stack.py` wires the course's UDP stack behind its MAC to
the real one behind its MAC over GMII and sends datagrams both ways, and
`tests/interop/stack/known_bad.py` feeds both the same broken frames and compares what each
drops or flags. `tests/interop/stack/core_echo.py` drives the course's `fpga_core` and the one of
the real KC705 RGMII example at their RGMII pins with the same frames and compares what comes out.

## The problem page

Every problem has one page, split in two. On the left, scrolling on its own, is everything to
read: the title (with a mark that turns green once your design is accepted), links to the
previous and next problems, the lesson, the task, the hints (opened one at a time) and the
solution. On the right is one editor with tabs:

- **Design** and **Testbench**: your two files. Each tab keeps its own text, cursor and undo
  history, and both are saved as you type.
- One read-only tab for each design from an earlier problem that this one builds on: your
  accepted design when there is one, otherwise the reference.

The editor takes most of the page: the reading side gets 38% of the width, and the code is 12px
(A- and A+ beside the tabs change it, and the page remembers). Under the editor is one row with
the three buttons. The result of the last one opens under them with the first result and takes no
room before that: a status line (Success, Incorrect, Compile Error, Simulation Error, ...), the
messages and a timing diagram. Run my testbench then grades the testbench in the same go and lists
every planted bug as caught or missed.
**Close the result** gives the editor its room back; **Show the result** brings it back.
**Full window** (or Ctrl+Shift+F) gives the editor the whole window and brings the page back.

The divider between the two halves, and the one between the editor and the result, can be
dragged, or moved with the arrow keys when they have the focus; a double click puts them back.
Below about 1000 pixels the two halves stack, reading first. The problem tree opens from the
**Problems** button in the bar. It and the problem sets page give each problem two marks: the
first for the design, the second for the testbench.

Every testbench starts empty: `module tb;`, a comment and `endmodule`. You write it from the
plan in the lesson's testing section; the task's list of planted bugs is its to-do list. **Copy my
testbench from...** in the Testbench tab copies one of your own testbenches from an earlier
problem, for problems that extend the last one. The line under the tabs repeats the contract:
module `tb`, dump `dump.vcd`, print `TEST PASSED` or `TEST FAILED` once, call `$finish`.

| Button | What it runs |
|---|---|
| Submit design | the reference testbench on your design. The timing diagram shows the inputs it drove, each output as yours and as the reference design's on the same testbench, and a Mismatch row; it opens at the first mismatch |
| Synthesize | Vivado in batch mode: LUTs, flip-flops, and the longest path between flip-flops on each clock against its period (8 ns, 125 MHz, unless the problem says otherwise); several clocks are taken as unrelated |
| Run my testbench | your testbench on your design, shown as soon as it is there; then, in the same go, your testbench on the reference design (it must pass) and on every design with a planted bug (each must fail), one row each as it finishes. Stop ends what is still running |

A testbench reports its result by printing `TEST PASSED` or `TEST FAILED` before `$finish`.
Waveforms come from `$dumpfile("dump.vcd")` and `$dumpvars(0, tb)`. A run that never calls
`$finish` is stopped after 1 ms of simulated time (a problem can set another limit), and you
keep everything it printed and its waveform. A run is also stopped after 20 seconds of real time
on Icarus and 240 on xsim (`sim_timeout_s` in `config.json`); a problem whose reference run is
slow for a good reason may allow more with `wall_limit`.

A testbench may also write frames to `out_frames.hex`, one byte per line as three hex digits,
with bit 8 set on the last byte of each frame (the format of `tools/frames.py`). Run my testbench
then offers **Download capture (.pcap)**: the same frames as a capture that Wireshark or
tcpdump opens. Some problems give the testbench input files of the same kind, such as
`in_frames.hex`, ready to read with `$readmemh`.

Keys: Ctrl+Enter runs your testbench from either tab, Ctrl+S saves both files (they are also
saved as you type), Ctrl+Shift+F gives the editor the whole window and back, Tab and Shift+Tab
indent and unindent, and Esc then Tab leaves the editor. There is no choice of simulator on the
page: everything runs on Vivado's xsim. The page works with no network connection: the fonts
and the editor are part of `static/`.

## The whole core: stack map, packet walk, latency lab, export

Three pages show the finished cores: `fpga_core` of stage 10 (store and forward) and
`fast_udp_echo` of stage 11 (cut-through). They are in the Problem Set menu and at the end of the
problem tree.

- **Stack map and packet walk** (`#/stack`). At the top, the journey of one datagram carrying
  "hello world": from the PC through the receive modules, each taking its part off, turned round
  by the echo, and down through the transmit modules, each putting its part on (play, pause, step,
  speed; a switch shows the stage 11 core). Below it, a drawing of the core (receive up the left,
  transmit down the right, ARP beside IPv4); click a module for what it does, its ports, the
  problems that build it and its file in verilog-ethernet, and, where it has one, its state
  diagram, with every state that waits marked as waiting for the wire or on the design's own logic
  (`tests/check_fsm.py` checks each diagram against the code). **Run the trace** simulates the
  whole core at its RGMII pins: the PC asks for the board's address (ARP), then sends a UDP
  datagram to port 1234, and the walk plays it back clock by clock, each arrow with the byte it
  carries, coloured by field, the strips below with each frame as it passes, and the state of the
  picked module lit. It runs your accepted designs where you have them and the reference for the
  rest. The links are listed in `static/data/stack.json`.
- **Wiring** (a second view of the stack map): every instance of the core, nested inside the
  module that instantiates it, as Vivado elaborates the code, with the logic written directly in
  each module and the blocks that hold a whole frame marked. One switch goes between our two cores
  and the example design of verilog-ethernet. The data in `static/data/wiring/` is made by
  `python etherbits.py wiring`, which also reads the sources a second, plain way and lists any
  difference; `tests/test_server.py` fails when `stack.json` names a module or a link the code
  does not have.
- **Latency lab** (`#/latency`). Stored runs of eight scenarios on both cores (Alone at seven
  frame sizes, Steady load, Random gaps, Mixed sizes, Bursts, Other traffic, Cold start, Clock
  offset), each with all four instants of every packet at the pins, so that the page can show
  first in to first out, last in to first out or last in to last out. The table gives sent,
  answered and lost, and the least, mean, standard deviation, p50 to p99.99, greatest and spread,
  each percentile only when at least ten packets lie beyond it. Plots: the histogram, the
  percentile curve, delay against packet number and, for Alone, delay against frame size with
  its slope. **Where the time goes** picks a packet (the median, p90 to p99.99, the slowest, or
  one by number) and draws it on the journey, every module with the time this packet spent in it
  beside the median packet's, and the cause of any wait in words; **Open in the packet walk**
  plays that packet again byte by byte from the last instant the core was empty, and checks that
  it takes the same time. A quick run of a scenario takes a few minutes from the page; runs of
  your own (`LAT` lines from your testbench or from the board) can be laid over a stored run.
  `docs/LATENCY.md` says what is measured, how, and how the instrument was checked.
- **Export my core** (button on the stack map page, or `python etherbits.py export <folder>`)
  writes `fpga_core` and every design it uses into `<folder>/rtl/`, your accepted designs and the
  reference where you have none, the model testbenches into `<folder>/tb/`, a README that says
  which file came from where, and `manifest.json`.

To see the same hierarchy in Vivado's own window (the site never opens a GUI itself): export the
core, start `vivado` (Windows: from the start menu or `vivado.bat`; Linux: `vivado` after its
`settings64.sh`), and in the Tcl console at the bottom type, with your folder's path in forward
slashes:

    read_verilog [glob C:/path/to/folder/rtl/*.v]
    synth_design -rtl -top fpga_core -part xck26-sfvc784-2LV-c
    start_gui

`synth_design -rtl` is the elaboration the Wiring view is made from (RTL analysis, no synthesis).
In the window, **Schematic** (in the Flow Navigator under RTL Analysis, or the `F4` key) draws the
design's instances; double-click one to open it, and the Netlist pane on the left lists the same
hierarchy as the Wiring view. On a machine with a project-based flow the same is **RTL Analysis,
Open Elaborated Design, Schematic** in the Flow Navigator.

The latency lab from a terminal:

    python etherbits.py latency --scenario alone --variant 64 --which both     # a quick run
    python etherbits.py latency --scenario all --which both --full --jobs 4    # every full run

A quick run keeps its result in `workspace/latency/runs/` for the page; `--core reference`
runs the reference designs instead of yours, `--seed` another seed, `--count` another length.
The stored runs of the course were made with `--full --core reference --reference-runs` on
Vivado xsim; `latency/scenarios/` describes the scenarios, and a new one needs no code.

The stored runs, first in to first out at the pins (Vivado xsim 2025.1.1, seed 1; the run's
name in brackets, `latency/runs/<name>.json.gz`). They were made four at a time on a laptop with
four cores, so the minutes each run records are those of a busy machine:

| Core | Scenario | Datagrams | Least | p50 | p99 | Greatest |
|---|---|---|---|---|---|---|
| Stage 10 core | Alone, 64 bytes [`alone-64-baseline`] | 100000 | 1850.0 ns | 1854.0 ns | 1857.9 ns | 1858.0 ns |
| Stage 10 core | Alone, 1518 bytes [`alone-1518-baseline`] | 10000 | 36746.1 ns | 36750.1 ns | 36754.0 ns | 36754.1 ns |
| Stage 10 core | Mixed sizes at 100 percent, its 64-byte frames [`mixed-100-baseline`] | 58510 | 1856.6 ns | 43143.8 ns | 46427.7 ns | 46443.2 ns |
| Stage 10 core | Mixed sizes at 100 percent, its 1518-byte frames [`mixed-100-baseline`] | 8420 | 36752.3 ns | 43141.1 ns | 46428.6 ns | 46443.3 ns |
| Stage 11 core | Alone, 64 bytes [`alone-64-fast`] | 100000 | 506.0 ns | 506.0 ns | 506.0 ns | 506.0 ns |
| Stage 11 core | Alone, 1518 bytes [`alone-1518-fast`] | 10000 | 506.0 ns | 506.0 ns | 506.0 ns | 506.0 ns |
| Stage 11 core | Mixed sizes at 100 percent, its 64-byte frames [`mixed-100-fast`] | 58510 | 506.0 ns | 506.0 ns | 506.0 ns | 506.0 ns |
| Stage 11 core | Mixed sizes at 100 percent, its 1518-byte frames [`mixed-100-fast`] | 8420 | 506.0 ns | 506.0 ns | 506.0 ns | 506.0 ns |

`docs/LATENCY.md` gives every scenario and says why each result looks the way it does.

## The name

The name the site shows comes from one setting, `"name"` in `config.json`: the page's title and
bar, the welcome text, the export's README and the heading of this file.
`python etherbits.py name "A new name"` changes the setting and the heading together; without a
name it prints the current one. The command, the folder and the file names stay as they are.

## On the board: the AMD Kria KR260

The last stage ends on real hardware. `board/kr260/` holds the top level, pins and constraints,
and two commands build and program it, the same on Windows and on Linux:

    python etherbits.py build                     # the baseline core of stage 10 on J10B
    python etherbits.py build --core fast         # the fast core of stage 11, with its latency meter
    python etherbits.py build --core fast --gen   # and J10A as traffic generator and stopwatch
    python etherbits.py program                   # the last bitstream built, over JTAG

A build takes your accepted designs where you have them and the reference designs elsewhere,
writes them with the board's files into `workspace/build/kr260-<core>/`, runs Vivado in batch mode
(synthesis, placement, routing, timing and utilization reports, bitstream) and prints the worst
slack, the use of the device and where `fpga.bit` is. It takes 5 to 20 minutes. `--reference`
builds from the reference designs only. `docs/BRINGUP.md` takes it from there, for Windows and
Linux side by side: what to connect, the PC's address, programming, a first echo with
`tools/udp_send.py`, Wireshark, and the latency on the board with `tools/board_latency.py`, whose
runs open in the Latency lab next to the simulation runs.

`python tests/board/check_board.py` and `python tests/board/check_gen.py` simulate the board's
logic at the RGMII pins against a model of the PHY (its management registers included), the
second with the generator on J10A cabled to the core on J10B.

## Targeting another device

The Synthesize button targets the Kria KR260 by default. To target another device, edit
`config.json` and restart:

    {
      "board": "Kria KR260",
      "part": "xck26-sfvc784-2LV-c",
      "clock_period_ns": 8.0
    }

`part` is the name Vivado uses for the device, for example `xc7a100tcsg324-1` for an Arty A7-100T.
The lessons and simulations do not depend on the board. Other settings in the same file: `port`,
`simulator` (`xsim`, the default, or `iverilog`) and `xsim_jobs`.

Settings for one machine only live in `workspace/settings.json`, which setup writes; that file is
not part of the repository, its keys win over `config.json`, and it records the machine that wrote
it (on another machine it is not used). It holds where Vivado and Icarus are (`vivado_dir`,
`iverilog_dir`), the Python the launcher starts the site with (`python`), how the site runs xsim
(`xsim_flow`: `standalone`, one process, the default; or `steps`, `xvlog`, `xelab` and `xsim` one
after the other, for a Vivado that refuses the first: setup chooses it when only that one passes
its smoke test), and `xsim_jobs`, how many xsim runs the site may have going at once (the grading
of a testbench runs its planted bugs side by side up to that number). The default is 1, because
the free tier of Vivado 2026 runs one simulation at a time; a machine with the Standard edition
may allow more:

    python etherbits.py setup --xsim-jobs 4

A bitstream for another board needs a folder of its own under `board/`, with the same files as
`board/kr260/` adapted to it (its `README.md` lists them: the pins, the clock generator for the
board's oscillator, the PHY's set-up if it is not a TI DP83867), and an entry for it in `BOARDS`
in `eb/board.py`. Then `python etherbits.py build --board <name>`.

## Vivado versions and licences

Checked against AMD's pages on 2026-11-18: "Vivado Licensing Options", "Buy Vivado Design
Suite", and the release notes (UG973) of 2025.2, 2026.1 and 2026.2.

| | Vivado 2025.2 and earlier | Vivado 2026.1 and later |
|---|---|---|
| Free edition | ML Standard edition, no licence file | BASIC tier: free, renewed once a year |
| The KR260's device (K26, `xck26`) | included ("Kria SOM: All") | included in BASIC ("Kria SOM: All") |
| Simulator (xsim) | full | BASIC: at most 50,000 design instances |
| UVM | yes | BASIC: AMD's buy page says "No UVM"; the release notes' tables do not say either way |
| Synthesis, implementation, bitstream, JTAG programming | yes | yes, in BASIC |

The tiers cover 2026.1 and later; 2025.2 and earlier keep their own terms. With BASIC the tools
send usage data to AMD, and that cannot be turned off.

What this means for EtherBits:

- Every problem, Synthesize and the KR260 bitstreams work in the free edition of both
  generations. Every simulation in the course stays far below 50,000 instances (no gate-level
  netlists, no vendor IP in simulation).
- The two UVM problems (the UVM testbenches of stages 4 and 10) are optional. If the simulator refuses UVM, the site
  says so in one sentence and `selftest` counts the problem as skipped, not failed.
- Icarus Verilog runs every problem except those two, on either system, and needs no licence.
- The site starts at most `xsim_jobs` xsim runs at once (default 1), in case a tier limits that
  (the pages read on that day do not say). `selftest --jobs` above 1 starts several; with BASIC,
  prefer `--jobs 1` for xsim.

A newer release may change these terms: AMD's licensing page is the reference.

## Layout

    run.bat, run.sh       the launchers: double-click (or run) to start the site
    etherbits.py          command line entry point
    eb/                   the server (Python standard library only)
    static/               the web page (fonts in static/fonts and the editor in static/vendor,
                          each with its licence)
    problems/             lessons and problems, one .ebp text file each
    docs/                 the full curriculum, the rules for writing lessons, the look of the
                          pages, and BRINGUP.md (the board, step by step)
    board/kr260/          the KR260's top level, pins, timing and clock-crossing constraints
    tools/synth.tcl       the script Vivado runs for Synthesize
    tools/build_board.tcl the script Vivado runs for a bitstream (non-project flow)
    tools/program_board.tcl  loads a bitstream over JTAG
    tools/frames.py       builds Ethernet, ARP, IPv4 and UDP frames as hex files for $readmemh
    tools/pcap.py         captures to hex files and back
    tools/udp_send.py     sends datagrams to the board and checks the echoes
    tools/board_latency.py  measures latency on the board and stores the runs for the Latency lab
    tools/scenario_texts.py, tools/latency_tables.py  write the latency lab's texts and tables
                          (each scenario's "why", this README's table of stored runs and the
                          results in docs/LATENCY.md) from latency/runs; --check compares
    static/data/stack.json  the modules and links of the stack map and the packet walk
    tests/                checks for the server (no simulator needed), the time limit and the
                          Submit diagram on real simulators, the lesson lint, interop benches
                          against verilog-ethernet, the board's logic at its pins (tests/board),
                          the browser passes (tests/browser, need Chrome) and fixture problems
                          in tests/fixtures/problems
    workspace/            your code, progress, latency runs and builds (created on first run)

## Adding or editing a problem

A problem is one `.ebp` file inside a stage folder under `problems/`. It is plain text split
into sections by lines that start with `@@`:

    @@ meta               title, top (design module), clock, lang, sim, uses, time_limit, wall_limit,
                          synth_params
    @@ lesson             Markdown
    @@ task               Markdown
    @@ starter design     code the learner starts from
    @@ starter tb         the bare shell: module tb; one comment line; endmodule
    @@ solution design
    @@ solution tb        model testbench shown with the solution
    @@ solution notes     Markdown, optional
    @@ ref tb             testbench used by Submit
    @@ mutant <text>      a design with one planted bug; <text> describes it
    @@ hint               Markdown; repeat the section for each hint
    @@ data <file name>   a text file put next to the sources of every run (frames for
                          $readmemh, for example); lower case, ending in .hex, .mem or .txt

Stages and their order are listed in `problems/stages.json`. Run `python etherbits.py selftest`
after any change. `docs/LESSON_STYLE.md` has the rules for lessons, including the `wave` blocks
that draw timing diagrams, and `docs/SITE_STYLE.md` the look of the pages.

## Credits

The module structure and names this course builds toward follow Alex Forencich's
[verilog-ethernet](https://github.com/alexforencich/verilog-ethernet) (MIT licence). Its RTL is
not part of this repository; the interop benches read it from a clone in `ref/verilog-ethernet`.

The KR260's pins come from AMD's board files for the KR260 carrier and the K26 SOM
(XilinxBoardStore), checked against AMD's KR260 platform constraints (kria-vitis-platforms) and
the KR260 example of the same author's [taxi](https://github.com/fpganinja/taxi) repository. The
PHYs' set-up follows TI's DP83867 data sheet.

The page layout is modelled on [HDLBits](https://hdlbits.01xz.net). EtherBits is not affiliated
with it, and none of its files are used.

The fonts are [Roboto](https://github.com/googlefonts/roboto-classic),
[Open Sans](https://github.com/googlefonts/opensans),
[Roboto Mono](https://github.com/googlefonts/RobotoMono) and
[Raleway](https://github.com/theleagueof/raleway), all under the SIL Open Font License 1.1,
taken from the [google/fonts](https://github.com/google/fonts) repository. The licence of each
is the `ofl.txt` in its folder under `static/fonts/`.

The code editor is [CodeMirror 5](https://codemirror.net/5/) (version 5.65.21, MIT licence,
from its npm package): the core, the Verilog mode, the "neat" theme and the bracket-matching
add-on, in `static/vendor/codemirror/` with `license.txt` beside them.

## Licence

MIT. See `LICENSE`.
