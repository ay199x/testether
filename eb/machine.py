"""The settings of one machine, in workspace/settings.json: where Vivado and Icarus Verilog are, the
Python the launcher starts the site with, how many xsim runs the site may have at once (xsim_jobs)
and how it runs xsim (xsim_flow). `python etherbits.py setup` writes them; run.bat and run.sh run
setup on a machine's first start.

The folder may be copied to another machine, workspace/ and all, since workspace/ also holds the
learner's code and marks. So the settings carry a record of the machine and system that wrote
them, and settings written on another machine, or with no record, are never used: every setting
of the machine is then at its default until setup has run here.

A tool is looked for in three ways, in this order: in the folder the settings name, on PATH, and in
the usual install places. Every process the site starts gets the environment its tool needs (the
tool's folders first on PATH, XILINX_VIVADO), for that process only.
"""
import datetime
import json
import os
import platform
import re
import shutil
import sys

from . import config

VIVADO_TOOLS = ("xvlog", "xelab", "xsim", "vivado")
ICARUS_TOOLS = ("iverilog", "vvp")
FLOWS = ("standalone", "steps")
# what setup writes; the other settings of the machine (xsim_jobs, a "simulator" of its own) it
# leaves as they are, unless they came from another machine
OWNED = ("machine", "vivado_dir", "iverilog_dir", "python", "xsim_flow")
HOW = {"settings": "in the folder workspace/settings.json names", "PATH": "on PATH",
       "usual": "in the usual install places", "command line": "in the folder given to setup"}
DESKTOP_FILE = "etherbits.desktop"


# ---- the record of the machine -----------------------------------------------------------------
def identity():
    """This machine as the settings record it: its network name and its system."""
    return {"name": platform.node() or "unknown", "system": platform.system() or "unknown"}


def read():
    """The settings file as it is (a dict), or None when there is none. A file that cannot be read
    counts as written by no machine."""
    try:
        with open(config.MACHINE_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def status(data):
    """(state, words) of the settings: "ok", "missing", "unrecorded" (no record of the machine
    that wrote them), "foreign" (another machine or system wrote them) or "stale" (they name a
    folder or a Python that is not here)."""
    if data is None:
        return "missing", "there are no settings of this machine yet"
    rec = data.get("machine")
    if not isinstance(rec, dict):
        return "unrecorded", "the settings in workspace/settings.json do not say which machine wrote them"
    me = identity()
    if rec.get("name") != me["name"] or rec.get("system") != me["system"]:
        return "foreign", "the settings in workspace/settings.json were written on another machine (%s, %s)" % (
            rec.get("name", "?"), rec.get("system", "?"))
    for key in ("vivado_dir", "iverilog_dir", "python"):
        path = data.get(key)
        if path and not os.path.exists(path):
            return "stale", "the settings in workspace/settings.json name %s, which is not on this machine" % path
    return "ok", ""


def for_config():
    """The settings config.load() may use: this machine's, never another machine's."""
    data = read()
    if not data:
        return {}
    state, _ = status(data)
    if state in ("foreign", "unrecorded"):
        return {}
    return {k: v for k, v in data.items() if k != "machine"}


def stamp(data, by="setup"):
    """The settings with the record of this machine: what setup writes, and what a test writes
    when it wants its settings used."""
    out = dict(data)
    out["machine"] = dict(identity(), written=datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), by=by)
    return out


def write(data):
    os.makedirs(os.path.dirname(config.MACHINE_FILE), exist_ok=True)
    tmp = config.MACHINE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(data, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, config.MACHINE_FILE)


LAUNCHER_PYTHON = "launcher-python.txt"


def write_launcher_python(path):
    """The Python of the settings again, alone on one line in workspace/launcher-python.txt: run.bat
    cannot read JSON. The launcher uses it only where that file exists on the machine it runs on."""
    # no line end after it: run.bat reads the file with set /p, which reads past a bare LF
    with open(os.path.join(config.WORK_DIR, LAUNCHER_PYTHON), "w", encoding="utf-8", newline="\n") as f:
        f.write(path)


# ---- finding the tools -------------------------------------------------------------------------
def exe(folder, name):
    """The path of the program `name` in `folder`, or None. On Windows Vivado's tools are batch
    files; its bin folder also holds shell scripts with the bare names, which Windows cannot run."""
    if not folder:
        return None
    if os.name == "nt":
        for ext in (".exe", ".bat", ".cmd"):
            path = os.path.join(folder, name + ext)
            if os.path.isfile(path):
                return path
        return None
    path = os.path.join(folder, name)
    return path if os.path.isfile(path) and os.access(path, os.X_OK) else None


def which(name):
    """shutil.which, preferring real Windows programs over files without an extension."""
    if os.name == "nt":
        for ext in (".exe", ".bat", ".cmd"):
            path = shutil.which(name + ext)
            if path:
                return path
    return shutil.which(name)


def vivado_root(path):
    """The Vivado folder (the one whose bin holds xelab) for a folder a user may name: that folder,
    its bin folder, or the release folder above it (Xilinx/2025.1.1, which holds Vivado)."""
    if not path:
        return None
    path = os.path.abspath(os.path.expanduser(path))
    for cand in (path, os.path.dirname(path), os.path.join(path, "Vivado")):
        if exe(os.path.join(cand, "bin"), "xelab"):
            return cand
    return None


def iverilog_root(path):
    """The Icarus folder (the one whose bin holds iverilog) for a folder a user may name: that
    folder or its bin folder."""
    if not path:
        return None
    path = os.path.abspath(os.path.expanduser(path))
    for cand in (path, os.path.dirname(path)):
        if exe(os.path.join(cand, "bin"), "iverilog"):
            return cand
    return None


def _version_key(text):
    return tuple(int(x) for x in re.findall(r"\d+", text)) or (0,)


def _roots():
    """The folders the usual install places are looked for under. ETHERBITS_INSTALL_ROOTS (folders
    separated as on PATH) replaces them: the launcher's check uses it to stand in for a machine
    without Vivado."""
    given = os.environ.get("ETHERBITS_INSTALL_ROOTS")
    if given is not None:
        return [r for r in given.split(os.pathsep) if r]
    roots = []
    if os.name == "nt":
        for var in ("SystemDrive",):
            drive = os.environ.get(var)
            if drive:
                roots.append(drive + os.sep)
        drive = os.path.splitdrive(config.ROOT)[0]
        if drive:
            roots.append(drive + os.sep)
        for var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            if os.environ.get(var):
                roots.append(os.environ[var])
    else:
        roots += [os.sep + "tools", os.sep + "opt", os.path.expanduser("~"), os.path.join(os.path.expanduser("~"), "tools")]
    out = []
    for r in roots:
        if r not in out:
            out.append(r)
    return out


def _listdir(path):
    try:
        return os.listdir(path)
    except OSError:
        return []


def usual_vivado():
    """The newest Vivado in the usual install places: <root>/Xilinx/<release>/Vivado (2025 on),
    <root>/Xilinx/Vivado/<release> (before), and the same under AMD and AMDDesignTools."""
    found = set()
    release = re.compile(r"^\d{4}\.\d")
    for root in _roots():
        for vendor in ("Xilinx", "AMD", "AMDDesignTools"):
            base = os.path.join(root, vendor)
            cands = [(name, os.path.join(base, name, "Vivado")) for name in _listdir(base) if release.match(name)]
            cands += [(name, os.path.join(base, "Vivado", name)) for name in _listdir(os.path.join(base, "Vivado"))
                      if release.match(name)]
            for name, cand in cands:
                if exe(os.path.join(cand, "bin"), "xelab"):
                    found.add((_version_key(name), cand))
    return sorted(found)[-1][1] if found else None


def usual_iverilog():
    """Icarus in the usual install places: <root>/iverilog (the Windows installer's default),
    <root>/Icarus Verilog, and on Linux /usr and /usr/local."""
    cands = []
    for root in _roots():
        cands += [os.path.join(root, "iverilog"), os.path.join(root, "Icarus Verilog")]
    if os.name != "nt" and os.environ.get("ETHERBITS_INSTALL_ROOTS") is None:
        cands += [os.sep + "usr", os.path.join(os.sep + "usr", "local")]
    for cand in cands:
        if exe(os.path.join(cand, "bin"), "iverilog"):
            return cand
    return None


def _own_folders():
    """The tool folders of the folder's own workspace/settings.json, when it is this machine's: a
    check that runs in a throwaway workspace (ETHERBITS_WORKSPACE) still finds what setup found."""
    own = os.path.join(config.ROOT, "workspace", "settings.json")
    if os.path.normcase(os.path.abspath(own)) == os.path.normcase(os.path.abspath(config.MACHINE_FILE)):
        return {}
    try:
        with open(own, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or status(data)[0] != "ok":
        return {}
    return {k: data[k] for k in ("vivado_dir", "iverilog_dir") if data.get(k)}


def locate(settings=None):
    """Where each family of tools is: {"vivado": {...}, "iverilog": {...}}, each with "dir" (the
    folder whose bin holds the tools, or None), "how" ("settings", "PATH", "usual" or None) and
    "tools" ({name: path}). `settings`: the settings to look in (default: this machine's, and for a
    workspace without any, those of the folder's own workspace)."""
    if settings is None:
        settings = for_config()
        if not settings.get("vivado_dir") and not settings.get("iverilog_dir"):
            settings = dict(_own_folders(), **settings)
    out = {}
    for fam, names, root_of, usual in (("vivado", VIVADO_TOOLS, vivado_root, usual_vivado),
                                       ("iverilog", ICARUS_TOOLS, iverilog_root, usual_iverilog)):
        folder, how = root_of(settings.get(fam + "_dir")), "settings"
        if not folder:
            on_path = which(names[1] if fam == "vivado" else names[0])
            folder, how = (root_of(os.path.dirname(on_path)), "PATH") if on_path else (None, None)
            if on_path and not folder:
                # on PATH but not in a folder laid out as an install: use what PATH gives
                out[fam] = {"dir": None, "how": "PATH", "tools": {n: which(n) for n in names}}
                continue
        if not folder:
            folder, how = usual(), "usual"
        if not folder:
            out[fam] = {"dir": None, "how": None, "tools": {n: None for n in names}}
            continue
        out[fam] = {"dir": folder, "how": how, "tools": {n: exe(os.path.join(folder, "bin"), n) for n in names}}
    return out


def tool_paths(found):
    return dict(found["iverilog"]["tools"], **found["vivado"]["tools"])


def process_env(found, base=None):
    """The environment for a process the site starts: its own, with the tools' folders first on PATH
    and XILINX_VIVADO set, so that a tool finds its own parts however the site was started."""
    env = dict(os.environ if base is None else base)
    first = []
    viv = found["vivado"]["dir"]
    if viv:
        first.append(os.path.join(viv, "bin"))
        if os.name == "nt":
            first.append(os.path.join(viv, "lib", "win64.o"))
        env["XILINX_VIVADO"] = viv
    elif found["vivado"]["tools"].get("xelab"):
        guess = os.path.dirname(os.path.dirname(found["vivado"]["tools"]["xelab"]))
        env.setdefault("XILINX_VIVADO", guess)
    if found["iverilog"]["dir"]:
        first.append(os.path.join(found["iverilog"]["dir"], "bin"))
    if first:
        key = next((k for k in env if k.upper() == "PATH"), "PATH")
        old = [p for p in env.get(key, "").split(os.pathsep) if p]
        env[key] = os.pathsep.join(first + [p for p in old if p not in first])
    return env


# ---- setup -------------------------------------------------------------------------------------
def _say(text):
    print(text, flush=True)


def _smoke(found, flow, cfg):
    """doctor's smoke test of xsim with one flow, with the tools `found`: (ok, result)."""
    from . import check, sim
    tools = tool_paths(found)
    if not sim.available(tools) or "xsim" not in sim.available(tools):
        return False, None
    env = process_env(found)
    res = sim.simulate([("design.v", check.SMOKE_DUT), ("tb.v", check.SMOKE_TB)], "tb", False, "xsim",
                       tools, dict(cfg, xsim_flow=flow), env=env)
    return bool(res["verdict"] == "pass" and res["wave"] and res["wave"]["signals"]), res


def _smoke_iverilog(found, cfg):
    from . import check, sim
    tools = tool_paths(found)
    if "iverilog" not in sim.available(tools):
        return False, None
    res = sim.simulate([("design.v", check.SMOKE_DUT), ("tb.v", check.SMOKE_TB)], "tb", False, "iverilog",
                       tools, cfg, env=process_env(found))
    return bool(res["verdict"] == "pass" and res["wave"] and res["wave"]["signals"]), res


def choose_flow(found, cfg, preferred=None):
    """The xsim flow for this machine: the smoke test with the flow that is set (default
    standalone); when that fails and the other one passes, the other one. Returns (flow, works,
    lines to say)."""
    flow = preferred if preferred in FLOWS else "standalone"
    ok, res = _smoke(found, flow, cfg)
    if ok:
        return flow, True, ["Vivado's simulator works: the smoke test passed with the %s flow (%.1f s)."
                            % (flow, res["secs"])]
    other = "steps" if flow == "standalone" else "standalone"
    ok2, res2 = _smoke(found, other, cfg)
    if ok2:
        return other, True, ["Vivado's simulator failed the smoke test with the %s flow and passed it with the %s "
                             "flow, so this machine uses the %s flow (the setting xsim_flow)." % (flow, other, other)]
    lines = ["Vivado's simulator failed the smoke test with both flows. Its last lines:"]
    lines += ["    | " + line for line in ((res or {}).get("log") or "").strip().split("\n")[-12:]]
    return flow, False, lines


def setup(vivado=None, iverilog=None, xsim_jobs=None, quiet_head=False):
    """Finds the tools of this machine, tries them, writes the machine's settings and says what it
    found and wrote. Safe to run again; installs nothing. Returns 0 when xsim works, 1 when Vivado
    was not found or its simulator failed, 2 when a folder given on the command line is wrong."""
    data = read()
    state, why = status(data)
    me = identity()
    if not quiet_head:
        _say("Setting up %s on this machine (%s, %s)." % (config.load_name(), me["name"], me["system"]))
    if state in ("foreign", "unrecorded", "stale"):
        keep = os.path.join(config.WORK_DIR, "settings.previous.json")
        try:
            shutil.copyfile(config.MACHINE_FILE, keep)
            kept = " (the old file is kept as workspace/settings.previous.json)"
        except OSError:
            kept = ""
        _say("%s, so none of them is used: every setting of this machine starts from its default%s."
             % (why[0].upper() + why[1:], kept))
        new = {}
    elif state == "missing":
        new = {}
    else:
        new = {k: v for k, v in data.items() if k not in OWNED}
        for key in ("vivado_dir", "iverilog_dir", "xsim_flow"):
            if data.get(key):
                new[key] = data[key]

    # Vivado and Icarus: the folder named on the command line, else the one the settings name,
    # else PATH, else the usual install places
    given = {"vivado": vivado, "iverilog": iverilog}
    pick = {}
    for fam, root_of in (("vivado", vivado_root), ("iverilog", iverilog_root)):
        if given[fam]:
            root = root_of(given[fam])
            if not root:
                _say("No %s in %s: give the folder that holds %s's bin folder, for example %s." % (
                    "Vivado" if fam == "vivado" else "Icarus Verilog", given[fam],
                    "Vivado" if fam == "vivado" else "Icarus",
                    os.path.join("Xilinx", "2025.1.1", "Vivado") if fam == "vivado" else "iverilog"))
                return 2
            pick[fam] = {"dir": root, "how": "the command line"}
    found = locate({"vivado_dir": (pick.get("vivado") or {}).get("dir") or new.get("vivado_dir"),
                    "iverilog_dir": (pick.get("iverilog") or {}).get("dir") or new.get("iverilog_dir")})
    for fam in ("vivado", "iverilog"):
        if fam in pick:
            found[fam]["how"] = "command line"

    cfg = config.load()
    cfg.update({k: v for k, v in new.items() if k != "machine"})
    rc = 0
    viv = found["vivado"]
    if viv["tools"].get("xelab"):
        where = viv["dir"] or os.path.dirname(viv["tools"]["xelab"])
        _say("Vivado: found %s: %s." % (HOW[viv["how"]], where))
        flow, ok, words = choose_flow(found, cfg, new.get("xsim_flow"))
        for line in words:
            _say(line)
        if not ok:
            rc = 1
        new["xsim_flow"] = flow
        if viv["dir"]:
            new["vivado_dir"] = viv["dir"]
        else:
            new.pop("vivado_dir", None)
    else:
        rc = 1
        new.pop("vivado_dir", None)
        new.setdefault("xsim_flow", "standalone")
        _say("Vivado was not found: not on PATH and not in the usual install places. Run setup again with its folder, "
             "for example: %s" % setup_example())
    ivl = found["iverilog"]
    if ivl["tools"].get("iverilog"):
        where = ivl["dir"] or os.path.dirname(ivl["tools"]["iverilog"])
        ok, res = _smoke_iverilog(found, cfg)
        _say("Icarus Verilog: found %s: %s; the smoke test %s." % (HOW[ivl["how"]], where, "passed" if ok else "FAILED"))
        if ivl["dir"]:
            new["iverilog_dir"] = ivl["dir"]
        else:
            new.pop("iverilog_dir", None)
    else:
        new.pop("iverilog_dir", None)
        _say("Icarus Verilog was not found. It is optional: the site uses Vivado's xsim, and the checks of the "
             "course use Icarus as a second opinion where it is installed.")
    if xsim_jobs is not None:
        new["xsim_jobs"] = max(1, int(xsim_jobs))
    new["python"] = sys.executable
    final = stamp(new)
    write(final)
    write_launcher_python(sys.executable)
    _say("Wrote workspace/settings.json: %s." % ", ".join(
        "%s %s" % (k, json.dumps(final[k])) for k in sorted(final) if k != "machine") +
        " It records this machine (%s, %s); on another machine it is not used." % (me["name"], me["system"]))
    if os.name != "nt":
        path = write_desktop_entry()
        _say("Wrote %s: copy it to the Desktop, right-click it and choose Allow Launching, and a double-click "
             "starts %s." % (os.path.relpath(path, config.ROOT), config.load_name()))
    return rc


def setup_example():
    if os.name == "nt":
        return "run.bat setup --vivado <Vivado folder> (the folder with bin\\xelab.bat in it)"
    return "sh run.sh setup --vivado <Vivado folder> (the folder with bin/xelab in it)"


def desktop_entry():
    """The text of the Linux desktop entry that starts the site: a terminal running run.sh, with
    this machine's paths."""
    name = config.load_name()
    run_sh = os.path.join(config.ROOT, "run.sh")
    return ("[Desktop Entry]\n"
            "Type=Application\n"
            "Version=1.0\n"
            "Name=%s\n"
            "Comment=Start %s and open it in the browser\n"
            "Path=%s\n"
            "Exec=sh \"%s\"\n"
            "Terminal=true\n"
            "Categories=Development;Education;\n") % (name, name, config.ROOT, run_sh)


def write_desktop_entry():
    path = os.path.join(config.WORK_DIR, DESKTOP_FILE)
    os.makedirs(config.WORK_DIR, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(desktop_entry())
    try:
        os.chmod(path, 0o755)
    except OSError:
        pass
    return path


def first_start_needed():
    """(True, words) when the launcher must run setup before anything else."""
    state, why = status(read())
    return state != "ok", state, why
