import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from lz77 import LZ77Error, compress, compress_to_bytes, decompress, decompress_from_bytes
from lz77.lz77 import main


class TestRoundTrip(unittest.TestCase):
    def check(self, data, **kw):
        enc = compress(data, **kw)
        dec = decompress(enc)
        self.assertEqual(dec, data, msg=f"len={len(data)}")
        blob = compress_to_bytes(data, **kw)
        self.assertEqual(decompress_from_bytes(blob), data)

    def test_empty(self):
        self.check(b"")

    def test_single(self):
        self.check(b"a")
        self.check(b"\x00")

    def test_repetitive(self):
        self.check(b"abcabcabcabc" * 5)
        self.check(b"a" * 1000)
        self.check(b"aaaa" * 250)

    def test_overlapping_run(self):
        # run of identical bytes must copy from sliding output
        data = b"a" * 50
        enc = compress(data)
        # first triple should be literal 'a', then a run
        self.assertEqual(decompress(enc), data)
        self.check(data)

    def test_random(self):
        import random
        rng = random.Random(42)
        for size in (0, 1, 2, 10, 100, 500):
            data = bytes(rng.randrange(256) for _ in range(size))
            self.check(data)

    def test_binary(self):
        data = bytes(range(256)) * 4
        self.check(data)

    def test_known_triples(self):
        enc = compress(b"abcabc", window_size=10, lookahead=10, min_match=3)
        # first abc literal, then match
        self.assertEqual(enc[0], (0, 0, ord("a")))
        # decompress matches
        self.assertEqual(decompress(enc), b"abcabc")

    def test_window_effect(self):
        data = b"X" + b"a" * 100 + b"Y" + b"a" * 100
        # small window still round-trips
        self.check(data, window_size=10)

    def test_min_match(self):
        data = b"abcabc"
        enc1 = compress(data, min_match=2)
        enc2 = compress(data, min_match=10)
        self.assertEqual(decompress(enc1), data)
        self.assertEqual(decompress(enc2), data)

    def test_validation(self):
        with self.assertRaises(LZ77Error):
            compress(b"abc", window_size=0)
        with self.assertRaises(LZ77Error):
            compress(b"abc", window_size=70000)
        with self.assertRaises(LZ77Error):
            compress(b"abc", lookahead=0)
        with self.assertRaises(LZ77Error):
            compress(b"abc", min_match=0)
        with self.assertRaises(LZ77Error):
            decompress([(1, 1, 0)])  # offset beyond buffer
        with self.assertRaises(LZ77Error):
            decompress([(0, 0, 300)])  # byte out of range
        with self.assertRaises(LZ77Error):
            decompress("not triples")

    def test_frame_errors(self):
        with self.assertRaises(LZ77Error):
            decompress_from_bytes(b"")
        with self.assertRaises(LZ77Error):
            decompress_from_bytes(b"NOPE" + b"\x00" * 4)
        # corrupt alignment
        blob = compress_to_bytes(b"abc")
        with self.assertRaises(LZ77Error):
            decompress_from_bytes(blob[:-1])
        # truncated
        with self.assertRaises(LZ77Error):
            decompress_from_bytes(blob[:4])


class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, argv, stdin=None):
        out, err = io.StringIO(), io.StringIO()
        old = None
        import sys
        if stdin is not None:
            old = sys.stdin
            from io import BytesIO
            sys.stdin = type("S", (), {"buffer": BytesIO(stdin)})()
        try:
            with redirect_stdout(out), redirect_stderr(err):
                rc = main(argv)
        finally:
            if old is not None:
                sys.stdin = old
        return rc, out.getvalue(), err.getvalue()

    def test_compress_decompress_roundtrip(self):
        data = b"the quick brown fox jumps over the lazy dog " * 20
        inp = os.path.join(self.dir, "in.bin")
        outp = os.path.join(self.dir, "out.lz77")
        rest = os.path.join(self.dir, "rest.bin")
        with open(inp, "wb") as fh:
            fh.write(data)
        rc, out, _ = self.run_cli(["compress", inp, "-o", outp, "--json"])
        self.assertEqual(rc, 0)
        self.assertTrue(os.path.isfile(outp))
        rc, out, _ = self.run_cli(["decompress", outp, "-o", rest])
        self.assertEqual(rc, 0)
        with open(rest, "rb") as fh:
            self.assertEqual(fh.read(), data)
        rc, out, _ = self.run_cli(["roundtrip", inp, "--json"])
        self.assertEqual(rc, 0)
        self.assertTrue(json.loads(out)["roundtrip_ok"])

    def test_stdin(self):
        data = b"hello hello hello"
        outp = os.path.join(self.dir, "out.lz77")
        rc, out, _ = self.run_cli(["compress", "-", "-o", outp], stdin=data)
        self.assertEqual(rc, 0)
        rc, out, _ = self.run_cli(["roundtrip", "-", "--json"], stdin=data)
        self.assertEqual(rc, 0)
        self.assertTrue(json.loads(out)["roundtrip_ok"])

    def test_errors(self):
        with redirect_stderr(io.StringIO()):
            self.assertEqual(self.run_cli(["compress", os.path.join(self.dir, "missing.bin"),
                                           "-o", os.path.join(self.dir, "x")])[0], 2)
            self.assertEqual(self.run_cli(["decompress", os.path.join(self.dir, "missing.lz77"),
                                           "-o", os.path.join(self.dir, "x")])[0], 2)


if __name__ == "__main__":
    unittest.main()
