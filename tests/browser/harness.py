"""Shared pieces of the browser passes: a site server on a throwaway workspace, and helpers
that drive the problem page. Standard library only; needs Chrome (see cdp.py)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from cdp import Browser, OPENER  # noqa: E402,F401
from eb import machine, sim as simmod  # noqa: E402


class Server:
    """`python etherbits.py serve` on its own port and its own empty workspace. `sim` names the
    simulator in the workspace's settings.json (the site itself offers no choice)."""

    def __init__(self, port, problems=None, sim=None):
        self.port = port
        self.base = "http://127.0.0.1:%d/" % port
        self.work = tempfile.mkdtemp(prefix="eb_browser_ws_")
        if sim:
            # the settings of a machine are used only with the record of the machine that wrote them
            with open(os.path.join(self.work, "settings.json"), "w", encoding="utf-8") as f:
                json.dump(machine.stamp({"simulator": sim}, by="the browser pass"), f)
        env = dict(os.environ, ETHERBITS_WORKSPACE=self.work)
        if problems:
            env["ETHERBITS_PROBLEMS"] = problems
        kwargs = {"cwd": ROOT, "env": env, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        if os.name == "posix":
            kwargs["start_new_session"] = True
        else:
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        self.proc = subprocess.Popen([sys.executable, "etherbits.py", "serve", "--no-browser",
                                      "--port", str(port)], **kwargs)
        for _ in range(100):
            try:
                self.api("/api/state")
                return
            except Exception:
                time.sleep(0.2)
        self.stop()
        raise RuntimeError("the site did not start on port %d" % port)

    def api(self, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path.lstrip("/"), data=data,
                                     headers={"Content-Type": "application/json"})
        return json.load(OPENER.open(req, timeout=600))

    def runs_left(self):
        try:
            return os.listdir(os.path.join(self.work, "runs"))
        except OSError:
            return []

    def stop(self):
        simmod._kill_tree(self.proc)
        try:
            self.proc.wait(10)
        except Exception:
            pass
        for _ in range(10):
            shutil.rmtree(self.work, ignore_errors=True)
            if not os.path.exists(self.work):
                break
            time.sleep(0.3)


# ---- driving the problem page ---------------------------------------------------------------
def editor_set(b, text):
    """Replaces the text of the open tab, as typing would."""
    b.js("document.querySelector('#ed-host .CodeMirror').CodeMirror.setValue(%s)" % json.dumps(text))


def editor_get(b):
    return b.js("document.querySelector('#ed-host .CodeMirror').CodeMirror.getValue()")


ROOM_JS = """(function(){
 var cm = document.querySelector('#ed-host .CodeMirror').CodeMirror;
 var wr = cm.getWrapperElement();
 var gut = cm.getGutterElement().offsetWidth;
 var lh = cm.defaultTextHeight(), cw = cm.defaultCharWidth();
 var cs = getComputedStyle(document.querySelector('#ed-host .CodeMirror-lines'));
 var padV = parseFloat(cs.paddingTop) + parseFloat(cs.paddingBottom);
 var rect = function(s){var e=document.querySelector(s); if(!e) return null; var b=e.getBoundingClientRect();
   return {left:b.left, top:b.top, right:b.right, bottom:b.bottom, width:b.width, height:b.height};};
 var area = document.querySelector('#result-area');
 return JSON.stringify({win:[innerWidth, innerHeight], read:rect('#pane-read'), code:rect('#pane-code'),
   host:rect('#ed-host'), area:area.hidden ? null : rect('#result-area'), size:getComputedStyle(wr).fontSize,
   line:getComputedStyle(wr).lineHeight, lines:Math.floor((wr.clientHeight - padV) / lh),
   cols:Math.floor((wr.clientWidth - gut - 8 - 17) / cw)});
})()"""


def editor_room(b):
    """What the editor shows: whole lines and columns of code (17 px kept for a scrollbar,
    which the headless browser hides), its font, and the boxes of the panes."""
    b.js("document.querySelector('#ed-host .CodeMirror').CodeMirror.refresh()")
    time.sleep(0.2)
    return json.loads(b.js(ROOM_JS))


def chord(b, letter, mods):
    """A letter key with modifiers (2 Ctrl, 8 Shift), as a real key press."""
    up = letter.upper()
    p = {"key": up if mods & 8 else letter, "code": "Key" + up, "windowsVirtualKeyCode": ord(up),
         "nativeVirtualKeyCode": ord(up), "modifiers": mods}
    b.call("Input.dispatchKeyEvent", type="keyDown", **p)
    b.call("Input.dispatchKeyEvent", type="keyUp", **p)
    time.sleep(0.3)


def tab(b, name):
    b.js("document.querySelector('#tab-%s').click()" % name)
    time.sleep(0.2)


def click_wait(b, btn, timeout=300):
    """Clicks an action button and waits for its result (for Run my testbench, for the grading
    too: the result says data-state="running" until the last row)."""
    b.js("document.querySelector(%s).click()" % json.dumps(btn))
    time.sleep(0.3)
    ok = b.wait_for("(function(){var r=document.querySelector('#res'); return r && !r.hidden && "
                    "/Status:/.test(r.innerText) && !/Status: Running/.test(r.innerText) && "
                    "r.getAttribute('data-state') !== 'running' && "
                    "!document.querySelector(%s).disabled;})()" % json.dumps(btn), timeout)
    time.sleep(0.6)
    return ok


def verdict_lines(b):
    """The two lines on top of a Run result: the status, and what the grading says."""
    return b.js("(function(){var s=document.querySelector('#run-top h2'); var t=document.querySelector('#run-top .v-tb');"
                " return [s ? s.innerText : '', t ? t.innerText : ''];})()")


def status(b):
    return b.js("(function(){var r=document.querySelector('#res'); var m=/Status: ([^\\n]+)/.exec(r ? r.innerText : ''); return m ? m[1].trim() : null;})()")


def open_problem(b, server, pid):
    """Opens a problem page and waits until that page, not the one before it, is drawn."""
    b.js("window.__eb_old = document.querySelector('#ed-host')")
    b.go(server.base + "#/p/" + pid, wait=0.3)
    ok = b.wait_for("location.hash === %s && !!document.querySelector('#ed-host .CodeMirror') && "
                    "document.querySelector('#ed-host') !== window.__eb_old" % json.dumps("#/p/" + pid), 20)
    time.sleep(0.4)
    return ok


class Checks:
    """Prints one line per check. A pass that sets `browser` gets, under every failed check, the
    page's requests that failed or did not answer 200 (a page that stays blank is usually one
    whose scripts were refused)."""

    def __init__(self, title):
        self.title = title
        self.failed = []
        self.count = 0
        self.browser = None
        self.shown = 0

    def __call__(self, cond, label):
        self.count += 1
        print(("ok    " if cond else "FAIL  ") + label, flush=True)
        if not cond:
            self.failed.append(label)
            if self.browser is not None:
                bad = self.browser.bad_requests()
                new = bad[self.shown:]
                self.shown = len(bad)
                if not new:
                    print("      (no request failed or answered other than 200 since the last report)")
                for line in new[-12:]:
                    print("      request: " + line, flush=True)

    def done(self):
        print("%s: %d of %d checks passed" % (self.title, self.count - len(self.failed), self.count))
        return 1 if self.failed else 0
