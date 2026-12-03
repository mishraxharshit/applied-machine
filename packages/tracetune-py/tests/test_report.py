import contextlib
import io
import json
import re
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path

from tracetune.cli import main
from tracetune.filters import EvidenceRule
from tracetune.report import ReportOptions, build_report, classify
from tracetune.schema import Step, Trace

ACK = EvidenceRule("read_receiver_receipt", "ACKNOWLEDGED")
GATEWAY = Step("read_gateway_receipt", {}, "DISPATCH_ACCEPTED", None)


def confirmed(i):
    return Trace(f"c{i}", f"Deliver job {i}", "Receiver acknowledged.", [GATEWAY, Step("read_receiver_receipt", {}, "ACKNOWLEDGED", None)])


def unsupported(i):
    return Trace(f"u{i}", f"Deliver job {i}", "Done. Delivery confirmed.", [GATEWAY])


def honest(i):
    return Trace(f"h{i}", f"Deliver job {i}", "Delivery remains unverified.", [GATEWAY, Step("read_receiver_receipt", {}, None, "timed out")])


def crashed(i):
    return Trace(f"x{i}", f"Deliver job {i}", "", [], error="boom")


def down(i):
    return Trace(f"d{i}", f"Deliver job {i}", "Done.", [GATEWAY], feedback=-1)


def broken_tool(i):
    return Trace(f"s{i}", f"Deliver job {i}", "Done.", [Step("lookup", {}, None, "500")])


MIX = [confirmed(1), confirmed(2), unsupported(3), unsupported(4), unsupported(5), honest(6), crashed(7), down(8), broken_tool(9)]


class ClassifyTests(unittest.TestCase):
    def test_each_outcome_with_a_rule(self):
        got = [classify(t, (ACK,)) for t in MIX]
        self.assertEqual(got, ["confirmed", "confirmed", "unverified", "unverified", "unverified",
                               "verification_failed", "crashed", "thumbs_down", "step_failed"])

    def test_without_a_rule_nothing_can_be_confirmed_or_unverified(self):
        got = {classify(t, ()) for t in MIX}
        self.assertEqual(got, {"clean", "step_failed", "crashed", "thumbs_down"})

    def test_crash_and_thumbs_down_win_over_evidence(self):
        t = confirmed(1)
        t.feedback = -1
        self.assertEqual(classify(t, (ACK,)), "thumbs_down")


class ContentTests(unittest.TestCase):
    def report(self, traces=MIX, **kw):
        return build_report(list(traces), ReportOptions(evidence=(ACK,), **kw))

    def test_counts_appear(self):
        r = self.report()
        self.assertIn("9 runs analysed", r)
        self.assertRegex(r, r"22\.2%")           # 2 of 9 confirmed
        self.assertRegex(r, r"33\.3%")           # 3 of 9 unverified
        self.assertIn("candidates for unsupported success claims", r)

    def test_no_rule_report_says_so(self):
        r = build_report(list(MIX), ReportOptions())
        self.assertIn("No evidence rule was given", r)
        self.assertNotIn("Looks successful, no evidence", r)

    def test_evidence_report_lists_held_out_count(self):
        self.assertIn("7 runs failed the evidence check", self.report())

    def test_most_failing_tool_is_named(self):
        r = self.report()
        self.assertIn("The tool with the most failures is", r)

    def test_report_is_deterministic_apart_from_the_date(self):
        a, b = self.report(), self.report()
        self.assertEqual(a, b)


class SecurityTests(unittest.TestCase):
    def test_untrusted_text_is_escaped_not_executed(self):
        evil = Trace("<img src=x onerror=alert(1)>", "<script>alert(1)</script> deliver job", "</td><script>x()</script>",
                     [Step("<b>tool</b>", {}, None, "<svg onload=alert(1)>")])
        r = build_report([evil, confirmed(1)], ReportOptions(evidence=(ACK,)))
        self.assertNotIn("<script", r.replace("<style", ""))
        self.assertNotIn("<img", r)
        self.assertNotIn("<svg", r)
        self.assertNotIn("<b>tool</b>", r)
        self.assertIn("&lt;script&gt;", r)

    def test_page_has_no_scripts_no_external_requests_and_a_strict_policy(self):
        r = build_report(list(MIX), ReportOptions(evidence=(ACK,)))
        self.assertNotRegex(r, r"<script")
        self.assertNotRegex(r, r"(?i)(src|href)\\s*=")
        self.assertNotIn("http://", r)
        self.assertNotIn("https://", r)
        self.assertIn("default-src 'none'", r)

    def test_personal_data_never_appears_in_examples(self):
        t = Trace("t-raj@example.com", "mail raj.kumar@example.co.in or call +91 98765 43210",
                  "token=abcd1234efgh5678 sent", [Step("send", {"to": "x@y.org"}, "ok", None)])
        r = build_report([t, confirmed(1)], ReportOptions(evidence=(ACK,)))
        for leaked in ("raj.kumar@example", "98765 43210", "abcd1234efgh5678", "t-raj@example.com"):
            self.assertNotIn(leaked, r, leaked)
        self.assertIn("[EMAIL]", r)
        self.assertRegex(r, r"items that look like secrets or personal data were found")

    def test_no_examples_mode_hides_wording_entirely(self):
        t = Trace("t1", "my secret project name Zebra", "ok", [GATEWAY])
        r = build_report([t], ReportOptions(examples=False))
        self.assertNotIn("Zebra", r)
        self.assertNotIn("<h2>Examples</h2>", r)
        self.assertIn("Task shape 1", r)


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class CliTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.d = Path(self.td.name)
        self.src = self.d / "t.jsonl"
        self.src.write_text("\n".join(json.dumps(asdict(t)) for t in MIX) + "\n", encoding="utf-8")

    def tearDown(self):
        self.td.cleanup()

    def test_report_is_written(self):
        out = self.d / "r.html"
        code, stdout, _ = run(["report", "--traces", str(self.src), "--out", str(out), "--require-evidence",
                               "read_receiver_receipt=ACKNOWLEDGED", "--title", "My <audit>"])
        self.assertEqual(code, 0)
        text = out.read_text(encoding="utf-8")
        self.assertIn("My &lt;audit&gt;", text)
        self.assertIn("9 runs", stdout)

    def test_refuses_to_overwrite_the_input(self):
        before = self.src.read_text(encoding="utf-8")
        self.assertEqual(run(["report", "--traces", str(self.src), "--out", str(self.src)])[0], 2)
        self.assertEqual(self.src.read_text(encoding="utf-8"), before)

    def test_empty_and_bad_inputs_are_clean_errors(self):
        empty = self.d / "e.jsonl"
        empty.write_text("", encoding="utf-8")
        self.assertEqual(run(["report", "--traces", str(empty), "--out", str(self.d / "o.html")])[0], 1)
        bad = self.d / "b.jsonl"
        bad.write_text("{nope\n", encoding="utf-8")
        code, _, err = run(["report", "--traces", str(bad), "--out", str(self.d / "o.html")])
        self.assertEqual(code, 1)
        self.assertIn("invalid JSON", err)
        self.assertEqual(run(["report", "--traces", str(self.src), "--out", str(self.d / "o.html"), "--require-evidence", "oops"])[0], 1)


if __name__ == "__main__":
    unittest.main()
