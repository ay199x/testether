"""A small Chrome DevTools Protocol client (standard library only): screenshots and page
scripting for the browser passes. Chrome is found on PATH, in the usual install folders, or
through the CHROME environment variable.

    from cdp import Browser
    b = Browser(width=1280, height=800)
    b.go(url); b.js("..."); b.shot("file.png")
"""
import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import urllib.request

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def find_chrome():
    """Path of Chrome (or Chromium), or None."""
    env = os.environ.get("CHROME")
    if env and os.path.exists(env):
        return env
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome"):
        path = shutil.which(name)
        if path:
            return path
    for base in (os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)"),
                 os.environ.get("LOCALAPPDATA")):
        if base:
            path = os.path.join(base, "Google", "Chrome", "Application", "chrome.exe")
            if os.path.exists(path):
                return path
    return None


class WS:
    def __init__(self, url):
        assert url.startswith("ws://")
        rest = url[5:]
        hostport, path = rest.split("/", 1)
        host, port = hostport.split(":")
        self.s = socket.create_connection((host, int(port)))
        key = base64.b64encode(os.urandom(16)).decode()
        req = ("GET /%s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n") % (path, hostport, key)
        self.s.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.s.recv(4096)
        self.extra = buf.split(b"\r\n\r\n", 1)[1]

    def _recv(self, n):
        while len(self.extra) < n:
            chunk = self.s.recv(1 << 20)
            if not chunk:
                raise EOFError
            self.extra += chunk
        out, self.extra = self.extra[:n], self.extra[n:]
        return out

    def send(self, text):
        data = text.encode()
        head = bytearray([0x81])
        n = len(data)
        if n < 126:
            head.append(0x80 | n)
        elif n < 65536:
            head.append(0x80 | 126)
            head += struct.pack(">H", n)
        else:
            head.append(0x80 | 127)
            head += struct.pack(">Q", n)
        mask = os.urandom(4)
        head += mask
        self.s.sendall(bytes(head) + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def recv(self):
        msg = b""
        while True:
            b0, b1 = self._recv(2)
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._recv(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._recv(8))[0]
            payload = self._recv(n)
            op = b0 & 0x0F
            if op == 9:
                continue
            msg += payload
            if b0 & 0x80:
                return msg.decode("utf-8", "replace")


def port_answers(port):
    """True when something already answers on this Chrome debugging port."""
    try:
        OPENER.open("http://127.0.0.1:%d/json/version" % port, timeout=1.5).read()
        return True
    except Exception:
        return False


class Browser:
    def __init__(self, width=1280, height=800, port=9333, extra_args=()):
        chrome = find_chrome()
        if not chrome:
            raise RuntimeError("Chrome was not found. Set CHROME to its path.")
        if port_answers(port):
            # a pass would otherwise drive that other browser and report on the wrong pages
            raise RuntimeError("Chrome's debugging port %d already answers: another browser pass is "
                               "running, or a Chrome from an earlier one was left open. Close it and "
                               "start again." % port)
        self.prof = tempfile.mkdtemp(prefix="eb_chrome_")
        self.proc = subprocess.Popen([chrome, "--headless=new", "--remote-debugging-port=%d" % port,
                                      "--user-data-dir=" + self.prof, "--no-first-run",
                                      "--hide-scrollbars", "--force-device-scale-factor=1",
                                      "--window-size=%d,%d" % (width, height)] + list(extra_args) + ["about:blank"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                tabs = json.load(OPENER.open("http://127.0.0.1:%d/json" % port))
                page = [t for t in tabs if t["type"] == "page"][0]
                break
            except Exception:
                time.sleep(0.1)
        self.ws = WS(page["webSocketDebuggerUrl"])
        self.n = 0
        self.events = []
        self.urls = {}          # request id -> URL
        self.bad = []           # requests that failed or did not answer 200
        self.call("Page.enable")
        self.call("Runtime.enable")
        self.call("Network.enable")
        self.size(width, height)

    def _event(self, m):
        method = m.get("method", "")
        p = m.get("params", {})
        if method == "Network.requestWillBeSent":
            self.urls[p.get("requestId")] = p.get("request", {}).get("url", "")
            return
        if method == "Network.responseReceived":
            r = p.get("response", {})
            url = r.get("url", "")
            if r.get("status") not in (200, 304) and not url.startswith("data:"):
                self.bad.append("%s %s answered %s" % (time.strftime("%H:%M:%S"), url, r.get("status")))
            return
        if method == "Network.loadingFailed":
            if p.get("canceled"):
                return
            self.bad.append("%s %s failed: %s" % (time.strftime("%H:%M:%S"),
                                                   self.urls.get(p.get("requestId"), "?"), p.get("errorText")))
            return
        if method.startswith("Network."):
            return
        self.events.append(m)

    def bad_requests(self):
        """Requests that failed (refused, reset, blocked) or answered anything but 200 or 304."""
        try:
            self.call("Runtime.evaluate", expression="1")     # takes in the events still queued
        except Exception:
            pass
        return list(self.bad)

    def call(self, method, **params):
        self.n += 1
        my = self.n
        self.ws.send(json.dumps({"id": my, "method": method, "params": params}))
        while True:
            m = json.loads(self.ws.recv())
            if m.get("id") == my:
                if "error" in m:
                    raise RuntimeError(m["error"])
                return m.get("result")
            self._event(m)

    def size(self, w, h):
        self.w, self.h = w, h
        self.call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=False)

    def go(self, url, wait=1.0):
        self.call("Page.navigate", url=url)
        t0 = time.time()
        while time.time() - t0 < 20:
            if self.js("document.readyState") == "complete":
                break
            time.sleep(0.2)
        time.sleep(wait)

    def js(self, expr, await_promise=False):
        r = self.call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=await_promise)
        if r.get("exceptionDetails"):
            raise RuntimeError(json.dumps(r["exceptionDetails"])[:800])
        return r["result"].get("value")

    def console_errors(self):
        out = []
        for m in self.events:
            if m.get("method") == "Runtime.exceptionThrown":
                out.append(json.dumps(m["params"]["exceptionDetails"])[:300])
            if m.get("method") == "Runtime.consoleAPICalled" and m["params"]["type"] == "error":
                out.append(json.dumps(m["params"]["args"])[:300])
        return out

    def wait_for(self, expr, timeout=60, step=0.3):
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                if self.js(expr):
                    return True
            except Exception:
                pass
            time.sleep(step)
        return False

    def shot(self, path, full=False):
        params = {"format": "png"}
        if full:
            h = self.js("Math.max(document.documentElement.scrollHeight, document.body.scrollHeight)")
            params["clip"] = {"x": 0, "y": 0, "width": self.w, "height": min(int(h), 6000), "scale": 1}
            params["captureBeyondViewport"] = True
        data = self.call("Page.captureScreenshot", **params)["data"]
        with open(path, "wb") as f:
            f.write(base64.b64decode(data))

    def click(self, x, y):
        """A real left click at page coordinates (for pages that listen to mouse events)."""
        self.call("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y, button="none")
        for kind in ("mousePressed", "mouseReleased"):
            self.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1)

    def key(self, key, code=None, mods=0, text=None):
        base = {"key": key, "code": code or key, "modifiers": mods}
        if text:
            base["text"] = text
        self.call("Input.dispatchKeyEvent", type="keyDown", **base)
        self.call("Input.dispatchKeyEvent", type="keyUp", **base)

    def close(self):
        try:
            self.call("Browser.close")
        except Exception:
            pass
        try:
            self.proc.wait(5)
        except Exception:
            self.proc.kill()
        for _ in range(10):
            shutil.rmtree(self.prof, ignore_errors=True)
            if not os.path.exists(self.prof):
                break
            time.sleep(0.3)
