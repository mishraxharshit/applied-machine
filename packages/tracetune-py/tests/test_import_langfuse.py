import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tracetune.cli import main
from tracetune.importers import langfuse as lf
from tracetune.importers.langfuse import ImportOptions, import_langfuse


def write(d, name, obj):
    p = Path(d) / name
    if isinstance(obj, list) and name.endswith(".jsonl"):
        p.write_text("\n".join(json.dumps(o) for o in obj) + "\n", encoding="utf-8")
    else:
        p.write_text(json.dumps(obj), encoding="utf-8")
    return p


def download(tid="tr1", **over):
    """Shape of a Langfuse 'Download JSON' file."""
    d = {
        "trace": {"id": tid, "input": "How many customers are in Delhi?", "output": "Answer: 3"},
        "observations": [
            {"id": "o1", "traceId": tid, "type": "SPAN", "name": "agent", "isRootObservation": True,
             "startTime": "2026-11-30T10:00:00Z", "level": "DEFAULT"},
            {"id": "o2", "traceId": tid, "type": "TOOL", "name": "run_sql", "parentObservationId": "o1",
             "startTime": "2026-11-30T10:00:01Z", "level": "DEFAULT",
             "input": {"query": "SELECT COUNT(*) FROM customers"}, "output": "3"},
        ],
        "scores": [{"name": "user-feedback", "value": 1, "dataType": "NUMERIC", "traceId": tid}],
    }
    d.update(over)
    return d


class ImportShapeTests(unittest.TestCase):
    def run_import(self, obj, name="e.json", opts=None):
        with tempfile.TemporaryDirectory() as d:
            return import_langfuse(write(d, name, obj), opts)

    def test_download_json_shape(self):
        res = self.run_import(download())
        self.assertEqual(len(res.traces), 1)
        t = res.traces[0]
        self.assertEqual((t["trace_id"], t["input"], t["output"]), ("tr1", "How many customers are in Delhi?", "Answer: 3"))
        self.assertEqual(t["feedback"], 1)
        self.assertEqual(t["steps"], [{"name": "run_sql", "args": {"query": "SELECT COUNT(*) FROM customers"},
                                       "result": "3", "error": None}])
        self.assertNotIn("error", t)

    def test_jsonl_with_separate_observations_and_scores(self):
        recs = [
            {"id": "tr9", "input": "Top product?", "output": "Widget"},
            {"id": "o1", "traceId": "tr9", "type": "TOOL", "name": "lookup", "input": "{\"q\": 1}", "output": "ok"},
            {"name": "feedback", "value": False, "dataType": "BOOLEAN", "traceId": "tr9"},
        ]
        res = self.run_import(recs, "e.jsonl")
        t = res.traces[0]
        self.assertEqual(t["feedback"], -1)
        self.assertEqual(t["steps"][0]["args"], {"q": 1})  # raw JSON text is decoded

    def test_session_download_with_many_traces(self):
        res = self.run_import({"traces": [download("a")["trace"] | {"observations": [], "scores": []},
                                          download("b")["trace"] | {"observations": [], "scores": []}]})
        self.assertEqual(sorted(t["trace_id"] for t in res.traces), ["a", "b"])

    def test_failed_tool_call_becomes_step_error(self):
        d = download()
        d["observations"][1].update(level="ERROR", statusMessage="syntax error", output=None)
        t = self.run_import(d).traces[0]
        self.assertEqual(t["steps"][0]["error"], "syntax error")
        self.assertIsNone(t["steps"][0]["result"])
        self.assertNotIn("error", t)  # the run itself did not crash

    def test_crashed_run_keeps_trace_error_and_empty_output(self):
        d = download()
        d["trace"].pop("output")
        d["observations"][0].update(level="ERROR", statusMessage="boom")
        t = self.run_import(d).traces[0]
        self.assertEqual((t["error"], t["output"]), ("boom", ""))

    def test_input_falls_back_to_root_observation(self):
        d = download()
        d["trace"].pop("input"); d["trace"].pop("output")
        d["observations"][0].update(input="hello", output="hi")
        t = self.run_import(d).traces[0]
        self.assertEqual((t["input"], t["output"]), ("hello", "hi"))

    def test_chat_messages_are_flattened(self):
        d = download()
        d["trace"]["input"] = [{"role": "system", "content": "be nice"}, {"role": "user", "content": "first"},
                               {"role": "user", "content": "the real question"}]
        d["trace"]["output"] = {"role": "assistant", "content": "the answer"}
        t = self.run_import(d).traces[0]
        self.assertEqual((t["input"], t["output"]), ("the real question", "the answer"))

    def test_other_tool_types_via_option(self):
        d = download()
        d["observations"][1]["type"] = "SPAN"
        self.assertEqual(self.run_import(d).traces[0]["steps"], [])
        t = self.run_import(d, opts=ImportOptions(tool_types=("SPAN",))).traces[0]
        self.assertEqual([s["name"] for s in t["steps"]], ["agent", "run_sql"])


class CurrentDownloadShapeTests(unittest.TestCase):
    """Reported by a tester: {observations, scores} with no top-level trace was skipped."""

    def wrapperless(self, tid="tr1"):
        d = download(tid)
        return {"observations": d["observations"], "scores": d["scores"]}

    def imp(self, obj, name="e.json"):
        with tempfile.TemporaryDirectory() as td:
            return import_langfuse(write(td, name, obj))

    def test_download_without_trace_wrapper_imports(self):
        d = self.wrapperless()
        d["observations"][0].update(input="How many customers are in Delhi?", output="Answer: 3")
        res = self.imp(d)
        self.assertEqual(res.skipped, {})
        t = res.traces[0]
        self.assertEqual((t["trace_id"], t["input"], t["output"], t["feedback"]),
                         ("tr1", "How many customers are in Delhi?", "Answer: 3", 1))
        self.assertEqual([s["name"] for s in t["steps"]], ["run_sql"])

    def test_steps_stay_in_time_order(self):
        d = self.wrapperless()
        d["observations"][0].update(input="q", output="a")
        d["observations"].append({"id": "o3", "traceId": "tr1", "type": "TOOL", "name": "send",
                                  "parentObservationId": "o1", "startTime": "2026-11-30T10:00:05Z",
                                  "input": {}, "output": "sent"})
        d["observations"].insert(0, d["observations"].pop())  # shuffle: last one first
        self.assertEqual([s["name"] for s in self.imp(d).traces[0]["steps"]], ["run_sql", "send"])

    def test_scores_without_trace_id_attach_to_the_single_trace(self):
        d = self.wrapperless()
        d["observations"][0].update(input="q", output="a")
        d["scores"] = [{"name": "user-feedback", "value": 0, "dataType": "NUMERIC"}]
        self.assertEqual(self.imp(d).traces[0]["feedback"], -1)

    def test_jsonl_of_wrapperless_downloads_gives_one_trace_each(self):
        recs = []
        for tid in ("a", "b"):
            d = self.wrapperless(tid)
            d["observations"][0].update(input=f"q-{tid}", output="ok")
            recs.append(d)
        res = self.imp(recs, "e.jsonl")
        self.assertEqual(sorted(t["trace_id"] for t in res.traces), ["a", "b"])

    def test_empty_download_is_counted_not_crashed(self):
        res = self.imp({"observations": [], "scores": []})
        self.assertEqual((res.traces, res.skipped), ([], {"unrecognized_record": 1}))

    def test_older_trace_wrapper_still_works(self):
        self.assertEqual(self.imp(download()).traces[0]["feedback"], 1)


class FeedbackTests(unittest.TestCase):
    def fb(self, scores, **opt):
        d = download(); d["scores"] = scores
        with tempfile.TemporaryDirectory() as td:
            return import_langfuse(write(td, "e.json", d), ImportOptions(**opt)).traces[0].get("feedback")

    def test_default_numeric_scales(self):
        self.assertEqual(self.fb([{"name": "feedback", "value": 1, "traceId": "tr1"}]), 1)
        self.assertEqual(self.fb([{"name": "feedback", "value": 0, "traceId": "tr1"}]), -1)
        self.assertEqual(self.fb([{"name": "feedback", "value": -1, "traceId": "tr1"}]), -1)

    def test_star_scale_with_thresholds(self):
        for stars, want in ((5, 1), (4, 1), (3, None), (2, -1), (1, -1)):
            got = self.fb([{"name": "stars", "value": stars, "traceId": "tr1"}],
                          feedback_scores=("stars",), positive_at=4, negative_at=2)
            self.assertEqual(got, want, stars)

    def test_categorical_words(self):
        self.assertEqual(self.fb([{"name": "thumbs", "value": "Thumbs Up", "traceId": "tr1"}]), 1)
        self.assertEqual(self.fb([{"name": "thumbs", "value": "bad", "traceId": "tr1"}]), -1)
        self.assertIsNone(self.fb([{"name": "thumbs", "value": "meh", "traceId": "tr1"}]))

    def test_unrelated_scores_are_ignored(self):
        self.assertIsNone(self.fb([{"name": "toxicity", "value": 1, "traceId": "tr1"}]))

    def test_latest_matching_score_wins(self):
        scores = [{"name": "feedback", "value": 1, "timestamp": "2026-01-02", "traceId": "tr1"},
                  {"name": "feedback", "value": 0, "timestamp": "2026-01-03", "traceId": "tr1"}]
        self.assertEqual(self.fb(scores), -1)

    def test_subject_style_score_is_matched(self):
        s = [{"name": "feedback", "value": 1, "subject": {"kind": "trace", "id": "tr1"}}]
        self.assertEqual(self.fb(s), 1)


class ImportErrorTests(unittest.TestCase):
    def test_missing_input_is_skipped_and_counted(self):
        d = {"trace": {"id": "x"}, "observations": [], "scores": []}
        with tempfile.TemporaryDirectory() as td:
            res = import_langfuse(write(td, "e.json", d))
        self.assertEqual((res.traces, res.skipped), ([], {"no_input": 1}))

    def test_unrecognized_records_are_counted(self):
        with tempfile.TemporaryDirectory() as td:
            res = import_langfuse(write(td, "e.json", [{"hello": "world"}, "text", 5]))
        self.assertEqual(res.skipped, {"unrecognized_record": 3})

    def test_bad_json_names_the_line(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "e.jsonl"
            p.write_text('{"id":"a","input":"x","output":"y"}\n{oops\n', encoding="utf-8")
            with self.assertRaises(ValueError) as cm:
                import_langfuse(p)
        self.assertIn(":2:", str(cm.exception))

    def test_huge_json_file_is_refused(self):
        with tempfile.TemporaryDirectory() as td, mock.patch.object(lf, "MAX_JSON_BYTES", 10):
            p = write(td, "e.json", download())
            with self.assertRaises(ValueError) as cm:
                import_langfuse(p)
        self.assertIn("jsonl", str(cm.exception))

    def test_missing_file_is_a_clean_error(self):
        self.assertEqual(main(["import", "langfuse", "/nope/none.json", "--out", "/tmp/x.jsonl"]), 1)


class EndToEndTests(unittest.TestCase):
    def test_import_then_build(self):
        with tempfile.TemporaryDirectory() as td:
            good = download("good")
            bad = download("bad"); bad["scores"][0]["value"] = 0; bad["trace"]["input"] = "other question"
            src = write(td, "e.jsonl", [good["trace"] | {"observations": good["observations"], "scores": good["scores"]},
                                        bad["trace"] | {"observations": bad["observations"], "scores": bad["scores"]}])
            mid, out = Path(td) / "traces.jsonl", Path(td) / "dataset.jsonl"
            self.assertEqual(main(["import", "langfuse", str(src), "--out", str(mid)]), 0)
            self.assertEqual(len(mid.read_text().splitlines()), 2)
            self.assertEqual(main(["build", "--traces", str(mid), "--out", str(out)]), 0)
            self.assertEqual(len(out.read_text().splitlines()), 1)  # the thumbs-down one is dropped


if __name__ == "__main__":
    unittest.main()
