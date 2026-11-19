"""Guard test: nothing under `src/ccpr/` refers to a `.ccpr` directory.

ccpr is installed as a Python package, not as a `.ccpr` submodule, so a
`.ccpr` path in code, a step document, recipe or brief would send an agent or a
reader to a directory that does not exist. `.ccpr-custom` and `.ccpr-state` are
real project directories and do not match.
"""

import re
from pathlib import Path

import ccpr

DOT_CCPR = re.compile(r"\.ccpr(?![-\w])")

# Files (relative to `src/ccpr/`) that may name `.ccpr`: the detection of the
# submodule installation's leftovers, which has to name them.
ALLOWLIST = frozenset({"install/legacy.py"})


def _scanned_files(root):
    for path in sorted(p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        yield path


def test_no_file_under_src_ccpr_names_a_dot_ccpr_directory():
    root = Path(ccpr.__file__).resolve().parent
    offenders = []

    for path in _scanned_files(root):
        relative = path.relative_to(root).as_posix()
        if relative in ALLOWLIST:
            continue
        raw = path.read_bytes()
        if b"\0" in raw:
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            offenders.append(f"{relative}: not valid UTF-8 and not binary, cannot be scanned")
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if DOT_CCPR.search(line):
                offenders.append(f"{relative}:{number}: {line.strip()}")

    assert not offenders, "`.ccpr` under src/ccpr/:\n" + "\n".join(offenders)
