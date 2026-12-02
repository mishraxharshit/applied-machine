import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tracetune import cli

HERE = Path(__file__).resolve().parent
SAMPLE = HERE.parent / "examples" / "sample_traces.jsonl"
SRC = HERE.parent / "src"


class BrokenPipeTests(unittest.TestCase):
    def test_broken_pipe_is_swallowed_in_process(self):
        with mock.patch.object(cli, "_main", side_effect=BrokenPipeError):
            self.assertEqual(cli.main(["--version"]), 0)

    def test_closed_reader_leaves_no_traceback_and_exits_cleanly(self):
        # Deterministic: the read end of the pipe is closed before the program starts, so any
        # output it flushes (during the run, or at exit) hits a broken pipe. No timing involved.
        env = dict(os.environ, PYTHONPATH=str(SRC))
        env.pop("PYTHONUNBUFFERED", None)  # buffered output is what real pipes use; some machines hide it
        with tempfile.TemporaryDirectory() as d:
            cases = {
                "build": ["build", "--traces", str(SAMPLE), "--out", str(Path(d) / "o.jsonl")],
                "scrub --check": ["scrub", str(SAMPLE), "--check"],
                "--version": ["--version"],  # argparse exits via SystemExit: a different code path
            }
            for name, args in cases.items():
                with self.subTest(command=name):
                    r, w = os.pipe()
                    os.close(r)
                    try:
                        p = subprocess.run([sys.executable, "-m", "tracetune.cli", *args],
                                           stdout=w, stderr=subprocess.PIPE, text=True, env=env)
                    finally:
                        os.close(w)
                    self.assertNotIn("Traceback", p.stderr)
                    self.assertNotIn("BrokenPipeError", p.stderr)
                    self.assertEqual(p.returncode, 0, p.stderr)


if __name__ == "__main__":
    unittest.main()