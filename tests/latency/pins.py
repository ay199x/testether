"""The latency lab's second opinion: frames and their times read straight from a VCD of the six
RGMII pins (tb.phy_rx_clk, phy_rxd, phy_rx_ctl, phy_tx_clk, phy_txd, phy_tx_ctl), without the
testbench's own monitor.

On every rising edge of a clock the pins' low nibble and control are taken as they were just
before that instant (the value of the last change before it), on the next falling edge the high
nibble; the control taken on the rising edge is the data-valid. A frame is a run of valid bytes;
its first byte is the SFD (the first D5 after the preamble) and its last the last FCS byte; their
rising edges are the frame's first and last times. Times are integers in the VCD's own unit."""
import re

PINS = ("phy_rx_clk", "phy_rxd", "phy_rx_ctl", "phy_tx_clk", "phy_txd", "phy_tx_ctl")


def _val(text):
    text = text.lower()
    if any(c in "xz" for c in text):
        return None
    return int(text, 2)


def read(path):
    """{"unit_fs": fs per VCD unit, "rx": [frame], "tx": [frame]}; a frame is a dict with t_first,
    t_last (VCD units), bytes (after the SFD, FCS included) and gap (idle bytes before it)."""
    ids = {}
    unit_fs = 1
    scope = []
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = iter(f)
        header = []
        for line in lines:
            header.append(line)
            if "$enddefinitions" in line:
                break
        head = " ".join(header)
        m = re.search(r"\$timescale\s+(\d+)\s*([munpf]?s)\s+\$end", head)
        if m:
            unit_fs = int(m.group(1)) * {"s": 10 ** 15, "ms": 10 ** 12, "us": 10 ** 9, "ns": 10 ** 6,
                                          "ps": 10 ** 3, "fs": 1}[m.group(2)]
        for tok in re.finditer(r"\$(scope)\s+\w+\s+(\S+)\s+\$end|\$(upscope)\s+\$end|\$var\s+\w+\s+\d+\s+(\S+)\s+(\S+)(?:\s+\[[^\]]*\])?\s+\$end", head):
            if tok.group(1):
                scope.append(tok.group(2))
            elif tok.group(3):
                scope.pop()
            elif scope == ["tb"] and re.sub(r"\[.*\]$", "", tok.group(5)) in PINS:
                ids[tok.group(4)] = re.sub(r"\[.*\]$", "", tok.group(5))
        cur = {name: None for name in PINS}
        edges = {"rx": [], "tx": []}       # (rising?, time, data, ctl) with the values before the edge
        t = 0
        pending = []

        def flush(time):
            # the clocks' edges at this time take the data as they were before it
            before = dict(cur)
            for name, value in pending:
                if name in ("phy_rx_clk", "phy_tx_clk"):
                    side = "rx" if name == "phy_rx_clk" else "tx"
                    old = before[name]
                    if old == 0 and value == 1:
                        edges[side].append((True, time, before["phy_%sd" % side], before["phy_%s_ctl" % side]))
                    elif old == 1 and value == 0:
                        edges[side].append((False, time, before["phy_%sd" % side], before["phy_%s_ctl" % side]))
            for name, value in pending:
                cur[name] = value
            pending.clear()

        for line in lines:
            line = line.strip()
            if not line:
                continue
            if line[0] == "#":
                flush(t)
                t = int(line[1:])
            elif line[0] in "bB":
                v, code = line[1:].split()
                if code in ids:
                    pending.append((ids[code], _val(v)))
            elif line[0] in "01xzXZ":
                if line[1:] in ids:
                    pending.append((ids[line[1:]], _val(line[0])))
            elif line.startswith("$dumpvars") or line.startswith("$end"):
                continue
        flush(t)
    return {"unit_fs": unit_fs, "rx": _frames(edges["rx"]), "tx": _frames(edges["tx"])}


def _frames(edges):
    """Bytes from the edges (a rising edge's low nibble and valid, then the falling edge's high
    nibble), then frames from the runs of valid bytes."""
    data = []
    k = 0
    while k + 1 < len(edges):
        rising, t, lo, dv = edges[k]
        if not rising:
            k += 1
            continue
        falling = edges[k + 1]
        if falling[0]:
            k += 1
            continue
        hi = falling[2]
        byte = None if lo is None or hi is None else (hi << 4) | lo
        data.append((t, byte, dv == 1))
        k += 2
    frames = []
    cur = None
    idle = 0
    for t, byte, valid in data:
        if valid:
            if cur is None:
                cur = {"bytes": [], "t_first": None, "t_last": None, "gap": idle, "sfd": False}
            if not cur["sfd"]:
                if byte == 0xD5:
                    cur["sfd"] = True
                    cur["t_first"] = t
            else:
                cur["bytes"].append(byte)
                cur["t_last"] = t
        else:
            if cur is not None:
                frames.append(cur)
                cur = None
                idle = 0
            idle += 1
    if cur is not None:
        frames.append(cur)
    return frames


def timed(frames):
    """{id: frame} of the frames that carry a timed echo's mark (EB 7A at frame bytes 50 and 51)."""
    out = {}
    for fr in frames:
        b = fr["bytes"]
        if len(b) > 51 and b[12] == 0x08 and b[13] == 0x00 and b[50] == 0xEB and b[51] == 0x7A:
            fid = (b[42] << 24) | (b[43] << 16) | (b[44] << 8) | b[45]
            out.setdefault(fid, []).append(fr)
    return out
