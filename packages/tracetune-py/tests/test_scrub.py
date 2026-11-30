import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from tracetune.cli import main
from tracetune.schema import Step, Trace
from tracetune.scrub import Scrubber

# Fake credentials are assembled at runtime so no real-looking key sits in the source
# (GitHub's secret scanner would otherwise flag this file).
A = "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8S9t0U1v2"
FAKE = {
    "github": "gh" + "p_" + A[:36],
    "openai": "s" + "k-" + "proj" + A[:30],
    "aws": "AK" + "IA" + "ABCDEFGHIJKLMNOP",
    "slack": "xo" + "xb-" + "1234567890-" + A[:12],
    "google": "AI" + "za" + A[:35],
    "stripe": "s" + "k_live_" + A[:24],
    "jwt": "ey" + "J" + "hbGciOiJIUzI1NiJ9" + "." + "eyJzdWIiOiIxMjM0NTY3ODkwIn0" + "." + "dBjftJeZ4CVPmB92K27uhbUJU1p1r",
}
PEM = "-----BEGIN " + "RSA PRIVATE KEY-----\nMIIBOgIBAAJBAKj34GkxFhD90vcNLYLInFEX\n-----END " + "RSA PRIVATE KEY-----"


def scrub(text):
    s = Scrubber()
    return s.text(text), s


class PatternTests(unittest.TestCase):
    def test_each_secret_type_is_redacted(self):
        for name, secret in list(FAKE.items()) + [("pem", PEM)]:
            out, s = scrub(f"here is the value {secret} ok")
            self.assertNotIn(secret, out, name)
            self.assertIn("[SECRET]", out, name)
            self.assertEqual(s.counts["secret"], 1, name)

    def test_bearer_and_key_value_and_url_credentials(self):
        out, _ = scrub("Authorization: Bearer abcdefghijklmnopqrstuvwxyz123456")
        self.assertEqual(out, "Authorization: Bearer [SECRET]")
        out, _ = scrub('config: password = "hunter2hunter2"')
        self.assertNotIn("hunter2", out)
        out, _ = scrub("connect to postgres://admin:s3cretpw@db.example.com:5432/app")
        self.assertEqual(out, "connect to postgres://[SECRET]@db.example.com:5432/app")

    def test_email_and_phones(self):
        out, s = scrub("mail raj.kumar+x@example.co.in or call +91 98765 43210, 9876543210, (415) 555-2671")
        self.assertNotIn("@example", out)
        self.assertNotIn("98765", out)
        self.assertNotIn("415", out)
        self.assertEqual((s.counts["email"], s.counts["phone"]), (1, 3))

    def test_card_numbers_use_luhn(self):
        out, s = scrub("card 4111 1111 1111 1111 please")
        self.assertIn("[CARD]", out)
        out, s = scrub("order 4111 1111 1111 1112 shipped")  # fails Luhn: not a card
        self.assertNotIn("[CARD]", out)

    def test_government_style_ids(self):
        out, s = scrub("PAN ABCDE1234F, Aadhaar 2345 6789 0123, SSN 123-45-6789")
        self.assertEqual(out, "PAN [ID_NUMBER], Aadhaar [ID_NUMBER], SSN [ID_NUMBER]")

    def test_normal_text_is_left_alone(self):
        for text in ("max_tokens: 100", "order 1234567890 shipped on 2026-11-30 10:15:00",
                     "SELECT COUNT(*) FROM customers WHERE city='Delhi'", "version 0.1.4 build 20261130",
                     "नमस्ते, मेरा नाम राज है", "the token count was high"):
            out, s = scrub(text)
            self.assertEqual((out, s.total), (text, 0), text)

    def test_scrubbing_twice_changes_nothing(self):
        once, _ = scrub(f"{FAKE['github']} password=abc12345 a@b.com +91 98765 43210")
        twice, s2 = scrub(once)
        self.assertEqual(once, twice)
        self.assertEqual(s2.total, 0)


class TraceTests(unittest.TestCase):
    def trace(self):
        return Trace(
            trace_id="keep-this-id", input="my email is a@b.com", output="sent to 9876543210",
            steps=[Step(name="send_mail", args={"to": "x@y.org", "password": "hunter22", "n": 3,
                                                "nested": {"note": "call +1 415 555 2671", "tags": ["a@b.com", 7]}},
                        result="token=abcd1234efgh", error="failed for z@q.io")],
            feedback=1, error="boom a@b.com",
        )

    def test_every_text_field_is_scrubbed_and_structure_kept(self):
        s = Scrubber()
        t = s.trace(self.trace())
        blob = json.dumps([t.input, t.output, t.error, [vars(x) for x in t.steps]])
        for leaked in ("a@b.com", "9876543210", "x@y.org", "hunter22", "415", "abcd1234efgh", "z@q.io"):
            self.assertNotIn(leaked, blob, leaked)
        self.assertEqual((t.trace_id, t.feedback, t.steps[0].name), ("keep-this-id", 1, "send_mail"))
        self.assertEqual(t.steps[0].args["n"], 3)           # non-strings untouched
        self.assertEqual(t.steps[0].args["nested"]["tags"][1], 7)
        self.assertEqual(s.traces_changed, 1)

    def test_clean_trace_is_not_counted_as_changed(self):
        s = Scrubber()
        s.trace(Trace(trace_id="t", input="hello", output="hi"))
        self.assertEqual((s.total, s.traces_changed), (0, 0))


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
        rows = [
            {"trace_id": "a", "input": "mail me at raj@example.com", "output": "ok " + FAKE["github"], "feedback": 1},
            {"trace_id": "b", "input": "clean question", "output": "clean answer", "feedback": 1},
        ]
        self.src.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    def tearDown(self):
        self.td.cleanup()

    def test_scrub_writes_clean_file_and_report_never_shows_secrets(self):
        out_path = self.d / "clean.jsonl"
        code, out, err = run(["scrub", str(self.src), "--out", str(out_path)])
        self.assertEqual(code, 0)
        written = out_path.read_text(encoding="utf-8")
        self.assertNotIn("raj@example.com", written)
        self.assertNotIn(FAKE["github"], written)
        for stream in (out, err):
            self.assertNotIn("raj@example.com", stream)
            self.assertNotIn(FAKE["github"], stream)
        self.assertIn("redactions     : 2", out)
        self.assertIn("NOT detected", out)
        self.assertEqual(len(written.splitlines()), 2)

    def test_scrubbed_output_still_builds(self):
        mid, ds = self.d / "clean.jsonl", self.d / "ds.jsonl"
        self.assertEqual(run(["scrub", str(self.src), "--out", str(mid)])[0], 0)
        self.assertEqual(run(["build", "--traces", str(mid), "--out", str(ds)])[0], 0)

    def test_check_mode_exit_codes(self):
        self.assertEqual(run(["scrub", str(self.src), "--check"])[0], 1)
        clean = self.d / "c.jsonl"
        clean.write_text(json.dumps({"trace_id": "x", "input": "hi", "output": "yo"}) + "\n", encoding="utf-8")
        self.assertEqual(run(["scrub", str(clean), "--check"])[0], 0)

    def test_refuses_to_overwrite_input_and_needs_a_mode(self):
        before = self.src.read_text(encoding="utf-8")
        self.assertEqual(run(["scrub", str(self.src), "--out", str(self.src)])[0], 2)
        self.assertEqual(self.src.read_text(encoding="utf-8"), before)
        self.assertEqual(run(["scrub", str(self.src)])[0], 2)

    def test_bad_input_is_a_clean_error(self):
        bad = self.d / "bad.jsonl"
        bad.write_text("{nope\n", encoding="utf-8")
        code, _, err = run(["scrub", str(bad), "--out", str(self.d / "o.jsonl")])
        self.assertEqual(code, 1)
        self.assertIn("invalid JSON", err)

    def test_build_scrub_keeps_secrets_out_of_the_dataset(self):
        ds = self.d / "ds.jsonl"
        code, out, _ = run(["build", "--traces", str(self.src), "--out", str(ds), "--scrub"])
        self.assertEqual(code, 0)
        text = ds.read_text(encoding="utf-8")
        self.assertNotIn("raj@example.com", text)
        self.assertNotIn(FAKE["github"], text)
        self.assertIn("scrubbed    : 2 redactions in 1 traces", out)

    def test_build_without_scrub_is_unchanged(self):
        ds = self.d / "ds.jsonl"
        code, out, _ = run(["build", "--traces", str(self.src), "--out", str(ds)])
        self.assertEqual(code, 0)
        self.assertNotIn("scrubbed", out)


if __name__ == "__main__":
    unittest.main()
