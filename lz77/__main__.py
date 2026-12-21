"""Entry point for ``python -m lz77``."""
import sys

from .lz77 import main

if __name__ == "__main__":
    sys.exit(main() or 0)
