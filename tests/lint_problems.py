#!/usr/bin/env python3
"""Checks the measurable rules of docs/LESSON_STYLE.md on every problem, and prints the numbers
the milestone reports ask for. No simulator needed.

    python tests/lint_problems.py            every problem
    python tests/lint_problems.py crc        problems whose id contains "crc"
"""
import difflib
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from eb import problems as probmod  # noqa: E402

LABELS = ("Rule", "Warning", "Key insight", "For advanced readers", "In the real code")
CODE_PARTS = ("starter design", "starter tb", "solution design", "solution tb", "ref tb")
TESTBENCHES = ("solution tb", "ref tb")

# Rules a problem may break, each with its reason. Keep this list short.
WAIVERS = {
    "01-first-testbench": {
        "snippets": "the first lesson builds a whole testbench from nothing, one small step per "
                    "snippet, so it keeps eleven",
    },
}

# ---- taught before used ------------------------------------------------------------------
# What the learner knows before the course starts (docs/CURRICULUM.md): assign, always, if, and
# a simple state machine. Everything else a model testbench uses must appear first in a lesson
# snippet of the same problem or of an earlier one.
BASELINE = set("""module endmodule input output inout wire reg assign always if else begin end
posedge negedge case endcase default""".split())
KEYWORDS = set("""initial task endtask function endfunction repeat forever while for fork join
join_any join_none wait disable event real realtime time integer automatic logic bit int byte
shortint longint string class endclass typedef enum struct foreach return break continue
generate endgenerate genvar localparam parameter casez casex signed unsigned always_ff
always_comb new extends virtual package endpackage import interface endinterface modport
program endprogram assert property sequence covergroup rand randc constraint""".split())


# keywords of SystemVerilog that are free names in Verilog-2005: a testbench that uses one as a
# name stops compiling when it is copied into a SystemVerilog problem
SV_ONLY = set("""alias always_comb always_ff always_latch assert assume before bind bins binsof bit break
byte chandle class clocking const constraint context continue cover covergroup coverpoint cross dist
do endclass endclocking endgroup endinterface endpackage endprogram endproperty endsequence enum
expect export extends extern final first_match foreach forkjoin iff ignore_bins illegal_bins import
inside int interface intersect join_any join_none local logic longint matches modport new null
package packed priority program property protected pure rand randc randcase randsequence ref
return sequence shortint shortreal solve static string struct super tagged this throughout
timeprecision timeunit type typedef union unique var virtual void wait_order wildcard with
within""".split())
TYPES = ("logic", "bit", "byte", "int", "shortint", "longint", "string", "real", "realtime",
         "time", "integer", "event")


def declared_names(text):
    """Names a piece of Verilog declares: variables, ports, tasks, functions, instances."""
    names = set(re.findall(r"\b(?:reg|wire|integer|real|realtime|time|genvar|parameter|localparam|task|"
                           r"function|input|output|inout)\b(?:\s+(?:signed|unsigned|automatic|static|logic|bit|byte|int|integer|void|reg))*\s*(?:\[[^\]]*\]\s*)*"
                           r"([A-Za-z_]\w*)", text))
    # an instance: module name, instance name, "(" (a keyword such as end before a foreach on the
    # next line is not a module name)
    names |= set(re.findall(r"^\s*(?!(?:end|begin|else|join|fork|endcase|endtask|endfunction)\b)[A-Za-z_]\w*"
                            r"\s*(?:#\s*\(.*?\))?\s+([A-Za-z_]\w*)\s*\(", text, re.M))
    return names


def strip_code(text):
    """Code with comments and string literals blanked out."""
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"//[^\n]*", " ", text)
    return re.sub(r'"(?:\\.|[^"\\\n])*"', '""', text)


def constructs(code):
    """The testbench constructs a piece of Verilog uses, as a set of names."""
    text = strip_code(code)
    found = set()
    for m in re.finditer(r"\$[A-Za-z_]\w*", text):
        found.add(m.group(0))
    words = re.findall(r"(?<![\w$`.'])[A-Za-z_]\w*", text)
    for w in words:
        if w in KEYWORDS and w not in TYPES:
            found.add(w)
    # a type counts only where it declares something, not where it is used as a name
    for w in TYPES:
        if re.search(r"(?<![\w$`.'])%s\b\s*(?:\[[^\]]*\]\s*)*(?:signed\s+|unsigned\s+)?[A-Za-z_]\w*\s*[;,=\[)]" % w, text):
            found.add(w)
    for op in ("!==", "===", "->"):
        if op in text:
            found.add(op)
    if re.search(r"\[\s*\$\s*\]", text):
        found.add("queue [$]")
    if "'{" in text:
        found.add("'{...} assignment pattern")
    if re.search(r"\+:|-:", text):
        found.add("indexed part-select +: -:")
    if re.search(r"\$random\s*\(", text):
        found.add("$random(seed)")
    # an array: a declared name followed by its own range, such as reg [7:0] mem [0:15];
    if re.search(r"\b(reg|integer|logic|wire)\b(\s*\[[^\]]*\])?\s*[A-Za-z_]\w*\s*\[[^\]]*\]\s*[;,=]", text):
        found.add("array")
    for meth in re.findall(r"\.(push_back|push_front|pop_front|pop_back|size|delete)\s*\(", text):
        found.add("." + meth + "()")
    if re.search(r"@\s*\*|@\s*\(\s*\*\s*\)", text):
        found.add("@*")
    if re.search(r"@\s*\((?!\s*\*)", text) or re.search(r"@\s*[A-Za-z_]", text):
        found.add("@(event)")
    # '#' is a delay unless it follows a module name, where it overrides parameters
    for m in re.finditer(r"#", text):
        before = re.search(r"([A-Za-z_]\w*)\s*$", text[:m.start()])
        after = text[m.end():].lstrip()
        if before and before.group(1) not in KEYWORDS | BASELINE and after.startswith("("):
            found.add("#(parameter override)")
        elif re.match(r"[\d(A-Za-z_]", after):
            found.add("#delay")
    return found


def lesson_snippets(md):
    """The code of every fenced Verilog block in a lesson (wave blocks are not code)."""
    return [m.group(2) for m in re.finditer(r"^```(\w*)\n(.*?)^```", md, re.S | re.M)
            if m.group(1).lower() in ("", "verilog", "v", "sv", "systemverilog")]


def taught_sets(stages):
    """{problem id: constructs shown in lesson snippets up to and including that problem}."""
    taught, out = set(), {}
    for stage in stages:
        for prob in stage["problems"]:
            for snip in lesson_snippets(prob.part("lesson")):
                taught |= constructs(snip)
            out[prob.id] = set(taught)
    return out


def snippets(md):
    """Fenced blocks as (language, line count)."""
    out = []
    for m in re.finditer(r"^```(\w*)\n(.*?)^```", md, re.S | re.M):
        out.append((m.group(1), len(m.group(2).rstrip("\n").split("\n"))))
    return out


WAVE_CYCLES_MAX = 16      # docs/LESSON_STYLE.md: "more than about 16 cycles or 6 signals"


def wave_blocks(md):
    """The text of every ```wave block, found the way static/js/md.js finds it."""
    out, lines, i = [], md.replace("\r\n", "\n").split("\n"), 0
    while i < len(lines):
        m = re.match(r"^```\s*(\w*)\s*$", lines[i])
        if not m:
            i += 1
            continue
        i += 1
        buf = []
        while i < len(lines) and not re.match(r"^```\s*$", lines[i]):
            buf.append(lines[i])
            i += 1
        i += 1
        if m.group(1) == "wave":
            out.append("\n".join(buf))
    return out


def parse_wave(src):
    """The rules of parseWaveText in static/js/wave.js, in Python. Returns (signals, columns,
    errors); signals are (name, wave) pairs. tests/browser/lesson_view.py checks that both
    parsers agree on every block."""
    signals, columns, errors = [], 0, []
    for n, line in enumerate(src.replace("\r\n", "\n").split("\n")):
        t = re.sub(r"\s+#.*$", "", line).strip()
        if not t or t.startswith("#"):
            continue
        parts = t.split()
        if len(parts) < 2:
            errors.append("line %d: a name and a wave are needed" % (n + 1))
            continue
        name, wave = parts[0], parts[1]
        bad = [c for c in wave if c not in "01xz.=pn"]
        if bad:
            errors.append("line %d: '%s' is not a wave character" % (n + 1, bad[0]))
            continue
        columns = max(columns, len(wave))
        signals.append((name, wave))
    return signals, columns, errors


def wave_cycles(signals, columns):
    """Clock cycles a diagram shows. A column is one cycle, except where the clock is drawn as
    levels (stage 5: a column is half or a quarter of a cycle); there the cycles are the clock's
    periods."""
    for name, wave in signals:
        if "p" in wave or "n" in wave or "clk" not in name.lower():
            continue
        levels, last = [], None
        for c in wave:
            last = last if c == "." else c
            levels.append(last)
        rises = [i for i in range(1, len(levels)) if levels[i - 1] == "0" and levels[i] == "1"]
        if levels and levels[0] == "1":
            rises.insert(0, 0)
        if len(rises) >= 2 and set(levels) <= {"0", "1"}:
            period = rises[1] - rises[0]
            return -(-columns // period)
    return columns


def words(md):
    text = re.sub(r"^```.*?^```", " ", md, flags=re.S | re.M)
    # a reference to another problem counts as the two words it replaced ("problem 37")
    text = probmod.REF.sub(" problem N ", text)
    text = re.sub(r":::(quiz|answer)?", " ", text)
    return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'_-]*", text))


def learner_lines(starter, solution):
    """Lines in the solution that are not in the starter, ignoring blank and comment-only lines."""
    def body(text):
        return [ln.strip() for ln in text.split("\n") if ln.strip() and not ln.strip().startswith("//")]
    added = 0
    for op, a0, a1, b0, b1 in difflib.SequenceMatcher(None, body(starter), body(solution)).get_opcodes():
        if op in ("insert", "replace"):
            added += b1 - b0
    return added


# ---- references to other problems ------------------------------------------------------------
OLD_REF = re.compile(r"(?<![\w.\-\[])(\d{1,2})-(\d{2})(?![\w\-\]])")
OLD_ID = re.compile(r"(?<![\w\-\[])(\d{2}-[a-z][a-z0-9-]+)(?![\w\-\]])")
NUMBERED = re.compile(r"\b[Pp]roblems? (\d{1,3})\b(?![-.]\d)")


def prose_parts(prob):
    """(name, text) of everything a learner reads as prose: lesson, task, hints, notes, source."""
    parts = [("lesson", prob.part("lesson")), ("task", prob.part("task")),
             ("solution notes", prob.part("solution notes")), ("source", prob.meta.get("source", ""))]
    parts += [("hint %d" % (i + 1), h) for i, h in enumerate(prob.hints)]
    return parts


def without_code(md):
    """Prose with fenced blocks and inline code taken out."""
    text = re.sub(r"^```.*?^```", " ", md or "", flags=re.S | re.M)
    return re.sub(r"`[^`\n]*`", " ", text)


def reference_issues(prob, by_id, stage_ids):
    """Old ways of naming another problem: a hard-coded number, the stage-number form (4-07) of
    a real problem, or a bare id outside [[...]]; references to ids that do not exist; and the
    button that M7 took away. stage_ids maps (stage, number in stage) to ids."""
    issues = []
    for name, text in prose_parts(prob):
        if re.search(r"grade my testbench", text or "", re.I):
            issues.append("the %s names the old button Grade my testbench" % name)
        bad = probmod.unknown_refs(text, by_id)
        if bad:
            issues.append("the %s refers to no problem: %s" % (name, ", ".join(bad)))
        plain = probmod.REF.sub(" ", without_code(text))
        for m in OLD_REF.finditer(plain):
            if (int(m.group(1)), int(m.group(2))) in stage_ids:
                issues.append("the %s names a problem the old way (%s): write [[%s]]" % (
                    name, m.group(0), stage_ids[(int(m.group(1)), int(m.group(2)))]))
        for m in OLD_ID.finditer(plain):
            if m.group(1) in by_id:
                issues.append("the %s names a problem by its bare id (%s): write [[%s]]" % (name, m.group(1), m.group(1)))
        for m in NUMBERED.finditer(plain):
            issues.append("the %s has a hard-coded problem number (%s): write [[id]]" % (name, m.group(0)))
        # a snippet's comments cannot hold a reference either
        for block in re.findall(r"^```[^\n]*\n(.*?)^```", text or "", re.S | re.M):
            for m in re.finditer(r"[Pp]roblems? (\d{1,2}-\d{2}|\d{1,3})\b", block):
                issues.append("a snippet in the %s names a problem (%s): name the module instead" % (name, m.group(0)))
    # comments in the code a learner sees: no reference can be drawn there, so name modules instead
    for name in CODE_PARTS:
        for m in re.finditer(r"[Pp]roblems? (\d{1,2}-\d{2}|\d{1,3})\b", prob.part(name)):
            issues.append("the %s names a problem in a comment (%s): name the module instead" % (name, m.group(0)))
    for desc, code in prob.mutants:
        if re.search(r"[Pp]roblems? (\d{1,2}-\d{2}|\d{1,3})\b", code):
            issues.append("planted bug '%s' names a problem in a comment" % desc[:40])
            break
    return issues


def lint(prob, taught=None, by_id=None, stage_ids=None):
    issues = []
    if by_id is not None:
        issues += reference_issues(prob, by_id, stage_ids or {})
    waived = []
    waiver = WAIVERS.get(prob.id, {})
    lesson = prob.part("lesson")
    n_words = words(lesson)
    snips = snippets(lesson)
    code_snips = [s for s in snips if s[0] != "wave"]
    callouts = re.findall(r"^> \*\*([^*:]+):?\*\*", lesson, re.M)
    if not 700 <= n_words <= 1100:
        issues.append("lesson has %d words (700 to 1100)" % n_words)
    # a number or a text that a build script was meant to fill in, left as its @NAME@
    for part in ("lesson", "task", "solution notes"):
        left = re.findall(r"@[A-Z][A-Z0-9_]+@", prob.part(part) or "")
        if left:
            issues.append("the %s still holds %s" % (part, ", ".join(sorted(set(left)))))
    # a closing fence with text after it on the same line: the text is lost from the page
    if re.search(r"^```[ \t]+\S", lesson, re.M):
        issues.append("the lesson has text on the line of a closing ```")
    if not 5 <= len(code_snips) <= 9:
        if "snippets" in waiver:
            waived.append("%d code snippets: %s" % (len(code_snips), waiver["snippets"]))
        else:
            issues.append("lesson has %d code snippets (5 to 9)" % len(code_snips))
    for lang, n in code_snips:
        # the model lesson itself shows a one-line failing loop, so only long snippets are flagged
        if n > 15:
            issues.append("a %s snippet has %d lines (at most 15)" % (lang or "plain", n))
    if len(callouts) > 4:
        issues.append("%d callouts (at most 4)" % len(callouts))
    for label in callouts:
        if label.strip() not in LABELS:
            issues.append("callout label not allowed: " + label)
    for i, block in enumerate(wave_blocks(lesson)):
        sigs, columns, errs = parse_wave(block)
        for err in errs:
            issues.append("wave block %d cannot be drawn: %s" % (i + 1, err))
        if not sigs and not errs:
            issues.append("wave block %d has no signal" % (i + 1))
        cycles = wave_cycles(sigs, columns)
        if cycles > WAVE_CYCLES_MAX:
            issues.append("wave block %d has %d cycles (at most %d)" % (i + 1, cycles, WAVE_CYCLES_MAX))
    if "## Summary" not in lesson:
        issues.append("no ## Summary")
    quizzes = lesson.count(":::quiz")
    if not 1 <= quizzes <= 2:
        issues.append("%d quizzes (1 or 2)" % quizzes)
    if len(prob.hints) != 3:
        issues.append("%d hints (3)" % len(prob.hints))
    elif "testbench" not in prob.hints[1].lower():
        issues.append("hint 2 has no testbench hint")
    if not 3 <= len(prob.mutants) <= 4:
        issues.append("%d planted bugs (3 or 4)" % len(prob.mutants))
    for name in CODE_PARTS:
        text = prob.part(name)
        try:
            text.encode("ascii")
        except UnicodeEncodeError:
            issues.append(name + " is not plain ASCII")
    for desc, code in prob.mutants:
        try:
            code.encode("ascii")
        except UnicodeEncodeError:
            issues.append("planted bug '%s' is not plain ASCII" % desc)
    for name in TESTBENCHES:
        text = prob.part(name)
        for need, what in (('$dumpfile("dump.vcd")', "dump.vcd"), ("TEST PASSED", "TEST PASSED"),
                           ("TEST FAILED", "TEST FAILED"), ("$finish", "$finish"),
                           ("module %s" % prob.tb_top, "module " + prob.tb_top)):
            if need not in text:
                issues.append("%s lacks %s" % (name, what))
        if "!==" not in text and "===" not in text:
            issues.append(name + " never compares with !==")
    if not prob.uvm and not probmod.is_shell(prob.part("starter tb")):
        issues.append("starter tb is not the bare shell (module tb;, one comment line, endmodule)")
    for name in ("solution tb",) + (("ref tb",) if prob.sv else ()):
        # a class constructor must be called new: that is the one keyword a name may be
        bad = sorted(declared_names(re.sub(r"\bfunction\s+new\b", " ", strip_code(prob.part(name)))) & SV_ONLY)
        if bad:
            issues.append("%s uses SystemVerilog keywords as names: %s" % (name, ", ".join(bad)))
    if taught is not None:
        missing = sorted(constructs(prob.part("solution tb")) - taught - BASELINE)
        if missing:
            issues.append("model tb uses what no lesson snippet has shown yet: " + ", ".join(missing))
    for key in ("title", "top", "source"):
        if not prob.meta.get(key):
            issues.append("meta has no " + key)
    added = learner_lines(prob.part("starter design"), prob.part("solution design"))
    if added > 45:
        issues.append("the learner adds %d lines (about 40 at most)" % added)
    tb_lines = len([ln for ln in prob.part("solution tb").split("\n")
                    if ln.strip() and not ln.strip().startswith("//")])
    numbers = {"words": n_words, "snippets": len(code_snips), "waves": len(snips) - len(code_snips),
               "callouts": len(callouts), "bugs": len(prob.mutants), "learner lines": added,
               "tb lines": tb_lines, "waived": waived}
    return issues, numbers


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None
    stages, by_id = probmod.load_all()
    taught = taught_sets(stages)
    stage_ids = {(si, int(p.id[:2])): p.id for si, st in enumerate(stages) for p in st["problems"]}
    bad = 0
    for stage in stages:
        for prob in stage["problems"]:
            if only and only not in prob.id:
                continue
            issues, n = lint(prob, taught[prob.id], by_id, stage_ids)
            print("%-6s %3d %-28s words %4d  snippets %d  waves %d  callouts %d  bugs %d  learner lines %d"
                  "  model tb lines %d" % (
                      "ok" if not issues else "CHECK", prob.number, prob.id, n["words"], n["snippets"], n["waves"],
                      n["callouts"], n["bugs"], n["learner lines"], n["tb lines"]))
            for issue in issues + prob.errors:
                print("         - " + issue)
            for note in n["waived"]:
                print("         waiver: " + note)
            bad += 1 if issues or prob.errors else 0
    print("\n%d problem(s) to check" % bad if bad else "\nall problems follow the measurable rules")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
