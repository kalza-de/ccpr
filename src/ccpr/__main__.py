"""`python -m ccpr`: the same entry point as the `ccpr` console script."""

import sys

from ccpr.cli import main

if __name__ == "__main__":
    sys.exit(main())
