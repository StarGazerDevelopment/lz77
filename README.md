# lz77

Zero-dependency **LZ77 sliding-window compressor** (Python 3.8+ stdlib only):
encode a byte stream into (offset, length, next-char) triples, decode back
to the original bytes, with configurable window and lookahead sizes, a
greedy longest-match search, and a simple framed file format (header + triples)
readable by the CLI.

## Usage

```bash
python -m lz77 compress input.bin -o output.lz77
python -m lz77 decompress output.lz77 -o restored.bin
python -m lz77 roundtrip input.bin
echo "abcabcabc" | python -m lz77 compress - -o out.lz77
```

```python
from lz77 import compress, decompress

data = b"abcabcabcabc"
encoded = compress(data, window_size=1024, lookahead=16)  # list of (off, ln, ch)
blob = compress_to_bytes(data)
restored = decompress_from_bytes(blob)
assert restored == data
```

## Algorithm

- **Compression**: at each position `i`, search the sliding window
  `[max(0, i-window_size) .. i-1]` for the longest prefix of `data[i:]`
  that also occurs in the window. Emit a triple `(offset, length, next_char)`
  where `offset` is the distance back to the match start (0 if no match),
  `length` is the match length (capped at `lookahead` and at the remaining
  input), and `next_char` is the byte following the match (or 0 / EOF
  marker). Advance `i` by `length + 1`.
- **Decompression**: maintain an output buffer; for each triple, copy
  `length` bytes from `output[-offset:]` (handling overlapping runs, e.g.
  `aaaa` → offset 1, length 3) then append `next_char` (unless EOF).
- **Framed format**: 4-byte magic `LZ77`, 4-byte original length (big-endian),
  then triples as `(offset: 2 bytes, length: 1 byte, next: 1 byte)`. Files
  are at most 2^32-1 bytes of input (limitation, documented).
- `min_match` (default 3): matches shorter than this are emitted as
  literals (offset 0, length 0, next char).

## Honest scope

- Not a production compressor: no Huffman coding of the triples, no
  optimal parsing, no checksums, no streaming. Compression ratios are modest
  (typically 2-4x on repetitive text, ~1x on random data).
- Greedy longest-match can be suboptimal (lazy matching not implemented).
- Window/lookahead sizes are bounded by the frame format (offset ≤ 65535,
  length ≤ 255); larger windows require a different format.
- No handling of binary data with NUL specially — the frame uses length
  prefixes so NUL bytes are fine.
- Decompression trusts the frame; a corrupt frame can produce arbitrary
  output or raise `LZ77Error`.

## Tests

```bash
python -m unittest discover -s tests -v
```

Tests cover empty input, single byte, all-same runs (overlapping copy),
repetitive and random data round-trips, exact triple output for a known
string, frame magic/length validation, corrupt-frame errors, window-size
effects, min_match behaviour, CLI compress/decompress/roundtrip, and
`--json` metadata.

## License

MIT
