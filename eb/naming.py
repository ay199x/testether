"""The name the site shows, from one setting: "name" in config.json (default EtherBits).

The page's title and bar, the welcome text, the export's README and this folder's README heading
all take it from there. `python etherbits.py name "New name"` changes the setting and the README
heading together; without a name it prints the current one and whether the README agrees. The
command, the folder and the file names do not change.
"""
import json
import os
import re

from . import config

README = os.path.join(config.ROOT, "README.md")


def current():
    return config.load().get("name") or config.DEFAULTS["name"]


def readme_heading():
    with open(README, encoding="utf-8") as f:
        first = f.readline().rstrip("\n")
    return first[2:] if first.startswith("# ") else None


def set_name(name):
    name = " ".join(name.split())
    if not name or len(name) > 40 or re.search(r"[<>\"\\]", name):
        raise ValueError("a name of 1 to 40 characters, without < > \" or a backslash")
    path = os.path.join(config.ROOT, "config.json")
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    cfg["name"] = name
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(cfg, indent=2) + "\n")
    with open(README, encoding="utf-8") as f:
        lines = f.read().split("\n")
    lines[0] = "# " + name
    with open(README, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))
    return name


def main(name=None):
    if name:
        try:
            print("The site is now called %s (config.json and the README heading)." % set_name(name))
        except ValueError as exc:
            print(exc)
            return 1
        return 0
    head = readme_heading()
    print("The site is called %s; the README heading says %s." % (current(), head))
    return 0 if head == current() else 1
