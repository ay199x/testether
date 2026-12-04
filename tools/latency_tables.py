"""Writes the two tables that quote stored runs: the README's (from "The stored runs, first in to
first out at the pins" to the next heading) and the results in docs/LATENCY.md (the section "What
the stored runs show"), from latency/runs/ and the scenarios' own words ("why", written by
tools/scenario_texts.py). Every figure comes from a stored run named beside it.

    python tools/latency_tables.py            write both blocks from the stored runs
    python tools/latency_tables.py --check    write nothing; fail if either file differs from what the runs give
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from eb import lab, labview, scenario as S  # noqa: E402

CORE = {"baseline": "stage 10", "fast": "stage 11"}


def ns(v):
    return "%.1f" % (v / 1e6)


def stats(name, size=None):
    r = labview.load(name, "reference")
    vals = [lab.delay(p, "ff") for p in r["_packets"] if p["fo"] is not None and (size is None or p["bytes"] == size)]
    return r, lab.table(vals)


def readme_table():
    rows = ["The stored runs, first in to first out at the pins (Vivado xsim 2025.1.1, seed 1; the run's",
            "name in brackets, `latency/runs/<name>.json.gz`). They were made four at a time on a laptop with",
            "four cores, so the minutes each run records are those of a busy machine:", "",
            "| Core | Scenario | Datagrams | Least | p50 | p99 | Greatest |", "|---|---|---|---|---|---|---|"]
    for core in ("baseline", "fast"):
        for name, size, label in (("alone-64-%s", None, "Alone, 64 bytes"), ("alone-1518-%s", None, "Alone, 1518 bytes"),
                                  ("mixed-100-%s", 64, "Mixed sizes at 100 percent, its 64-byte frames"),
                                  ("mixed-100-%s", 1518, "Mixed sizes at 100 percent, its 1518-byte frames")):
            rn = name % core
            r, t = stats(rn, size)
            rows.append("| %s core | %s [`%s`] | %d | %s ns | %s ns | %s | %s ns |" % (
                CORE[core].capitalize(), label, rn, t["n"], ns(t["least"]), ns(t["p50"]),
                ns(t["p99"]) + " ns" if t.get("p99") is not None else "needs %d" % t["p99_needs"], ns(t["greatest"])))
    rows.append("")
    rows.append("`docs/LATENCY.md` gives every scenario and says why each result looks the way it does.")
    return "\n".join(rows)


def scenario_results():
    out = ["### What the stored runs show", ""]
    scns = S.load_all()
    for name, scn in scns.items():
        out.append("**%s.**" % scn.get("title", name))
        out.append("")
        out.append("| Run | Sent | Answered | Lost | Least | p50 | p99 | p99.9 | Greatest |")
        out.append("|---|---|---|---|---|---|---|---|---|")
        for v in (scn.get("variants") or [{"key": None}]):
            merged = S.variant(scn, v.get("key"))
            for core in ("baseline", "fast"):
                rn = lab.run_name(merged, core)
                try:
                    r, t = stats(rn)
                except KeyError:
                    out.append("| `%s` | not stored | | | | | | | |" % rn)
                    continue
                c = r["counts"]

                def cell(k):
                    return ns(t[k]) if t.get(k) is not None else "needs %d" % t[k + "_needs"]
                out.append("| `%s` | %d | %d | %d | %s | %s | %s | %s | %s |" % (
                    rn, c["sent"], c["answered"], c["lost"], ns(t["least"]), cell("p50"), cell("p99"), cell("p99.9"),
                    ns(t["greatest"])))
        out.append("")
        why = scn.get("why") or {}
        for core in ("baseline", "fast"):
            if why.get(core):
                out.append("*%s core.* %s" % (CORE[core].capitalize(), why[core]))
                out.append("")
        for key, text in why.items():
            if ":" in key:
                out.append("*%s, %s core.* %s" % (key.split(":")[0], CORE[key.split(":")[1]], text))
                out.append("")
    return "\n".join(out)


def splice(s, start, end, text):
    """s with the block that begins at `start` (included) and ends before `end` replaced by text;
    the blank lines at the block's end stay as they are."""
    i = s.index(start)
    j = s.index(end, i)
    old = s[i:j]
    tail = old[len(old.rstrip("\n")):]
    return s[:i] + text.rstrip("\n") + tail + s[j:]


def main():
    """Writes the two blocks again from the stored runs (README: from its first line to the next
    heading; LATENCY.md: the section "What the stored runs show"). --check writes
    nothing and fails when either file differs from what the runs give."""
    check = "--check" in sys.argv
    readme = os.path.join(ROOT, "README.md")
    latency = os.path.join(ROOT, "docs", "LATENCY.md")
    blocks = ((readme, "The stored runs, first in to first out at the pins", "\n## The name", readme_table()),
              (latency, "### What the stored runs show", "\n## Where the time goes", scenario_results()))
    bad = 0
    for path, start, end, text in blocks:
        with open(path, encoding="utf-8") as f:
            s = f.read()
        if "STORED_TABLE" in s or "SCENARIO_RESULTS" in s:
            new = s.replace("STORED_TABLE", text).replace("SCENARIO_RESULTS", text)
        else:
            new = splice(s, start, end, text)
        rel = os.path.relpath(path, ROOT)
        if new == s:
            print("ok    %s matches the stored runs" % rel)
            continue
        if check:
            bad += 1
            a, b = s.splitlines(), new.splitlines()
            diff = [(k + 1, x, y) for k, (x, y) in enumerate(zip(a, b)) if x != y]
            print("FAIL  %s differs from what the stored runs give (%d lines differ%s)"
                  % (rel, len(diff), ", first at line %d" % diff[0][0] if diff else ", length differs"))
            for k, x, y in diff[:3]:
                print("        line %d now:  %s\n        runs give: %s" % (k, x[:160], y[:160]))
            continue
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(new)
        print("wrote %s" % rel)
    if check:
        print("the tables and texts match the stored runs" if not bad else "%d file(s) out of date" % bad)
        sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
