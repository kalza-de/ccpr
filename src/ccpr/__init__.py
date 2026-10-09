"""ccpr engine package."""

import importlib.metadata


def _installed_version():
    try:
        return importlib.metadata.version("ccpr")
    except importlib.metadata.PackageNotFoundError:
        return "0+unknown"


__version__ = _installed_version()
