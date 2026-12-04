"""Shared pieces of the MAC interop benches: our designs from the problem files, verilog-ethernet's
from ref/verilog-ethernet with their modules renamed (name_ref), and a runner on eb.sim.

Each bench prints one line per simulator and a summary line with frames sent and mismatches,
and accepts --bug to swap in one of our planted bugs, which must make it fail."""
import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from eb import config, problems, sim as simmod  # noqa: E402

REF = os.path.join(ROOT, "ref", "verilog-ethernet", "rtl")
_by_id = None


def problem(pid):
    global _by_id
    if _by_id is None:
        _, _by_id = problems.load_all()
    return _by_id[pid]


# where a bench finds planted bugs for each module: problems whose bugs are on the wire
BUGS_FROM = {"07-axis-gmii-tx": "08-tb-sv-queues"}


def ours(pid, bug=None, src=None):
    """The solution of a problem, or with bug=n the n-th planted bug (1 based) of that module,
    taken from problem `src` when given (its planted bugs must define the same module)."""
    if bug:
        src = problem(src or BUGS_FROM.get(pid, pid))
        print("planted bug %d: %s" % (bug, src.mutants[bug - 1][0]))
        return src.mutants[bug - 1][1]
    return problem(pid).part("solution design")


REF_AXIS = os.path.join(ROOT, "ref", "verilog-ethernet", "lib", "axis", "rtl")
# module names of ours that also exist in verilog-ethernet: a file of his must not mention any of
# them unrenamed, or it would bind to ours without a word (the ports match)
OUR_MODULES = ("lfsr", "axis_gmii_rx", "axis_gmii_tx", "eth_mac_1g", "eth_mac_1g_fifo", "axis_async_fifo",
               "rgmii_phy_if", "iddr", "oddr", "ssio_ddr_in", "eth_mac_1g_rgmii_fifo", "eth_mac_1g_rgmii",
               "eth_axis_rx", "eth_axis_tx", "eth_arb_mux", "arbiter", "priority_encoder",
               "arp", "arp_eth_rx", "arp_eth_tx", "arp_cache", "ip", "ip_eth_rx", "ip_eth_tx", "ip_complete",
               "ip_arb_mux", "udp", "udp_ip_rx", "udp_ip_tx", "udp_checksum_gen", "udp_complete", "axis_fifo")


def theirs(name, renames, folder=None):
    """A file from ref/verilog-ethernet/rtl (or `folder`) with every module in `renames` called
    name_ref."""
    path = os.path.join(folder or REF, name + ".v")
    if not os.path.exists(path):
        sys.exit("Not found: %s. Clone verilog-ethernet into ref/verilog-ethernet first." % path)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    for old in renames:
        text = re.sub(r"\b%s\b" % re.escape(old), old + "_ref", text)
    code = re.sub(r"//[^\n]*|/\*.*?\*/", " ", text, flags=re.S)
    left = [m for m in OUR_MODULES if re.search(r"\b%s\b(?!_ref)" % m, code)]
    if left:
        sys.exit("%s still names %s: add it to the renames" % (name, ", ".join(left)))
    return text


def args(description, frames=500, extra=()):
    ap = argparse.ArgumentParser(description=description)
    for flag, default, text in extra:
        ap.add_argument(flag, type=type(default), default=default, help=text)
    ap.add_argument("--sim", default="all", choices=["iverilog", "xsim", "all"])
    ap.add_argument("--frames", type=int, default=frames)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--bug", type=int, default=0, help="use our planted bug number N instead of the solution")
    return ap.parse_args()


def run(files, sim_choice, name, time_limit_ns=2_000_000_000):
    """Runs the bench (compiled as SystemVerilog, because verilog-ethernet's files use $error
    in branches that never run) on each simulator. Returns True when every run passed."""
    cfg = config.load()
    # long benches: more time on the clock on the wall than a learner's run gets
    cfg["sim_timeout_s"] = dict(cfg.get("sim_timeout_s", {}), iverilog=1800, xsim=1800)
    tools = simmod.find_tools()
    sims = simmod.available(tools) if sim_choice == "all" else [sim_choice]
    if not sims:
        print("No simulator found.")
        return False
    ok = True
    for s in sims:
        res = simmod.simulate(files, "tb", True, s, tools, cfg, wave=False, time_limit_ns=time_limit_ns)
        out = res.get("run_log") or res.get("log") or ""
        summary = [ln for ln in out.split("\n") if ln.startswith(("RESULT", "MISMATCH", "TEST"))]
        print("== %s %s: verdict %s (%.1f s)" % (name, s, res["verdict"], res["secs"]))
        for line in summary[:12]:
            print("   " + line)
        if res["verdict"] != "pass":
            ok = False
            if not summary:
                print((res.get("log") or "")[-3000:])
    print("INTEROP %s %s" % (name, "PASSED" if ok else "FAILED"))
    return ok
