"""Enable ``python -m packages`` execution from a source checkout (no install needed)."""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
