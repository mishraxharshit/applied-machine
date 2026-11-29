import json
import tempfile
import unittest
from pathlib import Path

from tracetune.cli import main
from tracetune.schema import Trace


def ok(**over):
    d = {"trace_id": "t", "input": "q", "output": "a"}
    d.update(over)
    return d


class SchemaValidationTests(unittest.TestCase):
    def rejects(self, d, fragment):
        with self.assertRaises(ValueError) as cm:
            Trace.from_dict(d)
        self.assertIn(fragment, str(cm.exception))

    def test_minimal_trace_is_valid(self):
        self.assertEqual(Trace.from_dict(ok()).trace_id, "t")

    def test_not_an_object(self):
        self.rejects([1, 2], "JSON object")

    def test_input_must_be_string(self):
        self.rejects(ok(input=5), "'input' must be a string")

    def test_output_must_be_string(self):
        self.rejects(ok(output=None), "'output' must be a string")

    def test_trace_id_rejects_objects_and_bools(self):
        self.rejects(ok(trace_id={"a": 1}), "trace_id")
        self.rejects(ok(trace_id=True), "trace_id")

    def test_steps_must_be_list(self):
        self.rejects(ok(steps="run_sql"), "'steps' must be a list")

    def test_step_must_be_object_with_name(self):
        self.rejects(ok(steps=["x"]), "must be an object")
        self.rejects(ok(steps=[{"args": {}}]), "no 'name'")

    def test_step_args_must_be_object(self):
        self.rejects(ok(steps=[{"name": "t", "args": "oops"}]), "'args' must be an object")

    def test_step_result_must_be_string(self):
        self.rejects(ok(steps=[{"name": "t", "result": 3}]), "'result' must be a string")

    def test_feedback_rejects_bool_and_other_numbers(self):
        self.rejects(ok(feedback=True), "feedback")
        self.rejects(ok(feedback=2), "feedback")

    def test_feedback_float_is_normalised(self):
        self.assertEqual(Trace.from_dict(ok(feedback=1.0)).feedback, 1)

    def test_error_must_be_string(self):
        self.rejects(ok(error=["x"]), "'error' must be a string")


class CliErrorTests(unittest.TestCase):
    def test_bad_trace_gives_clean_error_not_traceback(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "t.jsonl"
            src.write_text(json.dumps(ok(steps="nope")) + "\n", encoding="utf-8")
            self.assertEqual(main(["build", "--traces", str(src), "--out", str(Path(d) / "o.jsonl")]), 1)

    def test_deeply_nested_json_is_a_clean_error(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "t.jsonl"
            src.write_text("[" * 100000 + "]" * 100000 + "\n", encoding="utf-8")
            self.assertEqual(main(["build", "--traces", str(src), "--out", str(Path(d) / "o.jsonl")]), 1)

    def test_unwritable_output_is_a_clean_error(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "t.jsonl"
            src.write_text(json.dumps(ok()) + "\n", encoding="utf-8")
            blocker = Path(d) / "file"
            blocker.write_text("x")
            self.assertEqual(main(["build", "--traces", str(src), "--out", str(blocker / "o.jsonl")]), 1)


if __name__ == "__main__":
    unittest.main()
