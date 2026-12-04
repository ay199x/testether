# Build a Gigabit Ethernet core in Verilog

{name} is a set of small problems that end in a working Gigabit Ethernet core: a MAC, ARP, IPv4 and UDP, written in your own Verilog, tested by your own testbenches, and ready for a Kria KR260 board. Early problems teach the Verilog and testbench ideas the core needs; later ones build the core itself, one module at a time.

Each problem has a lesson, a task, a design to write and a testbench to write. Your design is checked by running it against the site's own testbench. Your testbench is checked by running it against a correct design and against designs with one bug planted in each.

## Getting started

Open [the problem sets](#/problems) and pick a stage, or begin at [the first problem](#/first). The stages build on each other, so it pays to take them in order. On each problem page you read the lesson, write a design and a testbench for it, and keep going until both of the problem's marks are green.

## What a problem page holds

The page is split in two. On the left is everything to read: the lesson, the task, the hints and the solution. On the right is one editor with two tabs, **Design** and **Testbench**, and a read-only tab for each earlier design the problem builds on. Under the editor are the three buttons, and under them the result of the last one: the status, the messages and a timing diagram. The divider between the halves can be dragged, and the **Problems** button in the bar opens the list of problems.

- **Submit design** runs the site's testbench on your design, and on the site's own design beside it, so that the timing diagram can show your outputs and the right ones together.
- **Synthesize** hands your design to Vivado and reports LUTs, flip-flops and the longest path between flip-flops at a 125 MHz clock.
- **Run my testbench** runs your testbench on your design and shows what it printed. Then, in the same go, it grades your testbench: it runs it on the site's correct design, which it must pass, and on several designs with one bug planted in each, which it must fail. Each check shows up as it finishes, and **Stop** ends whatever is still running.

In the list of problems each problem has two marks: the first turns green when your design is accepted, the second when your testbench catches every planted bug.

## Two rules for every testbench

1. Print `TEST PASSED` when every check passed and `TEST FAILED` when one did not, then call `$finish`. That printed line is how the site knows the result.
2. Start with `$dumpfile("dump.vcd");` and `$dumpvars(0, tb);` so that there is a timing diagram to show.

Every testbench starts empty, as `module tb;`, a comment and `endmodule`, and you write the rest: verification is half of this course. Each lesson's testing section gives the plan and shows every technique it needs, starting with the first lesson. When a problem extends the one before, **Copy my testbench from...** in the Testbench tab brings in your own testbench from that problem.

## Where your work is kept

Your code is saved as you type, in the `workspace` folder next to the program. Delete that folder to start again from nothing.
