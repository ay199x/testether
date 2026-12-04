#!/usr/bin/env python3
"""A workspace saved before problem numbers and the one Run button keeps every mark.

tests/fixtures/workspace_m6/ is a workspace that the site as it was before those changes wrote:
designs accepted, one design tried and not accepted, a testbench that caught every planted bug,
one that caught one of four, hints opened, a solution viewed, code saved. marks_before.json holds
the marks that site reported for it. This script loads a copy with the site as it is now and
compares, problem by problem; it also checks that the saved code and the accepted designs are
still found. No simulator is needed.

    python tests/check_workspace_m6.py
"""
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "workspace_m6")
TMP = tempfile.mkdtemp(prefix="eb_ws_m6_")
WORK = os.path.join(TMP, "workspace")
shutil.copytree(FIXTURE, WORK, ignore=shutil.ignore_patterns("marks_before.json"))
os.environ["ETHERBITS_WORKSPACE"] = WORK
sys.path.insert(0, ROOT)

from eb import grade, store, web  # noqa: E402


def main():
    with open(os.path.join(FIXTURE, "marks_before.json"), encoding="utf-8") as f:
        before = json.load(f)
    app = web.App()
    state = app.state()
    now = {}
    for stage in state["stages"]:
        for item in stage["problems"]:
            now[item["id"]] = {k: item[k] for k in ("design_solved", "tb_ok", "attempts", "tb_caught", "tb_total")}
    bad = [pid for pid in before if before[pid] != now.get(pid)]
    for pid in bad:
        print("changed: %s was %s, is %s" % (pid, before[pid], now.get(pid)))
    worked = sum(1 for m in before.values() if m["design_solved"] or m["attempts"] or m["tb_caught"])
    # the code and the accepted designs are where the site looks for them
    design, tb = store.load_code(app.by_id["12-arbiter-block"])
    used = grade.used_designs(app.by_id["12-arbiter-block"])
    problems = []
    if design != "// my own start\n" or "module tb" not in tb:
        problems.append("the saved code of 12-arbiter-block is not found")
    if not any(mine for _, _, mine in used):
        problems.append("12-arbiter-block does not use the accepted design of 11-arbiter")
    if store.entry(app.by_id["12-arbiter-block"])["hints"] != 2:
        problems.append("the hints opened on 12-arbiter-block are not kept")
    for p in problems:
        print(p)
    shutil.rmtree(TMP, ignore_errors=True)
    if bad or problems:
        print("FAILED: %d marks changed, %d other problems" % (len(bad), len(problems)))
        return 1
    print("all marks kept: %d problems compared, %d of them with work in them" % (len(before), worked))
    return 0


if __name__ == "__main__":
    sys.exit(main())
