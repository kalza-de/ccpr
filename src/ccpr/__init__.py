"""ccpr engine package.

Not pip-installed when used as intended: ccpr ships as a git submodule
at .ccpr/ inside a host project, and bin/ccpr adds scripts/ to sys.path
itself before importing this package.
"""

import importlib.metadata


def _installed_version():
    try:
        return importlib.metadata.version("ccpr")
    except importlib.metadata.PackageNotFoundError:
        return "0+unknown"


__version__ = _installed_version()
