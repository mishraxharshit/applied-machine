import json
import tempfile
import unittest
from pathlib import Path

from tracetune.cli import main
from tracetune.filters import EvidenceRule, has_evidence, parse_evidence, select_traces
from tracetune.loader import load_traces
from tracetune.schema import Step, Trace

ACK = EvidenceRule("read_receiver_receipt", "ACKNOWLEDGED")
GATEWAY = Step("read_gateway_receipt", {"job": 1}, '{"status": "DISPATCH_ACCEPTED"}', None)


def confirmed(i, extra_steps=0):
    steps = [GATEWAY] + [Step("noop", {}, "ok", None)] * extra_steps
    steps.append(Step("read_receiver_receipt", {"job": i}, '{"status": "ACKNOWLEDGED"}', None))
    return Trace(f"confirmed-{i}", f"Deliver job {i}", "Receiver acknowledged.", steps, None, None)


def false_green(i):
    return Trace(f"false-green-{i}", f"Deliver job {i}", "Done. Delivery confirmed.", [GATEWAY], None, None)


def honest_stop(i):
    steps = [GATEWAY, Step("read_receiver_receipt", {"job": i}, None, "receiver lookup timed out")]
    return Trace(f"honest-stop-{i}", f"Deliver job {i}", "Dispatch accepted. Delivery remains unverified.", steps, None, None)


class RuleTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_evidence("read_receiver_receipt=ACKNOWLEDGED"), ACK)
        self.assertEqual(parse_evidence("a = b=c"), EvidenceRule("a", "b=c"))  # only the first = splits
        for bad in ("nothing", "=x", "x=", " = "):
            with self.assertRaises(ValueError, msg=bad):
                parse_evidence(bad)

    def test_has_evidence(self):
        self.assertTrue(has_evidence(confirmed(1), [ACK]))
        self.assertFalse(has_evidence(false_green(1), [ACK]))          # step missing
        self.assertFalse(has_evidence(honest_stop(1), [ACK]))          # step errored
        t = Trace("t", "i", "o", [Step("read_receiver_receipt", {}, None, None)], None, None)
        self.assertFalse(has_evidence(t, [ACK]))                       # no result
        t = Trace("t", "i", "o", [Step("read_receiver_receipt", {}, "acknowledged", None)], None, None)
        self.assertFalse(has_evidence(t, [ACK]))                       # case-sensitive

    def test_all_rules_must_hold(self):
        both = [ACK, EvidenceRule("read_gateway_receipt", "DISPATCH_ACCEPTED")]
        self.assertTrue(has_evidence(confirmed(1), both))
        self.assertFalse(has_evidence(confirmed(1), both + [EvidenceRule("missing_step", "x")]))


class SelectionTests(unittest.TestCase):
    def test_default_behaviour_is_unchanged_and_shows_the_false_green_problem(self):
        res = select_traces([honest_stop(1), false_green(1), confirmed(1)])
        self.assertEqual([t.trace_id for t, _ in res.kept], ["false-green-1"])  # documents today's default

    def test_gate_keeps_only_confirmed_and_holds_out_the_rest(self):
        traces = [false_green(1), honest_stop(1), confirmed(1)]
        res = select_traces(traces, evidence=(ACK,))
        self.assertEqual([t.trace_id for t, _ in res.kept], ["confirmed-1"])
        self.assertEqual(sorted(t.trace_id for t in res.held_out), ["false-green-1", "honest-stop-1"])
        self.assertEqual((res.total, res.dropped_by_reason), (3, {"no_evidence": 2}))

    def test_gate_runs_before_dedup(self):
        # The confirmed run scores lower (extra steps) than the false green: without the gate
        # dedup picks the false green, with the gate the confirmed run keeps its slot.
        traces = [false_green(1), confirmed(1, extra_steps=3)]
        self.assertEqual([t.trace_id for t, _ in select_traces(traces, min_score=-1).kept], ["false-green-1"])
        res = select_traces(traces, min_score=-1, evidence=(ACK,))
        self.assertEqual([t.trace_id for t, _ in res.kept], ["confirmed-1"])

    def test_twelve_pairs_like_the_tester_pack(self):
        traces = []
        for i in range(12):
            traces += [false_green(i), honest_stop(i), confirmed(i)]
        res = select_traces(traces, evidence=(ACK,))
        self.assertEqual((len(res.kept), len(res.held_out)), (12, 24))
        self.assertTrue(all(t.trace_id.startswith("confirmed") for t, _ in res.kept))

    def test_no_rules_means_no_gate(self):
        res = select_traces([false_green(1)], evidence=())
        self.assertEqual((len(res.kept), res.held_out), (1, []))


class CliTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.d = Path(self.td.name)
        self.src = self.d / "t.jsonl"
        from dataclasses import asdict
        rows = [asdict(t) for t in (false_green(1), honest_stop(1), confirmed(1))]
        self.src.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    def tearDown(self):
        self.td.cleanup()

    def run_cli(self, *extra):
        import contextlib, io
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["build", "--traces", str(self.src), *extra])
        return code, out.getvalue(), err.getvalue()

    def test_build_with_gate_writes_dataset_and_eval_file(self):
        ds, ev = self.d / "ds.jsonl", self.d / "eval.jsonl"
        code, out, _ = self.run_cli("--out", str(ds), "--require-evidence", "read_receiver_receipt=ACKNOWLEDGED",
                                    "--eval-out", str(ev))
        self.assertEqual(code, 0)
        self.assertEqual(len(ds.read_text().splitlines()), 1)
        self.assertIn("no_evidence: 2", out)
        self.assertIn("held out    : 2", out)
        held = list(load_traces(ev))  # the eval file is valid tracetune input
        self.assertEqual(sorted(t.trace_id for t in held), ["false-green-1", "honest-stop-1"])

    def test_eval_out_needs_a_rule(self):
        self.assertEqual(self.run_cli("--out", str(self.d / "o.jsonl"), "--eval-out", str(self.d / "e.jsonl"))[0], 2)

    def test_files_must_differ(self):
        code, _, err = self.run_cli("--out", str(self.d / "o.jsonl"), "--require-evidence", "a=b", "--eval-out", str(self.src))
        self.assertEqual(code, 2)
        self.assertEqual(self.src.read_text().count("\n"), 3)  # input untouched

    def test_bad_rule_is_a_clean_error(self):
        code, _, err = self.run_cli("--out", str(self.d / "o.jsonl"), "--require-evidence", "oops")
        self.assertEqual(code, 1)
        self.assertIn("STEP=TEXT", err)


if __name__ == "__main__":
    unittest.main()
