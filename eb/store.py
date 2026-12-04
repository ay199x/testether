"""The learner's saved code and progress, kept under workspace/."""
import json
import os
import threading
import time

from . import config

_lock = threading.RLock()
_PROGRESS = os.path.join(config.WORK_DIR, "progress.json")


def _paths(problem):
    folder = os.path.join(config.CODE_DIR, problem.id)
    return folder, os.path.join(folder, "design" + problem.ext), os.path.join(folder, "tb" + problem.ext)


def _read(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return default


def load_code(problem):
    _, design, tb = _paths(problem)
    return _read(design, problem.part("starter design")), _read(tb, problem.part("starter tb"))


def saved_tb(problem):
    """The learner's own saved testbench, or None when there is none worth copying (never
    saved, or still the bare shell)."""
    from .problems import is_shell
    text = _read(_paths(problem)[2], None)
    if text is None or not text.strip() or is_shell(text):
        return None
    return text


def save_code(problem, design=None, tb=None):
    folder, design_path, tb_path = _paths(problem)
    with _lock:
        os.makedirs(folder, exist_ok=True)
        for path, text in ((design_path, design), (tb_path, tb)):
            if text is not None:
                with open(path, "w", encoding="utf-8", newline="\n") as f:
                    f.write(text)


def _accepted_path(problem):
    return os.path.join(config.CODE_DIR, problem.id, "accepted" + problem.ext)


def save_accepted(problem, design):
    """Keeps a copy of the design that Submit accepted. design.v can change afterwards, while
    later problems that use this one compile the accepted copy."""
    path = _accepted_path(problem)
    with _lock:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(design)


def load_accepted(problem):
    return _read(_accepted_path(problem), None)


def reset_code(problem, which):
    design = problem.part("starter design") if which in ("design", "both") else None
    tb = problem.part("starter tb") if which in ("tb", "both") else None
    save_code(problem, design, tb)
    return load_code(problem)


def _load_progress():
    # under the lock: Windows will not replace a file that another thread has open
    with _lock:
        try:
            with open(_PROGRESS, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}


def _replace(src, dst):
    """os.replace, retried: on Windows a virus scanner can hold the file for a moment."""
    for attempt in range(6):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(0.05)


def entry(problem, data=None):
    data = _load_progress() if data is None else data
    base = {"design_solved": False, "tb_caught": 0, "tb_ok": False,
            "hints": 0, "solution_viewed": False, "attempts": 0}
    base.update(data.get(problem.id, {}))
    base["tb_total"] = len(problem.mutants)
    return base


def all_progress():
    return _load_progress()


def update(problem, **changes):
    with _lock:
        data = _load_progress()
        item = entry(problem, data)
        for key, value in changes.items():
            if key == "attempts":
                item["attempts"] = item.get("attempts", 0) + value
            else:
                item[key] = value
        data[problem.id] = item
        os.makedirs(config.WORK_DIR, exist_ok=True)
        tmp = _PROGRESS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        _replace(tmp, _PROGRESS)
    return item
