"""Shared pytest fixtures/setup.

ccpr is deliberately not pip-installed (the submodule consumer never
installs it either) so tests import the package the same way bin/ccpr
does: by adding scripts/ to sys.path.
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
