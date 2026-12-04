"""The wiring of a core, generated from its code (the Wiring view of the stack map).

Two readings of the same sources, compared:
- Vivado's: tools/hierarchy.tcl elaborates the design (synth_design -rtl) and lists every
  instance of a module with its parent, after the generate branches are decided, and for each
  link of stack.json the instances its valid net reaches;
- a plain reading of the source files here (`plain`): every module's instances, the generate
  if branches decided from the parameters as they are passed down.
Where the two differ the report says so. The results are stored as data in
static/data/wiring/<design>.json, and the page draws from them.

    python etherbits.py wiring [--design baseline|fast|reference]
"""
import json
import os
import re
import tempfile
import time

from . import config, export, problems as probmod, sim as simmod

WIRING_DIR = os.path.join(config.STATIC_DIR, "data", "wiring")
REF_EXAMPLE = os.path.join(config.ROOT, "ref", "verilog-ethernet")
REF_CORE = ("example", "KC705", "fpga_rgmii", "rtl", "fpga_core.v")


def course_sources(core_id, by_id=None):
    """[(file name, text)] of a core of the course: its design and every design it uses."""
    if by_id is None:
        _, by_id = probmod.load_all()
    probs = export.closure(by_id, (core_id,))
    out = []
    for p in probs:
        out.append(("%s_%s.v" % (p.top or "x", p.id.replace("-", "_")), p.part("solution design")))
    return out


def reference_sources():
    """The KC705 RGMII example of verilog-ethernet and the library it uses, or None."""
    core = os.path.join(REF_EXAMPLE, *REF_CORE)
    if not os.path.isfile(core):
        return None
    out = [("fpga_core.v", open(core, encoding="utf-8", errors="replace").read())]
    for folder in (os.path.join(REF_EXAMPLE, "rtl"), os.path.join(REF_EXAMPLE, "lib", "axis", "rtl")):
        for name in sorted(os.listdir(folder)):
            if name.endswith(".v"):
                out.append((name, open(os.path.join(folder, name), encoding="utf-8", errors="replace").read()))
    return out


# ---- the plain reading ---------------------------------------------------------------------------
_MODULE = re.compile(r"\bmodule\s+(\w+)\s*(#\s*\((.*?)\)\s*)?\(", re.S)


def _strip(text):
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"//[^\n]*", " ", text)
    return re.sub(r'"(?:\\.|[^"\\])*"', lambda m: m.group(0).replace(" ", "\x01"), text)


def modules(sources):
    """{name: {"params": {name: default text}, "body": text}} of every module in the sources."""
    out = {}
    for _, text in sources:
        text = _strip(text)
        for m in _MODULE.finditer(text):
            name = m.group(1)
            end = text.find("endmodule", m.end())
            params = {}
            for pm in re.finditer(r"parameter\s+(?:\[[^\]]*\]\s*)?(?:integer\s+)?(\w+)\s*=\s*([^,;]+?)(?=,\s*parameter|,\s*\)|\)\s*$|;|,\s*$|,\s*/)",
                                  (m.group(3) or "") + ","):
                params[pm.group(1)] = pm.group(2).strip()
            body = text[m.end():end]
            for pm in re.finditer(r"\bparameter\s+(?:\[[^\]]*\]\s*)?(?:integer\s+)?(\w+)\s*=\s*([^;,]+)", body):
                params.setdefault(pm.group(1), pm.group(2).strip())
            # localparams, in the order they are written: generate conditions often use them
            local = [(lm.group(1), lm.group(2).strip()) for lm in
                     re.finditer(r"\blocalparam\s+(?:\[[^\]]*\]\s*)?(?:integer\s+)?(\w+)\s*=\s*([^;]+);", body)
                     if "," not in lm.group(2)]
            out[name] = {"params": params, "body": body, "local": local}
    return out


def _eval(expr, env):
    """A parameter expression of the kind the cores use, or None when it is beyond this reader."""
    e = expr.strip().replace("\x01", " ")
    e = re.sub(r"\b(\d+)'[sS]?[dD](\d+)", r"\2", e)
    e = re.sub(r"\b\d*'[sS]?[hH]([0-9a-fA-F_]+)", lambda m: str(int(m.group(1).replace("_", ""), 16)), e)
    e = re.sub(r"\b\d*'[sS]?[bB]([01_]+)", lambda m: str(int(m.group(1).replace("_", ""), 2)), e)
    e = e.replace("&&", " and ").replace("||", " or ").replace("!=", " __ne__ ").replace("!", " not ").replace(" __ne__ ", "!=")
    e = e.replace("$clog2", "clog2")
    t = re.match(r"^\s*\(?([^?:]+?)\)?\s*\?\s*([^?:]+?)\s*:\s*([^?:]+?)\s*$", e)
    if t:
        e = "((%s) if (%s) else (%s))" % (t.group(2), t.group(1), t.group(3))
    for name in sorted(env, key=len, reverse=True):
        val = env[name]
        e = re.sub(r"\b%s\b" % re.escape(name), repr(val) if isinstance(val, str) else str(val), e)
    if re.search(r"[A-Za-z_]\w*", re.sub(r"'[^']*'|\"[^\"]*\"|\b(and|or|not|if|else|clog2)\b", "", e)):
        return None
    try:
        return eval(e, {"__builtins__": {}}, {"clog2": _clog2})  # noqa: S307 - digits, quotes and operators only
    except Exception:
        return None


def _clog2(v):
    n, k = 0, 1
    while k < v:
        k <<= 1
        n += 1
    return n


def _value(text, env):
    v = _eval(text, env)
    if v is None:
        t = text.strip().replace("\x01", " ")
        if t.startswith('"') and t.endswith('"'):
            return t[1:-1]
        return t
    return v


_INST = re.compile(r"(?:^|;|\bend\b|\bbegin\b|\)\s*)\s*(\w+)\s*(#\s*\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\))?\s*(\w+)\s*\(", re.S)
_KEYWORDS = set("""module endmodule input output inout wire reg assign always if else begin end case endcase
for generate endgenerate genvar localparam parameter integer function endfunction task endtask initial
casez default posedge negedge or and not while repeat forever""".split())


def _blocks(body, env, mods):
    """The parts of a module body that are elaborated: generate if branches decided."""
    out = []
    pos = 0
    pat = re.compile(r"\bif\s*\((.*?)\)\s*begin(\s*:\s*\w+)?", re.S)
    while True:
        m = pat.search(body, pos)
        if not m:
            out.append(body[pos:])
            break
        # only an if outside always/initial blocks is a generate if: look for "generate" before
        before = body[:m.start()]
        opened = [g.start() for g in re.finditer(r"\bgenerate\b", before)]
        closed = [g.start() for g in re.finditer(r"\bendgenerate\b", before)]
        if not opened or (closed and closed[-1] > opened[-1]) or re.search(r"\balways\b[^;]*$", before[-200:]):
            out.append(body[pos:m.end()])
            pos = m.end()
            continue
        out.append(body[pos:m.start()])
        # the matching end of this begin, then an optional else
        depth, k = 1, m.end()
        tok = re.compile(r"\bbegin\b|\bend\b")
        while depth and k < len(body):
            t = tok.search(body, k)
            if not t:
                k = len(body)
                break
            depth += 1 if t.group(0) == "begin" else -1
            k = t.end()
        then_part = body[m.end():k - 3]
        rest = body[k:]
        else_part = ""
        em = re.match(r"\s*else\s+(if\b|begin(\s*:\s*\w+)?)", rest)
        consumed = 0
        if em:
            if em.group(1) == "if":
                # else if: treat the remaining chain as the else part, decided recursively
                chain_start = k + em.start(1)
                depth2, k2 = 0, chain_start
                # find the end of the chain: the next begin...end pairs
                m2 = pat.match(body, chain_start)
                else_part = None
                cond = _eval(m.group(1), env)
                if cond is None or cond:
                    out.append(then_part)
                    # skip the whole chain
                    pos = chain_start
                    # crude: skip to the endgenerate
                    eg = body.find("endgenerate", chain_start)
                    pos = eg if eg >= 0 else len(body)
                    continue
                pos = chain_start
                continue
            depth, k2 = 1, k + em.end()
            while depth and k2 < len(body):
                t = tok.search(body, k2)
                if not t:
                    k2 = len(body)
                    break
                depth += 1 if t.group(0) == "begin" else -1
                k2 = t.end()
            else_part = body[k + em.end():k2 - 3]
            consumed = k2 - k
        cond = _eval(m.group(1), env)
        out.append(then_part if (cond is None or cond) else else_part)
        pos = k + consumed
    return "".join(out)


def plain(sources, top, generics=None):
    """[{name (path with dots), module, parent}] from reading the sources."""
    mods = modules(sources)
    found = []

    def walk(mod, path, env):
        info = mods.get(mod)
        if info is None:
            return
        env = dict(env)
        for name, expr in info.get("local", []):
            v = _eval(expr, env)
            if v is not None:
                env[name] = v
        body = _blocks(info["body"], env, mods)
        # an instance may follow a generate keyword or a block's label: make each a statement end
        body = re.sub(r"\b(?:endgenerate|generate)\b|\bbegin\s*:\s*\w+|\bbegin\b|\bend\b", ";", body)
        for m in _INST.finditer(body):
            typ, params, inst = m.group(1), m.group(2), m.group(3)
            if typ in _KEYWORDS or inst in _KEYWORDS or typ not in mods:
                continue
            sub_env = {}
            for k, v in mods[typ]["params"].items():
                sub_env[k] = None
            given = {}
            if params:
                for pm in re.finditer(r"\.(\w+)\s*\(((?:[^()]|\([^()]*\))*)\)", params):
                    given[pm.group(1)] = _value(pm.group(2), env)
            for k, v in mods[typ]["params"].items():
                if k in given:
                    sub_env[k] = given[k]
            for k, v in mods[typ]["params"].items():
                if k not in given:
                    sub_env[k] = _value(v, {kk: vv for kk, vv in sub_env.items() if vv is not None})
            name = path + "." + inst if path else inst
            found.append({"name": name, "module": typ, "parent": path,
                          "params": {k: v for k, v in sub_env.items() if isinstance(v, (int, str))}})
            walk(typ, name, {k: v for k, v in sub_env.items() if v is not None})

    env = {k: _value(v, {}) for k, v in mods.get(top, {}).get("params", {}).items()}
    env.update(generics or {})
    walk(top, "", env)
    return found


# ---- Vivado's reading -----------------------------------------------------------------------------
def elaborate(sources, top, nets=(), generics=None, tools=None, cfg=None, timeout=1800):
    """Runs tools/hierarchy.tcl. Returns (data or None, log tail)."""
    tools = tools or simmod.find_tools()
    cfg = cfg or config.load()
    if not tools.get("vivado"):
        return None, "Vivado was not found (run setup)"
    work = simmod.make_run_dir("wiring_")
    try:
        lines = ["top " + top, "part " + cfg["part"], "out " + os.path.join(work, "out.json").replace("\\", "/")]
        for name, text in sources:
            path = os.path.join(work, name)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            lines.append("file " + path.replace("\\", "/"))
        for k, v in (generics or {}).items():
            lines.append("generic %s=%s" % (k, v))
        for n in nets:
            lines.append("net " + n)
        with open(os.path.join(work, "args.txt"), "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines) + "\n")
        tcl = os.path.join(config.TOOLS_DIR, "hierarchy.tcl").replace("\\", "/")
        res = simmod.run_cmd([tools["vivado"], "-mode", "batch", "-nojournal", "-nolog", "-source", tcl,
                              "-tclargs", os.path.join(work, "args.txt").replace("\\", "/")], work, timeout)
        out = os.path.join(work, "out.json")
        if not os.path.isfile(out):
            return None, res["out"][-3000:]
        with open(out, encoding="utf-8") as f:
            return json.load(f), res["out"][-1500:]
    finally:
        simmod.remove_dir(work)


# ---- what the page draws ----------------------------------------------------------------------------
DESIGNS = {
    "baseline": {"core": "02-fpga-core", "top": "fpga_core", "title": "Stage 10 core (store and forward), fpga_core"},
    "fast": {"core": "07-fast-echo", "top": "fast_udp_echo", "title": "Stage 11 core (cut-through), fast_udp_echo"},
    "reference": {"core": None, "top": "fpga_core",
                  "title": "verilog-ethernet's example, example/KC705/fpga_rgmii/rtl/fpga_core.v"},
}
# the modules that hold a whole frame before they pass its first byte on
FRAME_HOLDERS = ("udp_checksum_gen",)
FRAME_FIFOS = ("axis_fifo", "axis_async_fifo")


def ports(text, module):
    """[[direction, width, name]] of a module's ports, from its header."""
    t = _strip(text)
    m = re.search(r"\bmodule\s+%s\b" % re.escape(module), t)
    if not m:
        return []
    end = t.find(");", m.end())
    head = t[m.end():end]
    # the port list follows the parameter list, if any
    if re.match(r"\s*#", head):
        depth, k = 0, head.find("(")
        while k < len(head):
            depth += {"(": 1, ")": -1}.get(head[k], 0)
            k += 1
            if depth == 0:
                break
        head = head[k:]
    out = []
    for pm in re.finditer(r"\b(input|output|inout)\s+(?:wire\s+|reg\s+|logic\s+|signed\s+)*(\[[^\]]*\]\s*)?([\w\s,]+?)(?=,\s*(?:input|output|inout)\b|$)",
                          head.replace("\n", " ") + " "):
        width = (pm.group(2) or "").strip()
        for name in pm.group(3).replace(",", " ").split():
            out.append([pm.group(1), width, name])
    return out


def module_problems(by_id):
    """{module name: (problem id, number, title)}: the problem whose solution builds the module."""
    out = {}
    for p in sorted(by_id.values(), key=lambda q: q.number):
        for m in re.finditer(r"^\s*module\s+(\w+)", p.part("solution design") or "", re.M):
            if m.group(1) not in out or p.top == m.group(1):
                out[m.group(1)] = (p.id, p.number, p.title)
    return out


def norm(path):
    """A path with its generate blocks left out: the plain reader does not name them."""
    return ".".join(part.split(".")[-1] for part in path.split("/")) if "/" in path or path else path


def build(design, by_id=None, tools=None, cfg=None, log=print):
    """Elaborates one design and makes the page's data. Returns (data or None, message)."""
    import hashlib
    spec = DESIGNS[design]
    if by_id is None:
        _, by_id = probmod.load_all()
    if spec["core"]:
        sources = course_sources(spec["core"], by_id)
    else:
        sources = reference_sources()
        if sources is None:
            return None, "no reference clone under ref/verilog-ethernet: the reference's example is left out"
        sources = needed(sources, spec["top"])
    with open(os.path.join(config.STATIC_DIR, "data", "stack.json"), encoding="utf-8") as f:
        stack = json.load(f)
    section = stack if design == "baseline" else stack.get("fast", {}) if design == "fast" else {}
    links = section.get("links", [])
    wanted = sorted({link[k] for link in links for k in ("valid", "hdr_valid", "hdr_valid_n") if link.get(k)} |
                    {link["via"]["net"] for link in links if link.get("via")})
    alias = aliases(sources, spec["top"], wanted)
    nets = sorted({n.replace(".", "/") for n in wanted} | {a.replace(".", "/") for a in alias.values()})
    t0 = time.time()
    data, tail = elaborate(sources, spec["top"], nets=nets, tools=tools, cfg=cfg)
    if data is None:
        return None, "Vivado's elaboration of %s failed: %s" % (design, tail[-800:])
    log("%s: elaborated in %.0f s, %d instances" % (design, time.time() - t0, len(data["cells"])))
    texts = {}
    for name, text in sources:
        for m in re.finditer(r"^\s*module\s+(\w+)", _strip(text), re.M):
            texts.setdefault(m.group(1), (name, text))
    plain_list = plain(sources, spec["top"])
    plain_by = {p["name"]: p for p in plain_list}
    # Vivado's cells: dotted paths as a hierarchical reference names them (generate blocks kept)
    cells = []
    for c in data["cells"]:
        path = c["name"].replace("/", ".")
        parent = c["parent"].replace("/", ".") if c["parent"] and c["parent"] != spec["top"] else ""
        cells.append({"path": path, "module": c["module"], "parent": parent})
    viv = {}
    for c in cells:
        key = ".".join(p.split(".")[-1] for p in _levels(c["path"]))
        viv[key] = c
    differences = []
    for key in sorted(set(viv) - set(plain_by)):
        differences.append("Vivado has %s (%s); the plain reading does not" % (key, viv[key]["module"]))
    for key in sorted(set(plain_by) - set(viv)):
        differences.append("the plain reading has %s (%s); Vivado does not" % (key, plain_by[key]["module"]))
    for key in sorted(set(viv) & set(plain_by)):
        if viv[key]["module"] != plain_by[key]["module"]:
            differences.append("%s is %s to Vivado and %s to the plain reading" % (key, viv[key]["module"], plain_by[key]["module"]))
    mprob = module_problems(by_id)
    logic = {}
    for parent, n in data.get("logic", {}).items():
        p = parent.replace("/", ".")
        logic["" if p == spec["top"] else p] = n
    insts = []
    for c in cells:
        key = ".".join(p.split(".")[-1] for p in _levels(c["path"]))
        params = plain_by.get(key, {}).get("params", {})
        frame = c["module"] in FRAME_HOLDERS or (c["module"] in FRAME_FIFOS and params.get("FRAME_FIFO") in (1, "1"))
        insts.append({"path": c["path"], "module": c["module"], "parent": c["parent"], "logic": logic.get(c["path"], 0),
                      "frame": bool(frame)})
    mods = {}
    for c in cells + [{"module": spec["top"]}]:
        name = c["module"]
        if name in mods:
            continue
        fname, text = texts.get(name, ("", ""))
        prob = mprob.get(name)
        mods[name] = {"ports": ports(text, name),
                      "file": _ref_file(name) or ("" if design == "reference" else "none: a module of the course's own"),
                      "problem": {"id": prob[0], "number": prob[1], "title": prob[2]} if prob else None}
    # the links of the stack map against the nets: does each valid net reach both instances?
    inst_of = {m["id"]: [x.strip() for x in m.get("inst", "").split(",") if x.strip()] for m in section.get("modules", [])}
    def net_pins(name):
        """(found, pins) of a net, by its own name or, where Vivado named it after the port it
        drives, by that name."""
        net = data["nets"].get(name.replace(".", "/"), {"found": False, "pins": []})
        if not net.get("found") and name in alias:
            net = data["nets"].get(alias[name].replace(".", "/"), net)
        return bool(net.get("found")), sorted(p.replace("/", ".") for p in net.get("pins", []))

    link_out = []
    for link in links:
        found, pins = net_pins(link.get("valid", ""))
        entry = {"id": link["id"], "from": link["from"], "to": link["to"], "net": link.get("valid"), "found": found,
                 "pins": pins, "alias": alias.get(link.get("valid", ""))}
        if link.get("via"):
            vfound, vpins = net_pins(link["via"]["net"])
            entry["via"] = {"inst": link["via"]["inst"], "net": link["via"]["net"], "found": vfound, "pins": vpins}
        link_out.append(entry)
    for entry in link_out:
        entry["from_ok"], entry["to_ok"] = link_reaches(entry, inst_of)
    paths = {c["path"] for c in cells}
    stack_mods = []
    for m in section.get("modules", []):
        for ip in inst_of.get(m["id"], []):
            stack_mods.append({"module": m["id"], "inst": ip, "found": ip in paths})
    covered = [ip for m in section.get("modules", []) for ip in inst_of.get(m["id"], [])]

    def inside(path):
        return any(path == ip or path.startswith(ip + ".") for ip in covered)

    def holds(path):
        return any(ip.startswith(path + ".") for ip in covered)
    # an instance the stack map draws neither itself, nor inside a drawn box, nor through its parts
    left_out = sorted(c["path"] for c in cells if not inside(c["path"]) and not holds(c["path"]))
    wrappers = sorted(c["path"] for c in cells if not inside(c["path"]) and holds(c["path"]))
    digest = hashlib.sha256("\n".join(name + "\n" + text for name, text in sources).encode("utf-8")).hexdigest()[:16]
    version = simmod.version("xsim", tools or simmod.find_tools())   # the same Vivado release
    out = {"design": design, "title": spec["title"], "top": spec["top"], "generated": time.strftime("%Y-%m-%d %H:%M"),
           "vivado": version, "sources": digest, "instances": insts, "top_logic": logic.get("", 0), "modules": mods,
           "links": link_out, "stack_modules": stack_mods, "left_out": left_out, "wrappers": wrappers, "differences": differences,
           "plain_count": len(plain_list), "vivado_count": len(cells)}
    return out, "%s: %d instances (plain reading %d), %d differences" % (design, len(cells), len(plain_list), len(differences))


def needed(sources, top):
    """Only the files whose modules the top uses, at any depth: the reference's folders hold
    other designs too, some of which this Vivado will not read."""
    by_module = {}
    for name, text in sources:
        for m in re.finditer(r"^\s*module\s+(\w+)", _strip(text), re.M):
            by_module.setdefault(m.group(1), (name, text))
    mods = modules(sources)
    keep, todo = set(), [top]
    while todo:
        mod = todo.pop()
        if mod in keep or mod not in mods:
            continue
        keep.add(mod)
        body = re.sub(r"\b(?:endgenerate|generate)\b|\bbegin\s*:\s*\w+|\bbegin\b|\bend\b", ";", mods[mod]["body"])
        for m in _INST.finditer(body):
            if m.group(1) in mods and m.group(1) not in _KEYWORDS:
                todo.append(m.group(1))
    files = []
    for mod in sorted(keep):
        if by_module[mod] not in files:
            files.append(by_module[mod])
    return files


def aliases(sources, top, nets):
    """{net: other name} for a wire of the top that the top assigns straight to an output port
    (assign port = wire;): Vivado's netlist names that net after the port."""
    mods = modules(sources)
    body = mods.get(top, {}).get("body", "")
    out = {}
    for n in nets:
        if "." in n:
            continue
        m = re.search(r"\bassign\s+(\w+)\s*=\s*%s\s*;" % re.escape(n), body)
        if m:
            out[n] = m.group(1)
    return out


def _levels(path):
    """The levels of a dotted path where a level may carry its generate block: "a.gen_x.b" from
    Vivado's "a/gen_x.b" stays as levels ["a", "gen_x.b"]. Vivado's names are kept with "/" in
    the stored data's "vpath"; here a block label is recognised by its gen_ prefix or genblk."""
    parts = path.split(".")
    out = []
    for p in parts:
        if out and (out[-1].startswith("gen") or out[-1].startswith("genblk")) and not out[-1].endswith("_inst"):
            out[-1] = out[-1] + "." + p
        else:
            out.append(p)
    return out


def _ref_file(module):
    for folder in ("rtl", os.path.join("lib", "axis", "rtl")):
        if os.path.isfile(os.path.join(REF_EXAMPLE, folder, module + ".v")):
            return (folder + "/" + module + ".v").replace("\\", "/")
    return "example/KC705/fpga_rgmii/rtl/fpga_core.v" if module == "fpga_core" else ""


def sources_digest(design, by_id=None):
    """The digest of a design's sources as build() takes it, or None without them."""
    import hashlib
    spec = DESIGNS[design]
    sources = course_sources(spec["core"], by_id) if spec["core"] else reference_sources()
    if sources is None:
        return None
    return hashlib.sha256("\n".join(name + "\n" + text for name, text in sources).encode("utf-8")).hexdigest()[:16]


def check_current(design, by_id=None, stack=None):
    """The gate's check of stack.json against the stored hierarchy of one of our cores: the stored
    hierarchy is of the code as it is now, every module stack.json names is an instance in it, and
    every link is a net that reaches the instances of both its modules. Returns problems in words."""
    path = os.path.join(WIRING_DIR, design + ".json")
    if not os.path.isfile(path):
        return ["no static/data/wiring/%s.json: run python etherbits.py wiring" % design]
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    bad = []
    if data.get("sources") != sources_digest(design, by_id):
        bad.append("the %s core's code changed after its hierarchy was made: run python etherbits.py wiring" % design)
    if stack is None:
        with open(os.path.join(config.STATIC_DIR, "data", "stack.json"), encoding="utf-8") as f:
            stack = json.load(f)
    section = stack if design == "baseline" else stack.get("fast", {})
    paths = {c["path"] for c in data["instances"]}
    inst_of = {m["id"]: [x.strip() for x in m.get("inst", "").split(",") if x.strip()] for m in section.get("modules", [])}
    for m in section.get("modules", []):
        for ip in inst_of[m["id"]]:
            if ip not in paths:
                bad.append("stack.json (%s): module %s names instance %s, which the code does not have" % (design, m["id"], ip))
    nets = {link["net"]: link for link in data.get("links", [])}
    for link in section.get("links", []):
        known = nets.get(link.get("valid"))
        if known is None or (link.get("via") and (known.get("via") or {}).get("net") != link["via"]["net"]):
            bad.append("stack.json (%s): link %s's net %s is not in the stored hierarchy (a net the code does not have, "
                       "or the hierarchy is older than stack.json: run python etherbits.py wiring)" % (design, link["id"], link.get("valid")))
            continue
        if not known["found"]:
            bad.append("stack.json (%s): link %s names net %s, which the code does not have" % (design, link["id"], link.get("valid")))
            continue
        entry = dict(known, **{"from": link["from"], "to": link["to"]})
        if link.get("via"):
            entry["via"] = dict(known["via"], inst=link["via"]["inst"])
        elif "via" in entry:
            del entry["via"]
        ok = link_reaches(entry, inst_of)
        for side, good in zip(("from", "to"), ok):
            if good is False:
                bad.append("stack.json (%s): link %s does not reach module %s (its %s side)%s" % (
                    design, link["id"], link[side], side, " through the logic it names" if link.get("via") else ""))
    return bad


def link_reaches(entry, inst_of):
    """(from side good, to side good) of a link: its net reaches an instance of each module; a link
    that passes through logic written directly in a parent ("via") reaches the "to" module with its
    own net and the "from" module with the via net, and one cell written directly in that parent
    takes the via net in and drives the link's net."""
    def reaches(mod, pins):
        ips = inst_of.get(mod, [])
        return any(p.startswith(ip + ".") for ip in ips for p in pins) if ips else None
    pins = entry.get("pins", [])
    via = entry.get("via")
    if not via:
        return reaches(entry["from"], pins), reaches(entry["to"], pins)
    dots = via["inst"].count(".") + 2            # parent . cell . pin

    def cells(ps):
        return {p.rsplit(".", 1)[0] for p in ps if p.startswith(via["inst"] + ".") and p.count(".") == dots}
    joined = bool(via.get("found")) and bool(cells(pins) & cells(via.get("pins", [])))
    to_ok = reaches(entry["to"], pins)
    from_ok = reaches(entry["from"], via.get("pins", []))
    return (from_ok and joined) if from_ok is not None else None, to_ok


def check_stack(data):
    """Problems of stack.json against a design's stored hierarchy: a module whose instance the
    code does not have, a link whose net is not there or does not join the two instances."""
    bad = []
    for m in data.get("stack_modules", []):
        if not m["found"]:
            bad.append("stack.json: module %s names instance %s, which %s does not have" % (m["module"], m["inst"], data["top"]))
    for link in data.get("links", []):
        if not link["found"]:
            bad.append("stack.json: link %s names net %s, which %s does not have" % (link["id"], link["net"], data["top"]))
        else:
            for side in ("from", "to"):
                if link[side + "_ok"] is False:
                    bad.append("stack.json: link %s does not reach %s (%s)" % (link["id"], link[side], side))
    return bad


def main(design="all"):
    os.makedirs(WIRING_DIR, exist_ok=True)
    _, by_id = probmod.load_all()
    tools = simmod.find_tools()
    status = 0
    for d in (DESIGNS if design == "all" else [design]):
        data, msg = build(d, by_id, tools)
        print(msg)
        if data is None:
            if d != "reference":
                status = 1
            continue
        for line in data["differences"]:
            print("  difference: " + line)
        for line in check_stack(data):
            print("  " + line)
        with open(os.path.join(WIRING_DIR, d + ".json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, indent=1)
            f.write("\n")
        print("  written to static/data/wiring/%s.json" % d)
    return status
