#!/bin/sh
# Starts EtherBits: run `sh run.sh` (or ./run.sh) in a terminal, or double-click the desktop entry
# that setup writes (workspace/etherbits.desktop; the README says how). Arguments are passed on,
# for example:   sh run.sh doctor     sh run.sh setup --vivado /tools/Xilinx/2025.1/Vivado
# On a machine's first start the site runs setup, which finds Vivado and Icarus Verilog and writes
# what it found under workspace/. This file names no folder of any one machine.
cd "$(dirname "$0")" || exit 1

hold() {
    printf '\nThis window stays open so that you can read the lines above. Press Enter to close it.\n'
    if [ -r /dev/tty ] && read -r _ < /dev/tty 2>/dev/null; then :; else read -r _; fi
}

EB_PY=""
EB_OLD=""
# try_py PROGRAM: keeps it in EB_PY when it runs and is Python 3.8 or newer; the first one that
# runs but is older, in EB_OLD
try_py() {
    [ -n "$1" ] || return 1
    case "$1" in
        */*) [ -x "$1" ] || return 1 ;;
        *) command -v "$1" >/dev/null 2>&1 || return 1 ;;
    esac
    "$1" -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 3)" >/dev/null 2>&1
    rc=$?
    if [ "$rc" -eq 0 ]; then
        EB_PY="$1"
        return 0
    fi
    if [ "$rc" -eq 3 ] && [ -z "$EB_OLD" ]; then
        EB_OLD="$1"
    fi
    return 1
}

# The Python to use: the one setup recorded, else python3 or python on PATH, else the usual
# Anaconda, Miniconda and Miniforge folders.
if [ -r workspace/launcher-python.txt ]; then
    rec=""
    IFS= read -r rec < workspace/launcher-python.txt || true
    try_py "$rec"
fi
[ -n "$EB_PY" ] || try_py python3
[ -n "$EB_PY" ] || try_py python
for d in "$HOME/anaconda3" "$HOME/miniconda3" "$HOME/miniforge3" "$HOME/mambaforge" \
         /opt/anaconda3 /opt/miniconda3 /opt/conda; do
    [ -n "$EB_PY" ] && break
    try_py "$d/bin/python3"
done

if [ -z "$EB_PY" ]; then
    if [ -n "$EB_OLD" ]; then
        v=$("$EB_OLD" -c "import sys; print(sys.version.split()[0])" 2>/dev/null)
        echo "Python $v was found ($EB_OLD), but EtherBits needs Python 3.8 or newer. Install a newer Python (for example: sudo apt install python3), then start EtherBits again."
    else
        echo "Python was not found. Install Python 3.8 or newer (for example: sudo apt install python3), then start EtherBits again."
    fi
    hold
    exit 1
fi

# A Python of a conda installation: its bin folder first on PATH, as an activated terminal has
# it, for this process only and without calling conda.
exe=$("$EB_PY" -c "import sys; print(sys.executable)" 2>/dev/null)
prefix=$(dirname "$(dirname "$exe")")
if [ -n "$exe" ] && [ -d "$prefix/conda-meta" ]; then
    PATH="$prefix/bin:$PATH"
    CONDA_PREFIX="$prefix"
    CONDA_SHLVL=1
    CONDA_DEFAULT_ENV=base
    case "$(basename "$(dirname "$prefix")")" in
        envs) CONDA_DEFAULT_ENV=$(basename "$prefix") ;;
    esac
    export PATH CONDA_PREFIX CONDA_SHLVL CONDA_DEFAULT_ENV
fi
[ -n "$exe" ] && [ -x "$exe" ] && EB_PY="$exe"

"$EB_PY" etherbits.py --launcher "$@"
rc=$?
if [ "$rc" -ne 0 ]; then
    hold
fi
exit "$rc"
