#!/usr/bin/env python3
"""EtherBits: a local site for learning to build a 1G Ethernet core in Verilog.

    python etherbits.py             start the site at http://127.0.0.1:8000 (run.bat or run.sh do this
                                    by double-click)
    python etherbits.py setup       find Vivado and Icarus on this machine, try them and write the
                                    machine's settings (--vivado DIR, --iverilog DIR, --xsim-jobs N)
    python etherbits.py doctor      say where each tool was found, and try the simulators
    python etherbits.py selftest    run every problem's answers through the simulator
                                    (--sim all, --only <text>, --jobs <n>)
    python etherbits.py export DIR  write your core (fpga_core and all it uses) into DIR
    python etherbits.py latency     run a scenario of the latency lab on a core and keep the run
                                    (--scenario, --variant, --which baseline|fast|both, --full, --jobs)
    python etherbits.py wiring      the hierarchy of the cores from Vivado's elaboration, for the
                                    Wiring view (--design baseline|fast|reference)
    python etherbits.py name NAME   the name the site shows (config.json, the README heading)
    python etherbits.py build       build a bitstream for the board (--core baseline|fast, --gen)
    python etherbits.py program     load a bitstream into the board over JTAG
"""
import argparse
import os
import sys
import threading
import time
import webbrowser

if sys.version_info < (3, 8):
    sys.exit("EtherBits needs Python 3.8 or newer, and this is Python %d.%d. Install a newer Python "
             "(python.org or Anaconda), then start it again." % sys.version_info[:2])

from eb import check, config, machine, sim, web


def site_answer(port, timeout=3.0):
    """What answers at 127.0.0.1:port: ("ours", folder) for an EtherBits site, ("other", None) for
    another program, (None, None) when nothing listens there."""
    import json
    import socket
    import urllib.request
    s = socket.socket()
    s.settimeout(timeout)
    try:
        if s.connect_ex(("127.0.0.1", port)) != 0:
            return None, None
    except OSError:
        return None, None
    finally:
        s.close()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open("http://127.0.0.1:%d/api/ping" % port, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
        if isinstance(data, dict) and data.get("site") == "etherbits":
            return "ours", data.get("folder")
    except Exception:
        pass
    return "other", None


def port_taken(port):
    run = "run.bat" if os.name == "nt" else "sh run.sh"
    return ("Port %d is taken by another program, so %s cannot start there. Close that program, or start on "
            "another port: %s serve --port %d" % (port, config.load_name(), run, port + 10))


def open_page(url):
    if os.environ.get("ETHERBITS_NO_BROWSER"):
        # tests/check_launcher.py: say when the browser would open, without opening one
        print("ETHERBITS_NO_BROWSER is set: the browser would open %s now." % url, flush=True)
        return
    try:
        webbrowser.open(url)
    except Exception as exc:          # no browser to open: the address is in the window
        print("Could not open a browser (%s): open %s yourself." % (exc, url))


def linger(launcher):
    """Keeps the last line of a double-clicked window in sight for a moment before it closes."""
    if launcher and sys.stdin is not None and sys.stdin.isatty():
        time.sleep(4)


def already_running(port, folder, open_browser, launcher):
    url = "http://127.0.0.1:%d" % port
    elsewhere = folder and os.path.normcase(os.path.abspath(folder)) != os.path.normcase(config.ROOT)
    print("%s is already running at %s%s%s." % (
        config.load_name(), url, " (from %s)" % folder if elsewhere else "",
        "; opened it in the browser" if open_browser else ""))
    if open_browser:
        open_page(url)
    linger(launcher)
    return 0


def stop_on_close():
    """Stops every simulator the site started, and removes its run folders, when the site's window
    is closed or its terminal goes away: on Windows the console's close event, elsewhere SIGHUP and
    SIGTERM. Ctrl+C ends serve_forever, which does the same."""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            handler_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)

            def on_event(event):
                if event in (1, 2, 5, 6):       # Ctrl+Break, the window closed, log off, shut down
                    sim.shutdown()
                    return event != 1
                return False                    # Ctrl+C: Python's own KeyboardInterrupt
            stop_on_close.handler = handler_type(on_event)      # kept alive with the function
            ctypes.windll.kernel32.SetConsoleCtrlHandler(stop_on_close.handler, True)
        except (AttributeError, OSError, ImportError):
            pass
    else:
        import signal

        def on_signal(signum, frame):
            raise KeyboardInterrupt()
        for name in ("SIGHUP", "SIGTERM"):
            if hasattr(signal, name):
                signal.signal(getattr(signal, name), on_signal)


def serve(port, open_browser, launcher=False):
    port = int(config.load().get("port", 8000)) if port is None else port
    seen, folder = site_answer(port)
    if seen == "ours":
        return already_running(port, folder, open_browser, launcher)
    if seen == "other":
        print(port_taken(port))
        return 2
    server = None
    for attempt in range(9):
        try:
            server, app, port = web.make_server(port)
            break
        except OSError:
            # another start may have taken the port a moment ago (if that is this site, use it), or a
            # server that has just stopped may not have let it go yet: try again for a few seconds
            time.sleep(0.75)
            seen, folder = site_answer(port)
            if seen == "ours":
                return already_running(port, folder, open_browser, launcher)
            if seen == "other":
                break
    if server is None:
        print(port_taken(port))
        return 2
    url = "http://127.0.0.1:%d" % port
    name = app.cfg.get("name") or config.DEFAULTS["name"]
    sims = sim.available(app.tools)
    labels = [sim.label(s, app.tools) + (" (the %s flow)" % sim.xsim_flow(app.cfg) if s == "xsim" else "") for s in sims]
    stop_on_close()
    if launcher and os.name == "nt":
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleTitleW("%s at %s - close this window to stop it" % (name, url))
        except (AttributeError, OSError, ImportError):
            pass
    print("%s is running at %s%s" % (name, url, " (it opens in your browser)." if open_browser else "."))
    print("To stop it, close this window." if launcher else "To stop it, press Ctrl+C.")
    print("  simulators : %s" % (", ".join(labels) if labels else "none found"))
    print("  vivado     : %s" % ("found, Synthesize targets %s" % app.cfg["part"]
                                 if app.tools.get("vivado") else "not found, Synthesize is off"))
    print("  problems   : %d" % len(app.order))
    missing = app.missing()
    if missing:
        print(missing)
    sys.stdout.flush()

    def open_when_ready():
        for _ in range(120):
            if site_answer(port, timeout=2.0)[0] == "ours":
                open_page(url)
                return
            time.sleep(0.25)
    if open_browser:
        threading.Thread(target=open_when_ready, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
        sim.shutdown()
    return 0


FIRST_START = {
    "missing": "First start on this machine: looking for the tools (this happens once).",
    "foreign": "Looking for the tools of this machine.",
    "unrecorded": "Looking for the tools of this machine.",
    "stale": "Looking for the tools again.",
}


def launcher_prepare(cmd):
    """run.bat and run.sh start every command through here: on a machine's first start, or with
    settings from another machine or naming a folder that is not here, setup runs first."""
    if cmd == "setup":
        return 0
    need, state, why = machine.first_start_needed()
    if not need:
        return 0
    print(FIRST_START.get(state, "Looking for the tools of this machine."))
    rc = machine.setup()
    print("")
    sim._found = None          # look again, with the settings just written
    return 2 if rc == 2 else 0


def latency_cmd(args):
    """Runs scenarios of the latency lab and keeps each run as it ends."""
    import os
    from eb import config, grade, lab, labview, scenario
    ctx = grade.Context(config.load(), sim.find_tools())
    names = None if args.scenario == "all" else [args.scenario]
    if names and names[0] not in scenario.load_all():
        print("No scenario called %s. Scenarios: %s" % (names[0], ", ".join(scenario.load_all())))
        return 1
    cores = ("baseline", "fast") if args.which == "both" else (args.which,)
    refs_only = args.core == "reference"
    out_dir = lab.RUNS_REPO if args.reference_runs else labview.MINE_DIR
    if args.reference_runs and not refs_only:
        print("--reference-runs keeps the course's own runs: add --core reference.")
        return 1
    todo = [(n, v, c) for n, v, c in lab.planned_runs(names, cores) if args.variant is None or v == args.variant]
    if not todo:
        print("Nothing to run: no such variant.")
        return 1
    # the longest first, so that a batch run several at a time ends sooner
    todo.sort(key=lambda t: -lab.run_cost(t[0], t[1], t[2], args.count or (
        lab.full_count(t[0], t[1], t[2]) if args.full else None)))
    import concurrent.futures
    import threading
    lock = threading.Lock()
    failed = []

    def one(item):
        name, variant, core = item
        merged = scenario.variant(scenario.load_all()[name], variant)
        suffix = "" if args.full else "-quick"
        path = os.path.join(out_dir, lab.run_name(merged, core) + suffix + ".json.gz")
        if os.path.isfile(path) and not args.force:
            with lock:
                print("kept already: %s (--force makes it again)" % path)
            return
        count = args.count or (lab.full_count(name, variant, core) if args.full else None)
        run, msg = lab.run_scenario(ctx, name, variant, core, count=count, full=args.full, seed=args.seed,
                                    sim_req=args.sim, refs_only=refs_only)
        with lock:
            print(msg, flush=True)
            if run is None:
                failed.append(msg)
                return
            run["name"] = run["name"] + suffix
            lab.save_run(path, run)
            pk = lab.unpack(run)
            t = lab.table([lab.delay(p, "ff") for p in pk if p["fo"] is not None])
            if t.get("n"):
                print("  first in to first out, ns: least %.1f, p50 %.1f, p99 %s, greatest %.1f; kept as %s" % (
                    t["least"] / 1e6, t["p50"] / 1e6, "%.1f" % (t["p99"] / 1e6) if t.get("p99") else
                    "(needs %d)" % t["p99_needs"], t["greatest"] / 1e6, path), flush=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        list(pool.map(one, todo))
    return 1 if failed else 0


def main():
    # simulator output can hold characters a Windows console cannot show; never stop on them
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(prog="etherbits", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    # run.bat and run.sh pass --launcher: setup runs first on a machine's first start
    parser.add_argument("--launcher", action="store_true", help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="cmd")
    p_serve = sub.add_parser("serve", help="start the site (default)")
    p_serve.add_argument("--port", type=int, default=None)
    p_serve.add_argument("--no-browser", action="store_true")
    p_setup = sub.add_parser("setup", help="find the tools of this machine and write its settings")
    p_setup.add_argument("--vivado", default=None, metavar="DIR", help="Vivado's folder, where it is not found by itself")
    p_setup.add_argument("--iverilog", default=None, metavar="DIR", help="Icarus Verilog's folder, where it is not found by itself")
    p_setup.add_argument("--xsim-jobs", type=int, default=None, metavar="N",
                         help="xsim runs the site may have at once on this machine (default 1; more only where the "
                              "Vivado licence allows it)")
    sub.add_parser("doctor", help="say where the tools are and try them")
    p_test = sub.add_parser("selftest", help="check every problem against its own answers")
    p_test.add_argument("--sim", default="auto", choices=["auto", "iverilog", "xsim", "all"])
    p_test.add_argument("--only", default=None, help="only problems whose id contains this text")
    p_test.add_argument("--report", default=None, help="where to write the report (default selftest_report.txt)")
    p_test.add_argument("--jobs", type=int, default=1,
                        help="simulations run side by side (default 1). More than one is for a "
                             "machine whose Vivado licence has no limit on simultaneous runs")
    p_exp = sub.add_parser("export", help="write your core into a folder of its own")
    p_exp.add_argument("folder")
    p_exp.add_argument("--reference", action="store_true", help="the reference designs only")
    p_lat = sub.add_parser("latency", help="run a scenario of the latency lab and keep the run")
    p_lat.add_argument("--scenario", default="alone", help="a scenario of latency/scenarios (default alone), or all")
    p_lat.add_argument("--variant", default=None, help="one variant of it (default: every variant)")
    p_lat.add_argument("--which", default="baseline", choices=["baseline", "fast", "both"],
                       help="the stage 10 core (default), the stage 11 core, or both")
    p_lat.add_argument("--full", action="store_true", help="the full length, as the stored runs (default: the quick one)")
    p_lat.add_argument("--count", type=int, default=None, help="datagrams, instead of the scenario's own count")
    p_lat.add_argument("--seed", type=int, default=None, help="the seed of the traffic (default: the scenario's)")
    p_lat.add_argument("--sim", default=None, choices=["iverilog", "xsim"])
    p_lat.add_argument("--core", default="mine", choices=["mine", "reference"],
                       help="your accepted designs where there are any (default), or the reference")
    p_lat.add_argument("--jobs", type=int, default=1, help="runs side by side (only where the licence allows)")
    p_lat.add_argument("--reference-runs", action="store_true",
                       help="write into latency/runs, the course's stored runs (with --core reference)")
    p_lat.add_argument("--force", action="store_true", help="make again a run that is already stored")
    p_wir = sub.add_parser("wiring", help="the cores' hierarchy from Vivado, for the Wiring view")
    p_wir.add_argument("--design", default="all", choices=["all", "baseline", "fast", "reference"])
    p_name = sub.add_parser("name", help="the name the site shows")
    p_name.add_argument("name", nargs="?", default=None)
    p_build = sub.add_parser("build", help="build a bitstream for the board (Vivado, batch mode)")
    p_build.add_argument("--board", default="kr260")
    p_build.add_argument("--core", default="baseline", choices=["baseline", "fast"],
                         help="the core on J10B: stage 10's fpga_core (default) or stage 11's fast echo")
    p_build.add_argument("--gen", action="store_true", help="J10A as traffic generator and stopwatch")
    p_build.add_argument("--rx-code", type=int, default=11, choices=range(16), metavar="0..15",
                         help="the PHY's receive clock delay, (code + 1) x 0.25 ns (default 11: 3 ns)")
    p_build.add_argument("--phy-reset", action="store_true", help="pulse the PHYs' reset pins first")
    p_build.add_argument("--reference", action="store_true", help="the reference designs only")
    p_prog = sub.add_parser("program", help="load a bitstream into the board over JTAG")
    p_prog.add_argument("bitstream", nargs="?", default=None, help="default: the last one built")
    p_prog.add_argument("--board", default="kr260")
    args = parser.parse_args()

    if args.launcher:
        rc = launcher_prepare(args.cmd)
        if rc:
            sys.exit(rc)
    if args.cmd == "setup":
        sys.exit(machine.setup(args.vivado, args.iverilog, args.xsim_jobs))
    if args.cmd == "build":
        from eb import board
        print("Building for %s: core %s%s. This takes 10 to 20 minutes." % (
            args.board, args.core, ", J10A as generator" if args.gen else ""))
        try:
            st, err = board.build(args.board, args.core, args.gen, args.rx_code, args.phy_reset, args.reference)
        except KeyError as exc:
            sys.exit(str(exc).strip("'\""))
        if st is None:
            sys.exit(err)
        mine = sum(1 for m in st["manifest"] if m["from"] == "learner")
        print("Designs: %d yours, %d reference, %d of the board's own." % (
            mine, sum(1 for m in st["manifest"] if m["from"] == "reference"),
            sum(1 for m in st["manifest"] if m["from"] == "board")))
        for name, slack in sorted(st["clocks"].items()):
            print("  clock %-24s worst setup slack %7.3f ns" % (name, slack))
        if st.get("wns") is not None:
            print("Worst setup slack %.3f ns, worst hold slack %.3f ns; %s." % (
                st["wns"], st["whs"], "timing met" if st["met"] else "TIMING NOT MET"))
        for note in st["notes"]:
            print("  " + note)
        for key, value in st["util"].items():
            print("  %s: %s" % (key, value))
        print("Reports in %s (%d s)." % (st["folder"], st["secs"]))
        if err:
            sys.exit(err)
        print("Bitstream: %s" % st["bitstream"])
        sys.exit(0 if st["met"] else 1)
    if args.cmd == "program":
        from eb import board
        bit = args.bitstream or board.latest_bit(args.board)
        if not bit:
            sys.exit("No bitstream built yet. Run `python etherbits.py build` first.")
        ok, msg = board.program(bit, args.board)
        print(msg)
        sys.exit(0 if ok else 1)

    if args.cmd == "export":
        from eb import export
        manifest, where = export.export(args.folder, refs_only=args.reference)
        mine = sum(1 for m in manifest if m["from"] == "learner")
        print("Wrote %d designs to %s (%d yours, %d reference), with their testbenches and a README."
              % (len(manifest), where, mine, len(manifest) - mine))
        sys.exit(0)
    if args.cmd == "latency":
        sys.exit(latency_cmd(args))
    if args.cmd == "wiring":
        from eb import wiring
        sys.exit(wiring.main(args.design))
    if args.cmd == "name":
        from eb import naming
        sys.exit(naming.main(args.name))
    if args.cmd == "doctor":
        sys.exit(check.doctor())
    if args.cmd == "selftest":
        sys.exit(check.selftest(args.sim, args.only, args.jobs, args.report))
    sys.exit(serve(getattr(args, "port", None), not getattr(args, "no_browser", False), launcher=args.launcher))


if __name__ == "__main__":
    main()
