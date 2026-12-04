"""Reads a VCD waveform file into a structure the browser can draw."""
import re

_HDR = re.compile(r"\$(\w+)\b(.*?)\$end", re.S)
_SKIP_TYPES = ("real", "realtime", "event", "parameter", "string")
# signals a simulator adds for its own use (xsim names them xilinx_isim_temp_...)
_TOOL_NAMES = ("xilinx_isim_temp",)


def load(path, max_bytes=40_000_000, max_changes=1_000_000, max_signals=5000):
    """A signal that shares its VCD code with an earlier one (the same net seen from the
    testbench and from inside the design) carries "alias": <index of that signal> instead of
    its own list of changes, so the list is sent only once. A run that reaches the default time
    limit with an 8 ns clock fits within max_changes on both simulators. The size is bounded by
    max_changes and max_bytes; max_signals only guards the signal chooser (three MAC instances
    with their CRC blocks already come to about 600 signals)."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            data = f.read(max_bytes + 1)
    except OSError:
        return None
    truncated = len(data) > max_bytes
    if truncated:
        data = data[:max_bytes]
    cut = data.find("$enddefinitions")
    if cut < 0:
        return None
    header = data[:cut]
    body_at = data.find("$end", cut)
    body = data[body_at + 4:] if body_at >= 0 else ""

    timescale = "1ns"
    scope = []
    by_code = {}
    first_of = {}
    signals = []
    for m in _HDR.finditer(header):
        kind, rest = m.group(1), m.group(2).split()
        if kind == "timescale":
            timescale = "".join(rest) or "1ns"
        elif kind == "scope" and len(rest) >= 2:
            scope.append(rest[1])
        elif kind == "upscope":
            if scope:
                scope.pop()
        elif kind == "var" and len(rest) >= 4:
            vtype, width, code, name = rest[0], rest[1], rest[2], rest[3]
            if vtype in _SKIP_TYPES or not width.isdigit() or name.startswith(_TOOL_NAMES):
                continue
            if len(signals) >= max_signals:
                truncated = True
                continue
            sig = {
                "name": ".".join(scope + [name]),
                "scope": ".".join(scope),
                "short": name,
                "width": int(width),
                "depth": len(scope),
            }
            if code in by_code:
                sig["alias"] = first_of[code]
            else:
                by_code[code] = []
                first_of[code] = len(signals)
                sig["ch"] = by_code[code]
            signals.append(sig)

    t = 0
    end = 0
    count = 0
    for line in body.split("\n"):
        if not line:
            continue
        c = line[0]
        if c == "#":
            try:
                t = int(line[1:].strip())
            except ValueError:
                continue
            if t > end:
                end = t
        elif c in "01xXzZ":
            changes = by_code.get(line[1:].strip())
            if changes is not None:
                changes.append([t, c.lower()])
                count += 1
        elif c in "bB":
            parts = line[1:].split()
            if len(parts) == 2:
                changes = by_code.get(parts[1])
                if changes is not None:
                    changes.append([t, parts[0].lower()])
                    count += 1
        if count >= max_changes:
            truncated = True
            break

    return {"timescale": timescale, "end": end, "signals": signals, "truncated": truncated}
