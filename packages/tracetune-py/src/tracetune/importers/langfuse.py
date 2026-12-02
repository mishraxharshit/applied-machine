"""Import a Langfuse export into tracetune's trace format (BETA).

Reads files you exported yourself (UI "Download JSON", or a table export as
JSON/JSONL). It never talks to the network and never needs your Langfuse keys.

Recognised records (field names follow Langfuse's public API reference):
  * a download with no trace wrapper: {"observations": [...], "scores": [...]}
  * a trace download with the older wrapper: {"trace": {...}, "observations": [...], "scores": [...]}
  * a trace with embedded "observations"
  * one observation per record (id, traceId, type, level, statusMessage, input, output ...)
  * one score per record (name, value, dataType, traceId)
Records are grouped by trace id.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..schema import Trace

MAX_JSON_BYTES = 512 * 1024 * 1024  # a whole-file JSON is held in memory; refuse absurd sizes
OBS_TYPES = {
    "SPAN", "GENERATION", "EVENT", "AGENT", "TOOL", "CHAIN",
    "RETRIEVER", "EVALUATOR", "EMBEDDING", "GUARDRAIL",
}
POSITIVE_WORDS = {"positive", "up", "thumbs_up", "thumbsup", "good", "yes", "true", "like"}
NEGATIVE_WORDS = {"negative", "down", "thumbs_down", "thumbsdown", "bad", "no", "false", "dislike"}


@dataclass
class ImportOptions:
    feedback_scores: tuple[str, ...] = ("user-feedback", "user_feedback", "feedback", "thumbs")
    positive_at: float = 1.0   # numeric score >= this counts as thumbs-up
    negative_at: float = 0.0   # numeric score <= this counts as thumbs-down
    tool_types: tuple[str, ...] = ("TOOL",)


@dataclass
class ImportResult:
    traces: list[dict] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)

    def skip(self, reason: str) -> None:
        self.skipped[reason] = self.skipped.get(reason, 0) + 1


def _jsonish(v: Any) -> Any:
    """Langfuse can return input/output as raw JSON text; decode it once if it is."""
    if isinstance(v, str):
        s = v.strip()
        if s[:1] in ("[", "{"):
            try:
                return json.loads(s)
            except ValueError:
                return v
    return v


def _dump(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, sort_keys=True)


def _as_input(v: Any) -> str | None:
    v = _jsonish(v)
    if v is None:
        return None
    if isinstance(v, str):
        return v
    if isinstance(v, list) and v and all(isinstance(m, dict) for m in v):
        users = [m["content"] for m in v if m.get("role") == "user" and isinstance(m.get("content"), str)]
        if users:
            return users[-1]
    return _dump(v)


def _as_output(v: Any) -> str | None:
    v = _jsonish(v)
    if v is None:
        return None
    if isinstance(v, str):
        return v
    if isinstance(v, dict) and isinstance(v.get("content"), str):
        return v["content"]
    if isinstance(v, list) and v and all(isinstance(m, dict) for m in v):
        bots = [m["content"] for m in v if m.get("role") == "assistant" and isinstance(m.get("content"), str)]
        if bots:
            return bots[-1]
    return _dump(v)


def _as_args(v: Any) -> dict:
    v = _jsonish(v)
    if v is None:
        return {}
    if isinstance(v, dict):
        return v
    return {"input": v if isinstance(v, str) else _dump(v)}


def _feedback(score: dict, opts: ImportOptions) -> int | None:
    v = score.get("value")
    if isinstance(v, bool):
        return 1 if v else -1
    if isinstance(v, (int, float)):
        if v >= opts.positive_at:
            return 1
        if v <= opts.negative_at:
            return -1
        return None
    if isinstance(v, str):
        w = v.strip().lower().replace(" ", "_").replace("-", "_")
        if w in POSITIVE_WORDS:
            return 1
        if w in NEGATIVE_WORDS:
            return -1
    return None


def _score_trace_id(s: dict) -> str | None:
    if s.get("traceId"):
        return str(s["traceId"])
    subj = s.get("subject")
    if isinstance(subj, dict):
        if subj.get("traceId"):
            return str(subj["traceId"])
        if subj.get("kind") == "trace" and subj.get("id"):
            return str(subj["id"])
    return None


class _Bundle:
    def __init__(self) -> None:
        self.traces: dict[str, dict] = {}
        self.obs: dict[str, list[dict]] = {}
        self.scores: dict[str, list[dict]] = {}
        self.unrecognized = 0

    def add_trace(self, t: dict) -> None:
        tid = t.get("id")
        if tid is None:
            self.unrecognized += 1
            return
        tid = str(tid)
        self.traces[tid] = t
        for o in t.get("observations") or []:
            if isinstance(o, dict):
                self.add_obs(o, tid)
        for s in t.get("scores") or []:
            if isinstance(s, dict):
                self.add_score(s, tid)

    def add_obs(self, o: dict, tid: str | None = None) -> None:
        tid = tid or (str(o["traceId"]) if o.get("traceId") else None)
        if tid is None:
            self.unrecognized += 1
            return
        self.obs.setdefault(tid, []).append(o)

    def add_score(self, s: dict, tid: str | None = None) -> None:
        tid = tid or _score_trace_id(s)
        if tid is None:
            return  # session/experiment-level score: not tied to one trace, ignore quietly
        self.scores.setdefault(tid, []).append(s)

    def add_download(self, rec: dict) -> None:
        """Current download shape: {observations: [...], scores: [...]} with no trace wrapper."""
        obs = [o for o in rec["observations"] if isinstance(o, dict)]
        scores = [s for s in (rec.get("scores") or []) if isinstance(s, dict)]
        if not obs and not scores:
            self.unrecognized += 1
            return
        ids = {str(o["traceId"]) for o in obs if o.get("traceId")}
        only = next(iter(ids)) if len(ids) == 1 else None  # one trace in this file: it owns the strays
        for o in obs:
            self.add_obs(o, only)
        for s in scores:
            self.add_score(s, _score_trace_id(s) or only)

    def add_record(self, rec: Any) -> None:
        if not isinstance(rec, dict):
            self.unrecognized += 1
        elif isinstance(rec.get("trace"), dict):  # "Download JSON" shape
            self.add_trace({**rec["trace"], "observations": rec.get("observations") or rec["trace"].get("observations"),
                            "scores": rec.get("scores") or rec["trace"].get("scores")})
        elif isinstance(rec.get("traces"), list):  # session download
            for t in rec["traces"]:
                self.add_record(t)
        elif isinstance(rec.get("observations"), list):
            if "id" in rec:  # older shape: a trace with its observations embedded
                self.add_trace(rec)
            else:
                self.add_download(rec)
        elif rec.get("type") in OBS_TYPES and "traceId" in rec:
            self.add_obs(rec)
        elif "dataType" in rec and "name" in rec and "value" in rec:
            self.add_score(rec)
        elif "id" in rec and "traceId" not in rec and ("input" in rec or "output" in rec):
            self.add_trace(rec)
        else:
            self.unrecognized += 1


def _read(path: Path) -> _Bundle:
    b = _Bundle()
    if path.suffix.lower() == ".jsonl":
        with path.open(encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                if not line.strip():
                    continue
                try:
                    b.add_record(json.loads(line))
                except json.JSONDecodeError as e:
                    raise ValueError(f"{path}:{n}: invalid JSON ({e.msg})") from e
                except RecursionError as e:
                    raise ValueError(f"{path}:{n}: JSON is nested too deeply") from e
        return b
    if path.stat().st_size > MAX_JSON_BYTES:
        raise ValueError(f"{path} is larger than {MAX_JSON_BYTES // 2**20} MiB; export it as .jsonl instead")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"{path}: invalid JSON ({e.msg})") from e
    except RecursionError as e:
        raise ValueError(f"{path}: JSON is nested too deeply") from e
    for rec in data if isinstance(data, list) else [data]:
        b.add_record(rec)
    return b


def _convert(tid: str, trace: dict | None, obs: list[dict], scores: list[dict],
             opts: ImportOptions, res: ImportResult) -> None:
    obs = sorted(obs, key=lambda o: str(o.get("startTime") or ""))
    root = (next((o for o in obs if o.get("isRootObservation")), None)
            or next((o for o in obs if not o.get("parentObservationId")), None))

    inp = _as_input((trace or {}).get("input"))
    if inp is None and root:
        inp = _as_input(root.get("input"))
    if inp is None:
        res.skip("no_input")
        return

    out = _as_output((trace or {}).get("output"))
    if out is None and root:
        out = _as_output(root.get("output"))

    error = None
    if root and root.get("level") == "ERROR":
        error = str(root.get("statusMessage") or "error")
    if out is None:
        if error is None:
            res.skip("no_output")
            return
        out = ""

    steps = []
    for o in obs:
        if o.get("type") not in opts.tool_types:
            continue
        failed = o.get("level") == "ERROR"
        steps.append({
            "name": str(o.get("name") or "tool"),
            "args": _as_args(o.get("input")),
            "result": None if failed else _as_output(o.get("output")),
            "error": str(o.get("statusMessage") or "error") if failed else None,
        })

    wanted = {n.lower() for n in opts.feedback_scores}
    fb = None
    for s in sorted(scores, key=lambda s: str(s.get("timestamp") or "")):
        if str(s.get("name", "")).lower() in wanted:
            got = _feedback(s, opts)
            if got is not None:
                fb = got  # the latest matching score wins

    record: dict[str, Any] = {"trace_id": tid, "input": inp, "output": out, "steps": steps}
    if fb is not None:
        record["feedback"] = fb
    if error is not None:
        record["error"] = error
    try:
        Trace.from_dict(record)  # guarantee the result is valid for `tracetune build`
    except ValueError:
        res.skip("invalid")
        return
    res.traces.append(record)


def import_langfuse(path: str | Path, opts: ImportOptions | None = None) -> ImportResult:
    opts = opts or ImportOptions()
    bundle = _read(Path(path))
    res = ImportResult()
    if bundle.unrecognized:
        res.skipped["unrecognized_record"] = bundle.unrecognized
    for tid in sorted(set(bundle.traces) | set(bundle.obs)):
        _convert(tid, bundle.traces.get(tid), bundle.obs.get(tid, []), bundle.scores.get(tid, []), opts, res)
    return res


def write_traces(traces: list[dict], out: str | Path) -> int:
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for t in traces:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    return len(traces)
