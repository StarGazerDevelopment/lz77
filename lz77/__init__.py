"""Zero-dependency LZ77 compressor (stdlib only)."""
from .lz77 import (  # noqa: F401
    LZ77Error,
    compress,
    compress_to_bytes,
    decompress,
    decompress_from_bytes,
)

__version__ = "1.0.0"
