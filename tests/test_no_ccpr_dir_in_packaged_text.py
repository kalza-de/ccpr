"""Guard test: the packaged text never refers to a `.ccpr` directory.

ccpr is installed as a Python package, not as a `.ccpr` submodule, so a
`.ccpr` path in a step document, recipe or brief would send an agent to a
directory that does not exist. `.ccpr-local` and `.ccpr-state` are real
project directories and do not match.
"""

import re

from ccpr.paths import data_root

DOT_CCPR = re.compile(r"\.ccpr(?![-\w])")

# Files (relative to the data root) that may name `.ccpr`. Empty on purpose.
ALLOWLIST = frozenset()


def test_no_packaged_data_file_names_a_dot_ccpr_directory():
    root = data_root()
    offenders = []

    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        relative = path.relative_to(root).as_posix()
        if relative in ALLOWLIST:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if DOT_CCPR.search(line):
                offenders.append(f"{relative}:{number}: {line.strip()}")

    assert not offenders, "`.ccpr` in packaged text:\n" + "\n".join(offenders)
