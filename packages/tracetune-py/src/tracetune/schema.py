"""The data model: what a 'trace' means in tracetune.

Everything else in the project (loading, scoring, exporting) depends on this
file, so keep it small and boring. If you change it, you change the contract
with every user's data.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class Step:
    """One tool call made by the agent."""

    name: str
    args: dict[str, Any] = field(default_factory=dict)
    result: Optional[str] = None
    error: Optional[str] = None


@dataclass
class Trace:
    """One full agent run: a user input, the steps taken, and the final answer."""

    trace_id: str
    input: str
    output: str
    steps: list[Step] = field(default_factory=list)
    feedback: Optional[int] = None  # +1 (thumbs up), -1 (thumbs down), None (unknown)
    error: Optional[str] = None  # set when the whole run failed

    @classmethod
    def from_dict(cls, d: Any) -> "Trace":
        # Fail early with a clear message: bad data is the #1 source of bad models.
        # Every check raises ValueError so the CLI can show a clean error, never a traceback.
        if not isinstance(d, dict):
            raise ValueError("trace must be a JSON object")
        for key in ("trace_id", "input", "output"):
            if key not in d:
                raise ValueError(f"trace is missing required field '{key}'")

        trace_id = d["trace_id"]
        if isinstance(trace_id, bool) or not isinstance(trace_id, (str, int)):
            raise ValueError("'trace_id' must be a string or integer")
        for key in ("input", "output"):
            if not isinstance(d[key], str):
                raise ValueError(f"'{key}' must be a string (trace {trace_id!r})")

        raw_steps = d.get("steps")
        if raw_steps is None:
            raw_steps = []
        if not isinstance(raw_steps, list):
            raise ValueError(f"'steps' must be a list (trace {trace_id!r})")

        steps = []
        for i, s in enumerate(raw_steps):
            where = f"step {i} of trace {trace_id!r}"
            if not isinstance(s, dict):
                raise ValueError(f"{where} must be an object")
            if not isinstance(s.get("name"), str) or not s["name"]:
                raise ValueError(f"{where} has no 'name'")
            args = s.get("args")
            if args is None:
                args = {}
            if not isinstance(args, dict):
                raise ValueError(f"{where}: 'args' must be an object")
            for key in ("result", "error"):
                if s.get(key) is not None and not isinstance(s[key], str):
                    raise ValueError(f"{where}: '{key}' must be a string")
            steps.append(Step(name=s["name"], args=args, result=s.get("result"), error=s.get("error")))

        feedback = d.get("feedback")
        if feedback is not None and (isinstance(feedback, bool) or feedback not in (1, -1)):
            raise ValueError(f"feedback must be 1, -1 or null, got {feedback!r}")
        if feedback is not None:
            feedback = int(feedback)

        error = d.get("error")
        if error is not None and not isinstance(error, str):
            raise ValueError(f"'error' must be a string or null (trace {trace_id!r})")

        return cls(
            trace_id=str(trace_id),
            input=d["input"],
            output=d["output"],
            steps=steps,
            feedback=feedback,
            error=error,
        )
