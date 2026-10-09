"""ccpr engine package.

Not pip-installed when used as intended: ccpr ships as a git submodule
at .ccpr/ inside a host project, and bin/ccpr adds scripts/ to sys.path
itself before importing this package.
"""

__version__ = "0.1.0"
