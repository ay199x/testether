"""Shared pieces of the stack benches (stages 6 to 9): the MAC benches' helpers, plus a way to
take our design from a file while a problem is being written (--ours FILE)."""
import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("mac_common", os.path.join(os.path.dirname(HERE), "mac", "common.py"))
_mac = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mac)

REF, REF_AXIS, ROOT = _mac.REF, _mac.REF_AXIS, _mac.ROOT
problem, run, theirs = _mac.problem, _mac.run, _mac.theirs


def args(description, frames=500, extra=()):
    extra = tuple(extra) + (("--ours", "", "take our design from this file instead of the problem"),)
    return _mac.args(description, frames, extra)


def ours(pid, a, bug=None, src=None):
    """Our design: the problem's solution, a planted bug (--bug), or the file given with --ours."""
    if getattr(a, "ours", "") and not bug:
        with open(a.ours, encoding="utf-8") as f:
            return f.read()
    return _mac.ours(pid, bug, src)
