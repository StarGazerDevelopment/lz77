"""LZ77 sliding-window compression."""
from __future__ import annotations

import argparse
import json
import struct
import sys

MAGIC = b"LZ77"
MAX_OFFSET = 65535
MAX_LENGTH = 255


class LZ77Error(ValueError):
    pass


def compress(data, window_size=4096, lookahead=16, min_match=3):
    """Return a list of (offset, length, next_byte) triples."""
    if not isinstance(data, (bytes, bytearray)):
        try:
            data = data.encode("latin-1")
        except (AttributeError, UnicodeEncodeError):
            raise LZ77Error("data must be bytes-like")
    data = bytes(data)
    if window_size < 1 or window_size > MAX_OFFSET:
        raise LZ77Error(f"window_size must be in [1, {MAX_OFFSET}]")
    if lookahead < 1 or lookahead > MAX_LENGTH:
        raise LZ77Error(f"lookahead must be in [1, {MAX_LENGTH}]")
    if min_match < 1:
        raise LZ77Error("min_match must be >= 1")
    n = len(data)
    out = []
    i = 0
    while i < n:
        start = max(0, i - window_size)
        best_off = 0
        best_len = 0
        # search window for longest match
        for j in range(start, i):
            length = 0
            while (length < lookahead and i + length < n and
                   data[j + length] == data[i + length]):
                length += 1
                if j + length >= i:  # prevent reading beyond window into lookahead
                    # allow overlapping matches up to lookahead but not beyond i+lookahead
                    pass
            # cap: match cannot extend past end; also ensure j+length <= i+length (overlap ok)
            if length > best_len:
                best_len = length
                best_off = i - j
        if best_len < min_match:
            best_off = 0
            best_len = 0
        # determine next char
        next_pos = i + best_len
        if next_pos < n:
            nxt = data[next_pos]
        else:
            nxt = -1  # EOF marker (not a real byte)
        out.append((best_off, best_len, nxt))
        i += best_len + 1
    if not out:
        out.append((0, 0, -1))
    return out


def decompress(triples):
    """Decode a list of triples back to bytes."""
    out = bytearray()
    for triple in triples:
        if not (isinstance(triple, (tuple, list)) and len(triple) == 3):
            raise LZ77Error("each triple must be (offset, length, next_byte)")
        off, ln, nxt = triple
        if off < 0 or off > MAX_OFFSET:
            raise LZ77Error(f"offset out of range: {off}")
        if ln < 0 or ln > MAX_LENGTH:
            raise LZ77Error(f"length out of range: {ln}")
        if nxt < -1 or nxt > 255:
            raise LZ77Error(f"next byte out of range: {nxt}")
        if off != 0:
            if off > len(out):
                raise LZ77Error("offset beyond output buffer")
            for _ in range(ln):
                out.append(out[-off])
        if nxt != -1:
            out.append(nxt)
    return bytes(out)


def compress_to_bytes(data, window_size=4096, lookahead=16, min_match=3):
    triples = compress(data, window_size=window_size, lookahead=lookahead,
                       min_match=min_match)
    # frame: magic(4) + orig_len(4) + triples
    n = len(data) if isinstance(data, (bytes, bytearray)) else len(data.encode("latin-1"))
    blob = bytearray(MAGIC)
    blob += struct.pack(">I", n)
    for off, ln, nxt in triples:
        if off > MAX_OFFSET or ln > MAX_LENGTH or nxt < -1 or nxt > 255:
            raise LZ77Error("triple exceeds frame limits")
        blob += struct.pack(">HBB", off, ln, nxt if nxt != -1 else 0)
    return bytes(blob)


def decompress_from_bytes(blob):
    if not isinstance(blob, (bytes, bytearray)):
        raise LZ77Error("blob must be bytes")
    blob = bytes(blob)
    if len(blob) < 8:
        raise LZ77Error("truncated frame")
    if blob[:4] != MAGIC:
        raise LZ77Error("bad magic: not an LZ77 frame")
    (orig_len,) = struct.unpack(">I", blob[4:8])
    body = blob[8:]
    if len(body) % 4 != 0:
        raise LZ77Error("corrupt frame: bad triple alignment")
    triples = []
    for i in range(0, len(body), 4):
        off, ln, nxt = struct.unpack(">HBB", body[i:i + 4])
        triples.append((off, ln, nxt))
    raw = decompress(triples)
    # trim to original length (handles trailing EOF marker)
    if len(raw) > orig_len:
        raw = raw[:orig_len]
    if len(raw) < orig_len:
        raise LZ77Error("decompressed data shorter than original length")
    return raw


def cli_compress_stdin(window_size, lookahead, min_match):
    data = sys.stdin.buffer.read()
    return compress_to_bytes(data, window_size=window_size, lookahead=lookahead,
                            min_match=min_match)


# ---- CLI ----


def build_parser():
    parser = argparse.ArgumentParser(prog="lz77", description="LZ77 compressor.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("compress", help="Compress a file")
    p.add_argument("input", help="'-' for stdin")
    p.add_argument("-o", "--output", required=True)
    p.add_argument("--window", type=int, default=4096)
    p.add_argument("--lookahead", type=int, default=16)
    p.add_argument("--min-match", type=int, default=3)
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("decompress", help="Decompress a file")
    p.add_argument("input")
    p.add_argument("-o", "--output", required=True)

    p = sub.add_parser("roundtrip", help="Compress then decompress and verify")
    p.add_argument("input")
    p.add_argument("--window", type=int, default=4096)
    p.add_argument("--lookahead", type=int, default=16)
    p.add_argument("--json", action="store_true")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.command == "compress":
            if args.input == "-":
                data = sys.stdin.buffer.read()
            else:
                with open(args.input, "rb") as fh:
                    data = fh.read()
            blob = compress_to_bytes(data, window_size=args.window,
                                    lookahead=args.lookahead, min_match=args.min_match)
            with open(args.output, "wb") as fh:
                fh.write(blob)
            report = {"input_size": len(data), "output_size": len(blob),
                      "ratio": round(len(data) / max(1, len(blob)), 3)}
            if args.json:
                print(json.dumps(report))
            else:
                print(f"compressed {len(data)} -> {len(blob)} bytes "
                      f"(ratio {report['ratio']})")
            return 0
        if args.command == "decompress":
            with open(args.input, "rb") as fh:
                blob = fh.read()
            data = decompress_from_bytes(blob)
            with open(args.output, "wb") as fh:
                fh.write(data)
            print(f"decompressed {len(blob)} -> {len(data)} bytes")
            return 0
        if args.command == "roundtrip":
            if args.input == "-":
                data = sys.stdin.buffer.read()
            else:
                with open(args.input, "rb") as fh:
                    data = fh.read()
            blob = compress_to_bytes(data, window_size=args.window,
                                    lookahead=args.lookahead)
            restored = decompress_from_bytes(blob)
            ok = restored == data
            report = {"size": len(data), "compressed": len(blob),
                      "ratio": round(len(data) / max(1, len(blob)), 3),
                      "roundtrip_ok": ok}
            if args.json:
                print(json.dumps(report))
            else:
                print(f"size={len(data)} compressed={len(blob)} "
                      f"ratio={report['ratio']} roundtrip_ok={ok}")
            if not ok:
                return 1
            return 0
    except (LZ77Error, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    import sys as _sys
    _sys.exit(main())
