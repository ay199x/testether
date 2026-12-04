"""The local web server. Standard library only; listens on 127.0.0.1."""
import json
import os
import socket
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__, config, export, grade, labview, latency, problems as probmod, sim as simmod, store, synth, walk

TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "application/javascript; charset=utf-8", ".svg": "image/svg+xml",
         ".png": "image/png", ".json": "application/json", ".ico": "image/x-icon",
         ".ttf": "font/ttf", ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8"}


class App:
    def __init__(self):
        config.ensure_dirs()
        simmod.clean_runs()
        self.cfg = config.load()
        self.tools = simmod.find_tools()
        self.ctx = grade.Context(self.cfg, self.tools)
        self.reload()

    def reload(self):
        self.stages, self.by_id = probmod.load_all()
        self.order = [p.id for stage in self.stages for p in stage["problems"]]

    def problem(self, pid):
        prob = self.by_id.get(pid)
        if prob is None:
            raise KeyError("unknown problem: %s" % pid)
        return prob

    # ---- JSON views ------------------------------------------------------
    def state(self):
        self.reload()
        progress = store.all_progress()
        default_sim, _, sim_note = simmod.pick(None, "any", self.tools, self.cfg)
        stages = []
        for stage in self.stages:
            items = []
            for prob in stage["problems"]:
                item = store.entry(prob, progress)
                items.append({"id": prob.id, "number": prob.number, "title": prob.title, "needs": prob.needs,
                              "design_solved": item["design_solved"], "tb_ok": item["tb_ok"],
                              "attempts": item.get("attempts", 0),
                              "tb_caught": item["tb_caught"], "tb_total": item["tb_total"]})
            stages.append({"title": stage.get("title", ""), "short": stage.get("short", ""),
                           "blurb": stage.get("blurb", ""), "problems": items})
        name = self.cfg.get("name") or config.DEFAULTS["name"]
        return {"name": name, "version": __version__,
                "board": self.cfg.get("board", ""), "part": self.cfg.get("part", ""),
                "clock_period_ns": self.cfg.get("clock_period_ns", 8.0),
                "sims": simmod.available(self.tools), "default_sim": default_sim,
                "sim_label": simmod.label(default_sim, self.tools), "sim_note": sim_note,
                "xsim_jobs": grade.slot_count(self.ctx, "xsim"),
                "vivado": bool(self.tools.get("vivado")), "missing": self.missing(),
                "stages": stages, "welcome": probmod.welcome().replace("{name}", name)}

    def missing(self):
        """One line for the home page when something is missing, or ''."""
        from . import machine
        state, _ = machine.status(machine.read())
        if state in ("foreign", "unrecorded"):
            return ("The settings in workspace/settings.json were written on another machine and are not used. "
                    "Run setup, or see Start in the README.")
        if not simmod.available(self.tools):
            return "No simulator was found. Run setup, or see Start in the README."
        if not (self.tools.get("xelab") and self.tools.get("xsim")):
            return "Vivado was not found. Run setup, or see Start in the README."
        return ""

    def problem_view(self, pid):
        self.reload()
        prob = self.problem(pid)
        design, tb = store.load_code(prob)
        item = store.entry(prob)
        at = self.order.index(prob.id)
        refs = lambda text: probmod.expand_refs(text, self.by_id)  # noqa: E731
        return {"id": prob.id, "number": prob.number, "title": prob.title, "stage": prob.stage_title,
                "lesson": refs(prob.part("lesson")), "task": refs(prob.part("task")),
                "design": design, "tb": tb, "ext": prob.ext, "needs": prob.needs,
                "top": prob.top, "source": probmod.expand_refs(prob.meta.get("source", ""), self.by_id, links=False), "design_given": prob.design_given,
                "hints_total": len(prob.hints), "hints": [refs(h) for h in prob.hints[:item["hints"]]],
                "progress": item, "errors": prob.errors,
                "uses": [{"id": used.id, "number": used.number, "title": used.title, "top": used.top, "code": code, "mine": mine}
                         for used, code, mine in grade.used_designs(prob)],
                "prev": self.order[at - 1] if at > 0 else None,
                "next": self.order[at + 1] if at + 1 < len(self.order) else None}

    def my_testbenches(self, pid):
        """Earlier problems for which the learner has saved a testbench of their own."""
        self.reload()
        prob = self.problem(pid)
        at = self.order.index(prob.id)
        items = []
        for other in self.order[:at][::-1]:
            if store.saved_tb(self.by_id[other]) is not None:
                items.append({"id": other, "number": self.by_id[other].number, "title": self.by_id[other].title})
        return {"items": items}

    # the packet walk runs one trace at a time; the last result is kept per core and simulator
    def walk_start(self, sim, refs_only, replay=None):
        import threading
        import uuid
        job = uuid.uuid4().hex[:12]
        self.walk_jobs = getattr(self, "walk_jobs", {})
        self.walk_jobs[job] = {"state": "running"}

        def work():
            try:
                if replay:
                    from . import replay as replaymod
                    info, events = replaymod.replay(self.ctx, replay.get("run", ""), int(replay.get("number") or 0))
                    if events is None:
                        self.walk_jobs[job] = {"state": "failed", "error": info.get("error", "The replay failed.")}
                    else:
                        self.walk_jobs[job] = {"state": "done", "events": events, "replay": info, "core": "reference",
                                               "sim": info.get("sim"), "sim_label": info.get("sim_label", ""),
                                               "secs": info.get("secs")}
                    return
                res, events = walk.trace(self.ctx, sim, refs_only)
                if events is None:
                    self.walk_jobs[job] = {"state": "failed", "error": res.get("error") or
                                           "The trace run made no waveform. " + (res.get("log") or "")[-800:]}
                else:
                    self.walk_jobs[job] = {"state": "done", "events": events, "core": res.get("core"),
                                           "sim": res.get("sim"), "sim_label": res.get("sim_label", ""), "secs": res.get("secs"),
                                           "verdict": res.get("verdict"), "log": (res.get("log") or "")[-2000:]}
            except Exception as exc:
                self.walk_jobs[job] = {"state": "failed", "error": "%s: %s" % (type(exc).__name__, exc)}

        threading.Thread(target=work, daemon=True).start()
        return job

    def walk_status(self, job):
        st = getattr(self, "walk_jobs", {}).get(job)
        if st is None:
            raise KeyError("no such trace: %s" % job)
        return st

    def stack(self):
        """static/data/stack.json for the page: each module's problems with their numbers and
        titles of the day, and references in its text written out."""
        self.reload()
        data = walk.load_stack()
        for mod in data["modules"] + data.get("fast", {}).get("modules", []):
            mod["problems"] = [{"id": pid, "number": self.by_id[pid].number, "title": self.by_id[pid].title}
                               for pid in mod.get("problems", []) if pid in self.by_id]
            for key in ("does", "title"):
                if key in mod:
                    mod[key] = probmod.expand_refs(mod[key], self.by_id, links=False)
            for f in mod.get("fsm") or []:
                pid = f.get("problem")
                if pid in self.by_id:
                    f["problem_number"] = self.by_id[pid].number
        return data

    def my_testbench(self, pid):
        text = store.saved_tb(self.problem(pid))
        if text is None:
            raise KeyError("no saved testbench for %s" % pid)
        return {"id": pid, "tb": text}


def wiring_view(design):
    """static/data/wiring/<design>.json, made by `python etherbits.py wiring`."""
    if design not in ("baseline", "fast", "reference"):
        raise KeyError("no design called %s" % design)
    path = os.path.join(config.STATIC_DIR, "data", "wiring", design + ".json")
    if not os.path.isfile(path):
        raise KeyError("No wiring of %s yet: run python etherbits.py wiring%s" % (
            design, " (it needs the reference clone under ref/)" if design == "reference" else ""))
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class Handler(BaseHTTPRequestHandler):
    app = None
    server_version = "EtherBits/" + __version__

    def log_message(self, fmt, *args):
        pass

    # ---- helpers ---------------------------------------------------------
    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj).encode("utf-8"), "application/json")

    def _local(self):
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        if host in ("127.0.0.1", "localhost", "[::1]"):
            return True
        self._json({"error": "%s only answers requests made to localhost." % (
            self.app.cfg.get("name") or config.DEFAULTS["name"])}, 403)
        return False

    def _static(self, rel):
        root = os.path.realpath(config.STATIC_DIR)
        path = os.path.realpath(os.path.join(root, rel))
        if not path.startswith(root + os.sep) or not os.path.isfile(path):
            self._json({"error": "not found"}, 404)
            return
        with open(path, "rb") as f:
            body = f.read()
        self._send(200, body, TYPES.get(os.path.splitext(path)[1], "application/octet-stream"))

    def _capture(self, pid):
        """The capture the last Run of this problem wrote, as a file to save."""
        prob = self.app.problem(pid)
        path = grade.capture_path(prob.id)
        if not os.path.isfile(path):
            self._json({"error": "no capture yet: run a testbench that writes out_frames.hex"}, 404)
            return
        with open(path, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", "application/vnd.tcpdump.pcap")
        self.send_header("Content-Disposition", 'attachment; filename="%s.pcap"' % prob.id)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    # ---- routes ----------------------------------------------------------
    def do_GET(self):
        if not self._local():
            return
        url = urllib.parse.urlparse(self.path)
        query = urllib.parse.parse_qs(url.query)
        try:
            if url.path in ("/", "/index.html"):
                self._static("index.html")
            elif url.path == "/api/ping":
                # what the launcher asks to tell this site from another program on the port
                self._json({"site": "etherbits", "name": self.app.cfg.get("name") or config.DEFAULTS["name"],
                            "folder": config.ROOT, "version": __version__})
            elif url.path.startswith("/static/"):
                self._static(url.path[len("/static/"):])
            elif url.path == "/api/state":
                self._json(self.app.state())
            elif url.path == "/api/problem":
                self._json(self.app.problem_view(query.get("id", [""])[0]))
            elif url.path == "/api/synth":
                self._json(synth.status(query.get("job", [""])[0]))
            elif url.path == "/api/mytbs":
                self._json(self.app.my_testbenches(query.get("id", [""])[0]))
            elif url.path == "/api/mytb":
                self._json(self.app.my_testbench(query.get("id", [""])[0]))
            elif url.path == "/api/capture":
                self._capture(query.get("id", [""])[0])
            elif url.path == "/api/stack":
                self._json(self.app.stack())
            elif url.path == "/api/lab/index":
                self._json(labview.index())
            elif url.path == "/api/lab/run":
                self._json(labview.run_view(query.get("name", [""])[0], query.get("delay", ["ff"])[0]))
            elif url.path == "/api/lab/packet":
                num = query.get("number", [""])[0]
                size = query.get("size", [""])[0]
                self._json(labview.packet_view(query.get("name", [""])[0], int(num) if num else None,
                                               query.get("pick", ["median"])[0], query.get("delay", ["ff"])[0],
                                               int(size) if size.isdigit() else None))
            elif url.path == "/api/lab/sweep":
                self._json(labview.sweep(query.get("core", ["baseline"])[0], query.get("delay", ["ff"])[0]))
            elif url.path == "/api/lab/quick":
                self._json(labview.quick_status(query.get("job", [""])[0]))
            elif url.path == "/api/wiring":
                self._json(wiring_view(query.get("design", ["baseline"])[0]))
            elif url.path == "/api/journey":
                with open(os.path.join(config.STATIC_DIR, "data", "journey.json"), encoding="utf-8") as f:
                    self._json(json.load(f))
            elif url.path == "/api/latency/runs":
                self._json({"runs": latency.list_runs()})
            elif url.path == "/api/latency/run":
                self._json(labview.own_view(query.get("name", [""])[0]))
            elif url.path == "/api/walk":
                self._json(self.app.walk_status(query.get("job", [""])[0]))
            elif url.path == "/api/run":
                self._json(grade.run_status(query.get("job", [""])[0], int(query.get("since", ["0"])[0] or 0)))
            else:
                self._json({"error": "not found"}, 404)
        except KeyError as exc:
            self._json({"error": str(exc).strip("'\"")}, 404)
        except Exception as exc:
            traceback.print_exc()
            self._json({"error": "%s: %s" % (type(exc).__name__, exc)}, 500)

    def do_POST(self):
        if not self._local():
            return
        app = self.app
        try:
            length = int(self.headers.get("Content-Length") or 0)
            data = json.loads(self.rfile.read(length) or b"{}")
            path = urllib.parse.urlparse(self.path).path
            if self._post_site(path, data):
                return
            prob = app.problem(data.get("id", ""))
            sim = data.get("sim")
            if path == "/api/save":
                store.save_code(prob, data.get("design"), data.get("tb"))
                self._json({"ok": True})
            elif path == "/api/run":
                # Run my testbench: the learner's run, then the grading of the testbench. The page
                # starts it and asks for the steps as they come; a script may wait for the end
                if data.get("wait"):
                    self._json(grade.run_now(app.ctx, prob, data.get("design", ""), data.get("tb", "")))
                else:
                    job = grade.start_run(app.ctx, prob, data.get("design", ""), data.get("tb", ""))
                    self._json({"job": job.id})
            elif path == "/api/submit":
                self._json(grade.submit(app.ctx, prob, data.get("design", ""), sim))
            elif path == "/api/hint":
                item = store.entry(prob)
                shown = min(len(prob.hints), item["hints"] + 1)
                store.update(prob, hints=shown)
                self._json({"hints": [probmod.expand_refs(h, app.by_id) for h in prob.hints[:shown]],
                            "hints_total": len(prob.hints)})
            elif path == "/api/solution":
                store.update(prob, solution_viewed=True)
                self._json({"design": prob.part("solution design"), "tb": prob.part("solution tb"),
                            "notes": probmod.expand_refs(prob.part("solution notes"), app.by_id), "ext": prob.ext})
            elif path == "/api/reset":
                design, tb = store.reset_code(prob, data.get("which", "both"))
                self._json({"design": design, "tb": tb})
            elif path == "/api/synth":
                job, err = synth.start(app.ctx, prob, data.get("design", ""))
                self._json({"job": job, "error": err})
            else:
                self._json({"error": "not found"}, 404)
        except KeyError as exc:
            self._json({"error": str(exc).strip("'\"")}, 404)
        except Exception as exc:
            traceback.print_exc()
            self._json({"error": "%s: %s" % (type(exc).__name__, exc)}, 500)


    # ---- the pages that show the whole core: stack map, packet walk, latency lab, export ----
    def _post_site(self, path, data):
        """Routes that belong to no problem. Returns True when the path was one of them."""
        app = self.app
        sim = data.get("sim")
        if path == "/api/stop":
            self._json(grade.stop_run(data.get("job", "")))
        elif path == "/api/lab/quick":
            self._json({"job": labview.start_quick(app.ctx, data.get("scenario", "alone"), data.get("variant"),
                                                   data.get("core") if data.get("core") in ("baseline", "fast") else "baseline",
                                                   refs_only=not data.get("mine"))})
        elif path == "/api/lab/stop":
            self._json(labview.stop_quick(data.get("job", "")))
        elif path == "/api/walk":
            self._json({"job": app.walk_start(sim, data.get("core") == "reference", replay=data.get("replay"))})
        elif path == "/api/latency/save":
            packets = latency.parse(data.get("text", ""))
            if not packets:
                self._json({"error": "No LAT line found. Each line reads: LAT <id> <bytes> <in_ps> <out_ps>"}, 400)
            else:
                name = latency.save(data.get("name") or "pasted", packets, data.get("source") or "pasted lines")
                self._json({"name": name, "count": len(packets)})
        elif path == "/api/latency/delete":
            self._json({"deleted": latency.delete(data.get("name", ""))})
        elif path == "/api/export":
            folder = os.path.join(config.WORK_DIR, "export")
            manifest, where = export.export(folder)
            self._json({"folder": where, "files": len(manifest),
                        "mine": sum(1 for m in manifest if m["from"] == "learner")})
        else:
            return False
        return True


class Server(ThreadingHTTPServer):
    # A browser asks for the page's scripts, styles and fonts over many connections at once. With
    # the standard backlog of 5, Windows refuses the rest, and the page loads without its scripts.
    request_queue_size = 64
    # On Windows the address reuse that HTTPServer asks for lets a second server take a port that
    # one is already listening on, and the two then share the connections. There the port is taken
    # for this server alone; elsewhere reuse only lets a stopped server's port be taken again at once.
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_server(port=None):
    app = App()
    Handler.app = app
    port = int(app.cfg.get("port", 8000)) if port is None else port
    return Server(("127.0.0.1", port), Handler), app, port
