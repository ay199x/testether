"""Loads problems from .ebp files.

A problem is one text file split into sections by lines that start with "@@":

    @@ meta               key: value lines
    @@ lesson             Markdown
    @@ task               Markdown
    @@ starter design     code the learner starts from
    @@ starter tb
    @@ solution design
    @@ solution tb        model testbench shown with the solution
    @@ solution notes     Markdown (optional)
    @@ ref tb             testbench used by Submit
    @@ mutant <text>      a design with one planted bug; <text> describes the bug
    @@ hint               Markdown, repeated once per hint
    @@ data <file name>   a text file put next to the sources of every run, not compiled
                          (frames for $readmemh, for example); the name is lower case,
                          ends in .hex, .mem or .txt

Meta keys: title, top, clock, lang (verilog or sv), sim (any or xsim), uvm, source,
design (given: a testbench-only problem, whose starter design is the solution),
uses (earlier problem ids whose designs are compiled next to this one), time_limit
(simulated time after which a run is stopped, default 1ms), wall_limit (seconds of real time a
run may take when that is more than config.json allows, such as 60s) and synth_params (parameters of the
top module set by Synthesize only, as name=value pairs: TARGET=XILINX). `clock:` names the clock port, or
several separated by spaces, each optionally with its own period: `s_clk m_clk=10`.

The starter testbench is the bare shell (SHELL_TB below) except in UVM problems.

Every problem has a number, 1 to N in the order of the course, worked out when the problems are
loaded (load_all); ids and file names never change. Lessons, tasks, hints and notes point at
another problem by its id in double brackets, [[07-crc32-byte]], and the site shows that as a link
reading "problem 37 (CRC-32, one byte at a time)" with the number and title of the day
(expand_refs), so that the text stays right when a problem is added.
"""
import json
import os
import re

from . import config, sim

SECTION = re.compile(r"^@@[ \t]+(.+?)[ \t]*$")
DATA_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]*\.(hex|mem|txt)$")
REQUIRED = ("lesson", "task", "starter design", "starter tb",
            "solution design", "solution tb", "ref tb")

# The starter testbench of every problem: the learner writes the whole testbench. Only a UVM
# problem (uvm: yes) gives more, a skeleton of classes to fill in.
SHELL_TB = "module tb;\n// Write your testbench here. The lesson's testing section has the plan.\nendmodule\n"


def is_shell(text):
    """True for the bare testbench: `module tb;`, one comment line, `endmodule`."""
    lines = [ln.strip() for ln in (text or "").replace("\r\n", "\n").split("\n") if ln.strip()]
    return (len(lines) == 3 and lines[0] == "module tb;" and lines[1].startswith("//")
            and lines[2] == "endmodule")


class Problem:
    def __init__(self, pid, stage_dir):
        self.id = pid
        self.stage_dir = stage_dir
        self.meta = {}
        self.parts = {}
        self.mutants = []   # list of (description, code)
        self.hints = []
        self.data = []      # list of (file name, text) from @@ data sections
        self.errors = []
        self.used = []      # Problem objects named in `uses:`, filled in by load_all
        self.number = 0     # 1 to N in the order of the course, filled in by load_all

    # ---- metadata -------------------------------------------------------
    @property
    def title(self):
        return self.meta.get("title", self.id)

    @property
    def top(self):
        return self.meta.get("top", "")

    @property
    def tb_top(self):
        return self.meta.get("tb_top", "tb")

    @property
    def sv(self):
        return self.meta.get("lang", "verilog").lower() in ("sv", "systemverilog")

    @property
    def ext(self):
        return ".sv" if self.sv else ".v"

    @property
    def needs(self):
        """'any' simulator, or 'xsim' when the testbench needs Vivado's simulator."""
        return self.meta.get("sim", "any").lower()

    @property
    def design_given(self):
        """A testbench-only problem: the starter design is the finished design."""
        return self.meta.get("design", "").lower() == "given"

    @property
    def uvm(self):
        return self.meta.get("uvm", "no").lower() in ("yes", "true", "1")

    @property
    def clock(self):
        return self.meta.get("clock", "clk")

    @property
    def clocks(self):
        """[(port, period in ns or None)] from `clock:`, which may list several ports, each
        written as name or name=period. None means the period in config.json."""
        out = []
        for item in re.split(r"[\s,]+", self.clock.strip()):
            if not item or item.lower() == "none":
                continue
            name, _, period = item.partition("=")
            try:
                value = float(period) if period else None
            except ValueError:
                value = -1.0
            out.append((name, value))
        return out

    @property
    def synth_params(self):
        """[(name, value)] from `synth_params:`, written as name=value pairs: parameters of the
        top module that Synthesize sets and simulation does not, such as TARGET=XILINX."""
        out = []
        for item in re.split(r"[\s,]+", self.meta.get("synth_params", "").strip()):
            name, _, value = item.partition("=")
            if name and value:
                out.append((name, value.strip('"')))
        return out

    def clocks_spec_errors(self):
        return ["clock: %s needs a period in ns after =, such as %s=8" % (name, name)
                for name, period in self.clocks if period is not None and period <= 0]

    @property
    def time_limit_ns(self):
        """Simulated time after which a run is stopped (meta key time_limit, default 1 ms)."""
        return sim.parse_time(self.meta.get("time_limit", "")) or sim.DEFAULT_TIME_LIMIT_NS

    @property
    def wall_limit_s(self):
        """Seconds of real time a run of this problem may take (meta key wall_limit, for a
        reference run that is slow for a good reason), or None for the limit in config.json.
        It only ever raises that limit."""
        ns = sim.parse_time(self.meta.get("wall_limit", ""))
        return ns / 1e9 if ns else None

    @property
    def uses(self):
        """Ids of earlier problems whose designs are compiled next to this one."""
        return [u for u in re.split(r"[\s,]+", self.meta.get("uses", "")) if u]

    def part(self, name):
        return self.parts.get(name, "")


def _clean(body, code):
    lines = body.split("\n")
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    text = "\n".join(lines)
    return text + "\n" if code and text else text


def parse(text, pid="", stage_dir=""):
    prob = Problem(pid, stage_dir)
    head, buf = None, []

    def flush():
        if head is None:
            return
        body = "\n".join(buf)
        if head == "meta":
            for line in body.split("\n"):
                line = line.strip()
                if not line or line.startswith("#") or ":" not in line:
                    continue
                key, value = line.split(":", 1)
                prob.meta[key.strip().lower()] = value.strip()
        elif head.startswith("mutant"):
            desc = head[len("mutant"):].strip().strip('"')
            prob.mutants.append((desc or "A planted bug", _clean(body, True)))
        elif head == "hint":
            prob.hints.append(_clean(body, False))
        elif head.startswith("data "):
            name = head[len("data "):].strip()
            if not DATA_NAME.match(name):
                prob.errors.append("@@ data needs a lower-case file name ending in .hex, .mem or .txt: " + name)
            else:
                prob.data.append((name, _clean(body, True)))
        else:
            code = head.endswith(" design") or head.endswith(" tb")
            prob.parts[head] = _clean(body, code)

    for line in text.replace("\r\n", "\n").split("\n"):
        m = SECTION.match(line)
        if m:
            flush()
            head, buf = " ".join(m.group(1).lower().split()) if not m.group(1).lower().startswith("mutant") \
                else "mutant " + m.group(1)[len("mutant"):].strip(), []
        else:
            buf.append(line)
    flush()

    for name in REQUIRED:
        if not prob.parts.get(name):
            prob.errors.append("missing section: @@ " + name)
    for key in ("title", "top"):
        if key not in prob.meta:
            prob.errors.append("missing meta key: " + key)
    if "time_limit" in prob.meta and sim.parse_time(prob.meta["time_limit"]) is None:
        prob.errors.append("time_limit is not a time such as 5ms: " + prob.meta["time_limit"])
    if "wall_limit" in prob.meta and sim.parse_time(prob.meta["wall_limit"]) is None:
        prob.errors.append("wall_limit is not a time such as 60s: " + prob.meta["wall_limit"])
    for spec in prob.clocks_spec_errors():
        prob.errors.append(spec)
    return prob


def resolve_uses(prob, by_id, order):
    """Turns the ids in `uses:` into problems. An id may leave off its number ('functions'
    for '05-functions'). Unknown ids, and problems that do not come earlier, are errors."""
    found = []
    at = order.index(prob.id) if prob.id in order else len(order)
    for name in prob.uses:
        match = by_id.get(name)
        if match is None:
            hits = [p for pid, p in by_id.items() if re.sub(r"^\d+-", "", pid) == name]
            match = hits[0] if len(hits) == 1 else None
        if match is None:
            prob.errors.append("uses: no problem called " + name)
        elif match.id not in order or order.index(match.id) >= at:
            prob.errors.append("uses: %s does not come before %s" % (match.id, prob.id))
        else:
            found.append(match)
    return found


def load_all(problems_dir=None):
    """Returns (stages, problems_by_id). A stage is a dict with a 'problems' list."""
    problems_dir = problems_dir or config.PROBLEMS_DIR
    stages_file = os.path.join(problems_dir, "stages.json")
    if os.path.exists(stages_file):
        with open(stages_file, encoding="utf-8") as f:
            stages = json.load(f)
    else:
        stages = [{"dir": d, "title": d} for d in sorted(os.listdir(problems_dir))
                  if os.path.isdir(os.path.join(problems_dir, d))]
    by_id = {}
    for stage in stages:
        stage["problems"] = []
        folder = os.path.join(problems_dir, stage.get("dir", ""))
        if not stage.get("dir") or not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".ebp"):
                continue
            pid = name[:-4]
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                prob = parse(f.read(), pid, stage["dir"])
            prob.stage_title = stage.get("title", stage["dir"])
            stage["problems"].append(prob)
            if pid in by_id:
                prob.errors.append("another stage already has a problem called " + pid)
            by_id[pid] = prob
    order = [p.id for stage in stages for p in stage["problems"]]
    for number, pid in enumerate(order, 1):
        by_id[pid].number = number
    for prob in by_id.values():
        prob.used = resolve_uses(prob, by_id, order)
    return stages, by_id


# ---- references from one problem's text to another ------------------------------------------
REF = re.compile(r"\[\[([a-z0-9][a-z0-9-]*)\]\]")
_SENTENCE_START = re.compile(r"(^|[.!?:]\s+|^\s*(?:[-*]|\d+\.)\s+|\n\s*\n\s*|^#+\s+|\n\s*(?:[-*]|\d+\.)\s+|\|\s*)$")


def ref_label(prob, capital=False):
    return "%sroblem %d (%s)" % ("P" if capital else "p", prob.number, prob.title)


def expand_refs(text, by_id, links=True):
    """[[id]] -> a link to that problem reading "problem 37 (its title)", "Problem" at the start
    of a sentence, and "problem 37, its title" inside parentheses of the text's own. An id that
    names no problem is left as [[id?]], which the lint reports."""
    def one(m):
        prob = by_id.get(m.group(1))
        if prob is None:
            return "[[%s?]]" % m.group(1)
        before = m.string[max(0, m.start() - 40):m.start()]
        capital = bool(_SENTENCE_START.search(before))
        if before.rstrip(" ").endswith("(") or _in_parentheses(m.string, m.start()):
            label = "%sroblem %d, %s" % ("P" if capital else "p", prob.number, prob.title)
        else:
            label = ref_label(prob, capital)
        label = label.replace("[", "(").replace("]", ")")
        return "[%s](#/p/%s)" % (label, prob.id) if links else label
    return REF.sub(one, text or "")


def _in_parentheses(text, at):
    """True when position `at` lies inside an open parenthesis of the same paragraph."""
    start = text.rfind("\n\n", 0, at)
    depth = 0
    for ch in text[start + 1 if start >= 0 else 0:at]:
        if ch == "(":
            depth += 1
        elif ch == ")" and depth:
            depth -= 1
    return depth > 0


def unknown_refs(text, by_id):
    return sorted({m.group(1) for m in REF.finditer(text or "") if m.group(1) not in by_id})


def welcome(problems_dir=None):
    path = os.path.join(problems_dir or config.PROBLEMS_DIR, "welcome.md")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return f.read()
    return ""
