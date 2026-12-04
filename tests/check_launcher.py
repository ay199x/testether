#!/usr/bin/env python3
"""The launcher, started the way a double-click starts it: run.bat on Windows, run.sh on Linux,
with an environment as bare as the file manager gives on a machine where nothing was added to PATH
(only the system's own folders).

    python tests/check_launcher.py [--keep]

It works on copies of this folder made inside workspace/, under names with a space in them (the
launcher, etherbits.py, config.json, eb/, static/ and problems/, with a workspace of their own that
holds the marks and code of tests/fixtures/workspace_m6), and never touches this folder's own
workspace: settings.json, progress.json and code/ hash the same at the end. It checks:

1.  the bare environment really finds no python, xelab or iverilog on PATH;
2.  the first start: the launcher finds a Python by itself, runs setup, says where the site is and
    how to stop it, and the site answers; the browser opens only once the site answers; a run
    folder that a site ended before it could clean up left behind is removed at the start;
3.  doctor through the launcher finds xsim and Icarus from the settings setup wrote;
4.  a Submit on problem 1 runs on xsim;
5.  a second start while the first is running opens no second server and ends with status 0;
6.  a stop while a simulation runs (the window's processes sent the console's break event, which the
    site handles as it handles the window being closed; on Linux SIGHUP, what closing a terminal
    sends) leaves no Python, xelab or xsim process of ours, and workspace/runs empty;
7.  settings as another machine wrote them: the launcher runs setup again and finds the tools,
    xsim_jobs is 1 again, and the marks and the code in the workspace are unchanged;
8.  each failure gives its sentence and keeps the window open until a key is pressed: no Python, a
    Python that is too old, the port taken by another program, Vivado not found (stand-ins);
9.  run.bat is plain ASCII with CRLF line ends and names no folder of this machine; run.sh has LF
    line ends and works as `sh run.sh`; the desktop entry setup writes on Linux has its fields.

Closing a real window is not tried: where Windows Terminal is the default terminal, a launched
console may join a window that holds the user's own tabs.
"""
import hashlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from eb import machine  # noqa: E402

WINDOWS = os.name == "nt"
LAUNCHER = "run.bat" if WINDOWS else "run.sh"
WORK = os.path.join(ROOT, "workspace")
COPY_PARTS = ("run.bat", "run.sh", "etherbits.py", "config.json", "eb", "static", "problems")
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
failures = []


def check(cond, label):
    print(("ok    " if cond else "FAIL  ") + label, flush=True)
    if not cond:
        failures.append(label)


# ---- the environment of a double-click --------------------------------------------------------
KEEP_WIN = ("SystemRoot", "windir", "SystemDrive", "ComSpec", "PATHEXT", "TEMP", "TMP", "USERPROFILE", "USERNAME",
            "USERDOMAIN", "COMPUTERNAME", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "ProgramData",
            "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "CommonProgramFiles", "CommonProgramFiles(x86)",
            "CommonProgramW6432", "PUBLIC", "ALLUSERSPROFILE", "OS", "PROCESSOR_ARCHITECTURE",
            "PROCESSOR_IDENTIFIER", "PROCESSOR_LEVEL", "PROCESSOR_REVISION", "NUMBER_OF_PROCESSORS")
KEEP_POSIX = ("HOME", "USER", "LOGNAME", "LANG", "DISPLAY", "XDG_RUNTIME_DIR", "TMPDIR")


def bare_env(extra=None):
    """What a double-click gets on a machine where nothing was added to PATH: the system's own
    variables and folders only."""
    if WINDOWS:
        env = {k: os.environ[k] for k in KEEP_WIN if k in os.environ}
        sysroot = os.environ["SystemRoot"]
        env["PATH"] = os.pathsep.join([
            os.path.join(sysroot, "system32"), sysroot, os.path.join(sysroot, "System32", "Wbem"),
            os.path.join(sysroot, "System32", "WindowsPowerShell", "v1.0"),
            os.path.join(sysroot, "System32", "OpenSSH"),
            os.path.join(os.environ.get("LOCALAPPDATA", sysroot), "Microsoft", "WindowsApps")])
    else:
        env = {k: os.environ[k] for k in KEEP_POSIX if k in os.environ}
        env["PATH"] = "/usr/local/bin:/usr/bin:/bin"
    env["ETHERBITS_NO_BROWSER"] = "1"
    env.update(extra or {})
    return env


def runs_ok(env, cmd):
    """Whether cmd runs and ends with status 0 in env (found on its PATH as cmd or sh would)."""
    try:
        if WINDOWS:
            r = subprocess.run(["cmd.exe", "/c"] + cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               stdin=subprocess.DEVNULL, timeout=60)
        else:
            r = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               stdin=subprocess.DEVNULL, timeout=60)
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def found_on(env, name):
    """Whether `name` is found on the PATH of env (as cmd or sh would find it)."""
    if WINDOWS:
        r = subprocess.run(["where", name], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return r.returncode == 0
    r = subprocess.run(["sh", "-c", "command -v " + name], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return r.returncode == 0


# ---- copies of the folder -------------------------------------------------------------------------
def make_copy(name, fixture=True):
    dest = os.path.join(WORK, name)
    if os.path.exists(dest):
        shutil.rmtree(dest)
    os.makedirs(dest)
    for part in COPY_PARTS:
        src = os.path.join(ROOT, part)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(dest, part), ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy2(src, os.path.join(dest, part))
    ws = os.path.join(dest, "workspace")
    if fixture:
        shutil.copytree(os.path.join(ROOT, "tests", "fixtures", "workspace_m6"), ws,
                        ignore=shutil.ignore_patterns("marks_before.json"))
    else:
        os.makedirs(ws)
    return dest


def tree_hash(path):
    """One hash over every file under path (names and bytes), or of the file itself."""
    h = hashlib.sha256()
    if os.path.isfile(path):
        with open(path, "rb") as f:
            h.update(f.read())
        return h.hexdigest()
    if not os.path.isdir(path):
        return "absent"
    for base, dirs, files in sorted(os.walk(path)):
        dirs.sort()
        for fn in sorted(files):
            p = os.path.join(base, fn)
            h.update(os.path.relpath(p, path).replace(os.sep, "/").encode("utf-8") + b"\0")
            with open(p, "rb") as f:
                h.update(f.read())
    return h.hexdigest()


def free_port(start):
    for port in range(start, start + 200):
        s = socket.socket()
        try:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
        finally:
            s.close()
    raise RuntimeError("no free port")


def set_port(copy, port):
    p = os.path.join(copy, "config.json")
    with open(p, encoding="utf-8") as f:
        cfg = json.load(f)
    cfg["port"] = port
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(cfg, indent=2) + "\n")


# ---- starting the launcher ------------------------------------------------------------------------
class Launch:
    """The launcher of a copy, started with its own console (Windows: a hidden one) or its own
    session (Linux), its output into a file, its input a pipe (the key a held window waits for)."""

    def __init__(self, copy, args=(), env=None, cwd=None):
        self.copy = copy
        fd, self.out_path = tempfile.mkstemp(prefix="launcher_", suffix=".txt", dir=os.path.join(WORK))
        os.close(fd)
        self.out = open(self.out_path, "wb")
        if WINDOWS:
            cmd = [os.path.join(os.environ["SystemRoot"], "System32", "cmd.exe"), "/c",
                   os.path.join(copy, LAUNCHER)] + list(args)
            kwargs = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
        else:
            cmd = ["sh", os.path.join(copy, LAUNCHER)] + list(args)
            kwargs = {"start_new_session": True}
        self.proc = subprocess.Popen(cmd, cwd=cwd or os.path.dirname(copy), env=env or bare_env(),
                                     stdin=subprocess.PIPE, stdout=self.out, stderr=subprocess.STDOUT, **kwargs)

    def text(self):
        with open(self.out_path, "rb") as f:
            return f.read().decode("utf-8", "replace").replace("\r\n", "\n")

    def wait_for(self, words, timeout):
        t0 = time.time()
        while time.time() - t0 < timeout:
            if words in self.text():
                return True
            if self.proc.poll() is not None:
                return words in self.text()
            time.sleep(0.2)
        return False

    def wait(self, timeout):
        try:
            return self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return None

    def press_key(self):
        try:
            self.proc.stdin.write(b"\r\n")
            self.proc.stdin.flush()
            self.proc.stdin.close()
        except OSError:
            pass

    def close(self):
        if self.proc.poll() is None:
            kill_tree(self.proc.pid)
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        self.out.close()
        try:
            os.remove(self.out_path)
        except OSError:
            pass


def run_through(copy, args, env=None, timeout=300):
    """The launcher of a copy run to its end with the key a held window waits for already pressed:
    (status, what it printed)."""
    la = Launch(copy, args, env)
    la.press_key()
    rc = la.wait(timeout)
    text = la.text()
    la.close()
    return rc, text


def kill_tree(pid):
    if WINDOWS:
        subprocess.call(["taskkill", "/F", "/T", "/PID", str(pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        try:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
        except OSError:
            pass


# ---- the processes of one launch ------------------------------------------------------------------
def processes():
    """{pid: (parent pid, program name, start time)} of every process on the machine."""
    out = {}
    if WINDOWS:
        import ctypes
        from ctypes import wintypes

        class Entry(ctypes.Structure):
            _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                        ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                        ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                        ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        k32.OpenProcess.restype = wintypes.HANDLE
        snap = k32.CreateToolhelp32Snapshot(2, 0)
        e = Entry()
        e.dwSize = ctypes.sizeof(Entry)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            start = 0
            h = k32.OpenProcess(0x1000, False, e.th32ProcessID)     # PROCESS_QUERY_LIMITED_INFORMATION
            if h:
                c, x, kk, u = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
                if k32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(x), ctypes.byref(kk), ctypes.byref(u)):
                    start = (c.dwHighDateTime << 32) | c.dwLowDateTime
                k32.CloseHandle(h)
            out[e.th32ProcessID] = (e.th32ParentProcessID, e.szExeFile.lower(), start)
            ok = k32.Process32NextW(snap, ctypes.byref(e))
        k32.CloseHandle(snap)
    else:
        for name in os.listdir("/proc"):
            if not name.isdigit():
                continue
            try:
                with open("/proc/%s/stat" % name, encoding="utf-8", errors="replace") as f:
                    stat = f.read()
                comm = stat[stat.index("(") + 1:stat.rindex(")")]
                rest = stat[stat.rindex(")") + 2:].split()
                out[int(name)] = (int(rest[1]), comm.lower(), int(rest[19]))
            except (OSError, ValueError, IndexError):
                continue
    return out


def tree(root_pid):
    """{pid: (name, start)} of root_pid and everything it started."""
    procs = processes()
    kids = {}
    for pid, (ppid, name, start) in procs.items():
        kids.setdefault(ppid, []).append(pid)
    out = {}
    todo = [root_pid]
    while todo:
        pid = todo.pop()
        if pid in procs and pid not in out:
            out[pid] = (procs[pid][1], procs[pid][2])
            todo += kids.get(pid, [])
    return out


def still_alive(recorded):
    now = processes()
    return {pid: v for pid, v in recorded.items() if pid in now and now[pid][2] == v[1]}


def stop_like_closing(la):
    """What closing the window does to the processes attached to it: on Windows every one of them
    gets the console's control event (here the break event, which the site handles as it handles the
    close event: tests cannot close a window safely); on Linux the terminal's process group gets SIGHUP."""
    if WINDOWS:
        # attach to the launcher's console and send its break event to every process attached to
        # it; the helper keeps itself alive with a handler of its own
        helper = ("import ctypes, sys, time\n"
                  "from ctypes import wintypes\n"
                  "k = ctypes.windll.kernel32\n"
                  "keep = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)(lambda event: True)\n"
                  "k.FreeConsole()\n"
                  "if not k.AttachConsole(int(sys.argv[1])): sys.exit(2)\n"
                  "k.SetConsoleCtrlHandler(keep, True)\n"
                  "ok = k.GenerateConsoleCtrlEvent(1, 0)\n"
                  "time.sleep(1)\n"
                  "sys.exit(0 if ok else 3)\n")
        r = subprocess.run([sys.executable, "-c", helper, str(la.proc.pid)],
                           creationflags=subprocess.CREATE_NO_WINDOW, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return r.returncode == 0
    os.killpg(os.getpgid(la.proc.pid), signal.SIGHUP)
    return True


def listeners(port):
    """The process ids listening on 127.0.0.1:port."""
    pids = set()
    if WINDOWS:
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], stdout=subprocess.PIPE, universal_newlines=True).stdout
        for line in out.splitlines():
            f = line.split()
            if len(f) >= 5 and f[1].endswith(":%d" % port) and f[3] == "LISTENING":
                pids.add(int(f[4]))
    else:
        out = subprocess.run(["ss", "-ltnp"], stdout=subprocess.PIPE, universal_newlines=True).stdout
        for line in out.splitlines():
            if ":%d " % port in line + " ":
                for part in line.split("pid=")[1:]:
                    pids.add(int(part.split(",")[0]))
    return pids


def api(port, path, body=None, timeout=300):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), data=data,
                                 headers={"Content-Type": "application/json"})
    return json.load(OPENER.open(req, timeout=timeout))


def answers(port):
    try:
        return api(port, "/api/ping", timeout=3).get("site") == "etherbits"
    except Exception:
        return False


def held(la, words, label, timeout=120):
    """The launcher printed `words` and then waits for a key; a key ends it with a status not 0."""
    said = la.wait_for(words, timeout)
    time.sleep(2.0)
    waiting = la.proc.poll() is None
    la.press_key()
    rc = la.wait(30)
    text = la.text()
    line = next((ln for ln in text.splitlines() if words in ln), "")
    check(said and waiting and rc not in (None, 0),
          "%s: the window says so in one sentence and stays open until a key is pressed (status %s): %s" % (
              label, rc, line.strip()[:200]))
    la.close()
    return text


class OtherProgram(BaseHTTPRequestHandler):
    """Another program's web server, on the port the site wants."""
    def do_GET(self):
        body = b"<html>another program</html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


# ---- the checks ------------------------------------------------------------------------------------
def main():
    keep = "--keep" in sys.argv
    t0 = time.time()
    real = {name: tree_hash(os.path.join(WORK, name)) for name in ("settings.json", "progress.json", "code")}
    copies = []
    launches = []
    try:
        check_files()
        env = bare_env()
        if WINDOWS:
            stubs = [n for n in ("python", "python3") if found_on(env, n)]
            runs_python = [n for n in stubs if runs_ok(env, [n, "-c", "import sys; print(sys.version)"])]
            check(not runs_python and not found_on(env, "xelab") and not found_on(env, "iverilog"),
                  "the bare environment finds no xelab and no iverilog on PATH, and no Python that runs%s (PATH: %s)" % (
                      " (%s there is the Store's stand-in, which does not run Python)" % " and ".join(stubs) if stubs else "",
                      env["PATH"]))
        else:
            # the system's own folders hold the system's Python, and Icarus where the package manager
            # installed it; Vivado is never there
            check(not found_on(env, "xelab"), "the bare environment finds no xelab on PATH (PATH: %s)" % env["PATH"])

        copy = make_copy("launcher check")
        copies.append(copy)
        check(" " in copy, "the copy's path has a space in it: %s" % os.path.relpath(copy, ROOT))
        port = free_port(8710)
        set_port(copy, port)
        # run folders as a site ended before it could remove them leaves them (its process gone), and
        # one of a program that still runs (this one)
        runs_dir = os.path.join(copy, "workspace", "runs")
        os.makedirs(runs_dir, exist_ok=True)
        ended = subprocess.Popen([sys.executable, "-c", "pass"])
        ended.wait()
        dead_dir = os.path.join(runs_dir, "run_p%d_left" % ended.pid)
        live_dir = os.path.join(runs_dir, "run_p%d_inuse" % os.getpid())
        os.makedirs(dead_dir)
        os.makedirs(live_dir)

        # 2. the first start
        la = Launch(copy)
        launches.append(la)
        up = la.wait_for("is running at http://127.0.0.1:%d" % port, 240)
        text = la.text()
        check(up and answers(port), "the first start: the site answers at port %d after %.0f s" % (port, time.time() - t0))
        check(not os.path.exists(dead_dir) and os.path.isdir(live_dir),
              "the start removes the run folder a site that was ended left behind, and keeps one a running program uses")
        shutil.rmtree(live_dir, ignore_errors=True)
        check("First start on this machine" in text and "Wrote workspace/settings.json" in text and
              "Vivado: found" in text and "smoke test passed" in text,
              "on the first start the launcher found a Python by itself and ran setup, which found the tools: %s" % (
                  " | ".join(ln for ln in text.splitlines() if ln.startswith(("Vivado", "Icarus"))))[:260])
        check("To stop it, close this window." in text, "the window says where the site is and how to stop it")
        opened = la.wait_for("the browser would open http://127.0.0.1:%d now" % port, 30)
        lines = la.text().splitlines()
        at = next((i for i, ln in enumerate(lines) if "is running at" in ln), None)
        bo = next((i for i, ln in enumerate(lines) if "the browser would open" in ln), None)
        check(opened and at is not None and bo is not None and bo > at,
              "the server opens the browser once it answers (not before)")
        settings = json.load(open(os.path.join(copy, "workspace", "settings.json"), encoding="utf-8"))
        me = machine.identity()
        check(settings.get("machine", {}).get("name") == me["name"] and settings.get("vivado_dir") and
              settings.get("python") and os.path.isfile(settings["python"]),
              "setup wrote the machine's record, the tool folders and the Python it ran with (%s)" % settings.get("python"))

        # 3. doctor through the launcher
        rc, text = run_through(copy, ["doctor"])
        xelab = next((ln for ln in text.splitlines() if ln.strip().startswith("xelab")), "")
        check(rc == 0 and "xelab" in text and "iverilog" in text and
              text.count("found in the folder workspace/settings.json names") >= 2 and "xsim      ok" in text,
              "doctor through the launcher finds xsim and Icarus from the settings and both pass the smoke test (%s)" % xelab.strip())

        # 4. a Submit on problem 1
        state = api(port, "/api/state")
        first = state["stages"][0]["problems"][0]
        sol = None
        with open(os.path.join(copy, "problems", "00-toolbox", first["id"] + ".ebp"), encoding="utf-8") as f:
            from eb import problems as probmod
            sol = probmod.parse(f.read(), first["id"], "00-toolbox").part("solution design")
        res = api(port, "/api/submit", {"id": first["id"], "design": sol})
        check(res.get("sim") == "xsim" and res.get("solved") and "Vivado xsim" in res.get("sim_label", ""),
              "a Submit on problem 1 runs on %s and is accepted" % res.get("sim_label"))

        # 5. a second start while the first is running
        before = listeners(port)
        rc, text = run_through(copy, [])
        after = listeners(port)
        check(rc == 0 and "already running at http://127.0.0.1:%d" % port in text and before == after and len(after) == 1,
              "a second start opens no second server (listening: %s, then %s) and ends with status 0: %s" % (
                  sorted(before), sorted(after), text.strip().splitlines()[-2:]))

        # 6. a stop while a simulation runs
        tb = "module tb;\n    initial forever begin end\nendmodule\n"
        job = api(port, "/api/run", {"id": first["id"], "design": sol, "tb": tb})
        sims = {}
        for _ in range(240):
            procs = tree(la.proc.pid)
            sims = {p: v for p, v in procs.items() if v[0].startswith(("xelab", "xsim", "xsimk", "vvp", "iverilog"))}
            if sims:
                break
            time.sleep(0.25)
        recorded = tree(la.proc.pid)
        names = sorted({v[0] for v in recorded.values()})
        check(bool(sims) and job.get("job"), "a never-ending testbench is running on the site: %s" % ", ".join(names))
        sent = stop_like_closing(la)
        for _ in range(40):
            if not answers(port):
                break
            time.sleep(0.5)
        # cmd may ask "Terminate batch job (Y/N)?", or hold the window after the server's exit status
        try:
            la.proc.stdin.write(b"Y\r\n")
            la.proc.stdin.flush()
        except OSError:
            pass
        la.press_key()
        la.wait(30)
        time.sleep(3.0)
        left = still_alive(recorded)
        runs = os.path.join(copy, "workspace", "runs")
        runs_left = os.listdir(runs) if os.path.isdir(runs) else []
        check(sent and not left and not runs_left,
              "after the stop (the event the window's processes get when it is closed) no process of ours is left "
              "(%d recorded: %s; left: %s) and workspace/runs is empty (%s)" % (
                  len(recorded), ", ".join(names), sorted({v[0] for v in left.values()}), runs_left))
        check(not answers(port), "the site no longer answers after the stop")
        la.close()

        # 7. settings as another machine wrote them
        ws = os.path.join(copy, "workspace")
        other = {"machine": {"name": me["name"] + "-other", "system": "Linux" if WINDOWS else "Windows",
                             "written": "2026-11-01 10:00", "by": "setup"},
                 "vivado_dir": "/opt/Xilinx/2026.1/Vivado" if WINDOWS else "C:\\Xilinx\\2025.1.1\\Vivado",
                 "iverilog_dir": "/usr" if WINDOWS else "C:\\iverilog",
                 "python": "/usr/bin/python3" if WINDOWS else "C:\\Python311\\python.exe",
                 "xsim_jobs": 4, "xsim_flow": "steps"}
        with open(os.path.join(ws, "settings.json"), "w", encoding="utf-8") as f:
            json.dump(other, f, indent=2)
        with open(os.path.join(ws, machine.LAUNCHER_PYTHON), "w", encoding="utf-8") as f:
            f.write(other["python"])
        marks = (tree_hash(os.path.join(ws, "progress.json")), tree_hash(os.path.join(ws, "code")))
        rc, text = run_through(copy, ["doctor"])
        now = json.load(open(os.path.join(ws, "settings.json"), encoding="utf-8"))
        check(rc == 0 and "written on another machine" in text and "Vivado: found" in text and
              now["machine"]["name"] == me["name"] and "xsim_jobs" not in now and now.get("xsim_flow") == "standalone" and
              "(xsim_jobs): 1" in text,
              "with settings from another machine the launcher runs setup again, finds the tools, and xsim_jobs is 1 "
              "again (%s)" % next((ln for ln in text.splitlines() if "another machine" in ln), "")[:160])
        check(marks == (tree_hash(os.path.join(ws, "progress.json")), tree_hash(os.path.join(ws, "code"))) and
              os.path.isfile(os.path.join(ws, "settings.previous.json")),
              "the marks and the code in the workspace are unchanged, and the old settings are kept beside them")

        # 8. each failure gives its sentence
        empty = tempfile.mkdtemp(prefix="eb_empty_", dir=WORK)
        nopy = make_copy("launcher check failures", fixture=False)
        copies.append(nopy)
        if WINDOWS:
            sysroot = os.environ["SystemRoot"]
            hide = {"USERPROFILE": empty, "LOCALAPPDATA": empty, "ProgramData": empty, "SystemDrive": empty,
                    "PATH": os.path.join(sysroot, "System32")}
        else:
            tools = os.path.join(empty, "bin")
            os.makedirs(tools)
            for name in ("sh", "dirname", "basename", "cat"):
                path = shutil.which(name)
                if path:
                    os.symlink(path, os.path.join(tools, name))
            hide = {"HOME": empty, "PATH": tools}
        fixed = [d for d in ("/opt/anaconda3", "/opt/miniconda3", "/opt/conda") if not WINDOWS and os.path.isdir(d)]
        visible = [n for n in ("py", "python", "python3") if found_on(bare_env(hide), n)]
        can_hide = not visible and not fixed
        if not can_hide:
            # not a fault of the launcher: this machine has a Python where no environment can hide it
            print("skip  no Python and a Python that is too old: a stand-in environment without Python cannot be made "
                  "here (%s)" % (", ".join(fixed + visible)), flush=True)
        else:
            held(Launch(nopy, [], bare_env(hide)), "Python was not found.", "no Python")
        old = os.path.join(empty, "old")
        os.makedirs(old)
        if WINDOWS:
            with open(os.path.join(old, "python.bat"), "w", encoding="ascii", newline="\r\n") as f:
                f.write("@echo off\necho %* | find \"sys.exit\" >nul && exit /b 3\necho 3.6.8\n")
            env_old = bare_env(dict(hide, PATH=hide["PATH"] + os.pathsep + old))
        else:
            with open(os.path.join(old, "python3"), "w", encoding="utf-8", newline="\n") as f:
                f.write('#!/bin/sh\ncase "$*" in *sys.exit*) exit 3 ;; esac\necho 3.6.8\n')
            os.chmod(os.path.join(old, "python3"), 0o755)
            env_old = bare_env(dict(hide, PATH=hide["PATH"] + os.pathsep + old))
        if can_hide:
            held(Launch(nopy, [], env_old), "Python 3.6.8 was found", "a Python that is too old (a stand-in that says 3.6.8)")

        taken = free_port(port + 20)
        other_srv = HTTPServer(("127.0.0.1", taken), OtherProgram)
        threading.Thread(target=other_srv.serve_forever, daemon=True).start()
        try:
            set_port(copy, taken)
            held(Launch(copy, []), "Port %d is taken by another program" % taken, "the port taken by another program")
        finally:
            other_srv.shutdown()
            other_srv.server_close()
            set_port(copy, port)

        novivado = make_copy("launcher check no vivado", fixture=False)
        copies.append(novivado)
        env_nv = bare_env({"ETHERBITS_INSTALL_ROOTS": empty})
        text = held(Launch(novivado, ["doctor"], env_nv), "Vivado was not found", "Vivado not found (no install place holds it)")
        icarus = machine.locate({})["iverilog"]["dir"]
        if icarus:
            # Icarus there and Vivado not: the site starts on Icarus and its home page says what is missing
            rc, text = run_through(novivado, ["setup", "--iverilog", icarus], env_nv)
            nv_port = free_port(port + 40)
            set_port(novivado, nv_port)
            la2 = Launch(novivado, [], env_nv)
            launches.append(la2)
            up = la2.wait_for("is running at", 120) and answers(nv_port)
            missing = api(nv_port, "/api/state").get("missing", "") if up else ""
            check(up and "Vivado was not found. Run setup, or see Start in the README." in missing and
                  "Vivado was not found. Run setup, or see Start in the README." in la2.text(),
                  "without Vivado the site still starts on Icarus, and its window and home page say in one line what "
                  "is missing: %s" % missing)
            stop_like_closing(la2)
            la2.wait(30)
            la2.close()
        shutil.rmtree(empty, ignore_errors=True)
    finally:
        for la in launches:
            la.close()
        if not keep:
            for c in copies:
                for _ in range(10):
                    shutil.rmtree(c, ignore_errors=True)
                    if not os.path.exists(c):
                        break
                    time.sleep(0.5)
    now = {name: tree_hash(os.path.join(WORK, name)) for name in ("settings.json", "progress.json", "code")}
    check(now == real, "this folder's own workspace is untouched (settings.json, progress.json, code/)")
    print("\n%d failed" % len(failures) if failures else "\nall launcher checks passed (%.0f s)" % (time.time() - t0))
    return 1 if failures else 0


def check_files():
    with open(os.path.join(ROOT, "run.bat"), "rb") as f:
        bat = f.read()
    lines = bat.split(b"\n")
    check(all(b < 128 for b in bat) and bat.count(b"\r\n") == bat.count(b"\n") and bat.count(b"\n") > 20,
          "run.bat is plain ASCII with CRLF line ends (%d lines)" % bat.count(b"\n"))
    import re
    bad = [ln for ln in lines if re.search(rb"[A-Za-z]:\\(?!tools\\Xilinx)", ln) and not ln.startswith(b"rem")]
    check(not bad, "run.bat names no folder of this machine (outside its comments): %s" % bad[:2])
    with open(os.path.join(ROOT, "run.sh"), "rb") as f:
        sh = f.read()
    check(b"\r" not in sh and sh.startswith(b"#!/bin/sh"), "run.sh has LF line ends and starts with #!/bin/sh")
    check(b'cd "$(dirname "$0")"' in sh and b"#!/bin/sh" in sh and not re.search(rb"(?m)^[^#]*\bbash\b", sh),
          "run.sh changes to its own folder first and uses only sh, so `sh run.sh` works from anywhere, without the "
          "executable bit")
    entry = machine.desktop_entry()
    fields = dict(ln.split("=", 1) for ln in entry.splitlines()[1:] if "=" in ln)
    check(entry.startswith("[Desktop Entry]\n") and fields.get("Type") == "Application" and fields.get("Terminal") == "true"
          and fields.get("Exec", "").startswith("sh \"") and fields["Exec"].endswith("run.sh\"") and fields.get("Path"),
          "the desktop entry setup writes on Linux opens a terminal that runs run.sh in this folder (%s)" % fields.get("Exec"))


if __name__ == "__main__":
    sys.exit(main())
