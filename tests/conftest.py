"""Shared pytest fixtures/setup.

ccpr is deliberately not pip-installed (the submodule consumer never
installs it either) so tests import the package the same way bin/ccpr
does: by adding lib/ to sys.path.
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
LIB_DIR = REPO_ROOT / "lib"

if str(LIB_DIR) not in sys.path:
    sys.path.insert(0, str(LIB_DIR))
