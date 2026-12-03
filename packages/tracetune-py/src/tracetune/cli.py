"""Command-line entry point:  tracetune build --traces X.jsonl --out Y.jsonl"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path

from . import __version__
from .export import write_dataset
from .filters import parse_evidence, select_traces
from .loader import load_traces


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tracetune",
        description="Turn agent production traces into a filtered training dataset.",
    )
    parser.add_argument("--version", action="version", version=f"tracetune {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="score, filter and export traces")
    build.add_argument("--traces", required=True, help="input traces (.jsonl)")
    build.add_argument("--out", required=True, help="output dataset (.jsonl)")
    build.add_argument("--min-score", type=float, default=0.0, help="keep traces scoring >= this (default 0.0)")
    build.add_argument("--require-evidence", action="append", metavar="STEP=TEXT",
                       help="only traces with a successful STEP whose result contains TEXT can be training examples "
                            "(repeatable, all must hold). Checked before dedup.")
    build.add_argument("--eval-out", metavar="FILE",
                       help="write traces that failed --require-evidence here, to use as evaluation cases")
    build.add_argument("--scrub", action="store_true", help="redact secrets and obvious personal data before selecting")
    build.add_argument(
        "--dedup",
        choices=["best", "none"],
        default="best",
        help="best: keep only the highest-scoring trace per identical input (default); none: keep all",
    )

    imp = sub.add_parser("import", help="convert another tool's export into tracetune traces")
    imp_sub = imp.add_subparsers(dest="source", required=True)
    lf = imp_sub.add_parser("langfuse", help="Langfuse JSON or JSONL export (beta)")
    lf.add_argument("path", help="file you exported from Langfuse (.json or .jsonl)")
    lf.add_argument("--out", required=True, help="where to write tracetune traces (.jsonl)")
    lf.add_argument("--feedback-score", action="append", metavar="NAME",
                    help="name of your thumbs/feedback score (repeatable). Default: user-feedback, feedback, thumbs")
    lf.add_argument("--positive-at", type=float, default=1.0, help="numeric score >= this is a thumbs-up (default 1)")
    lf.add_argument("--negative-at", type=float, default=0.0, help="numeric score <= this is a thumbs-down (default 0)")
    lf.add_argument("--tool-types", default="TOOL", help="comma list of observation types that are tool calls (default TOOL)")

    rp = sub.add_parser("report", help="build a self-contained HTML audit report from traces")
    rp.add_argument("--traces", required=True, help="input traces (.jsonl)")
    rp.add_argument("--out", required=True, help="where to write the report (.html)")
    rp.add_argument("--require-evidence", action="append", metavar="STEP=TEXT",
                    help="a step that must succeed with a result containing TEXT (repeatable)")
    rp.add_argument("--title", default="Agent reliability audit", help="title shown at the top of the report")
    rp.add_argument("--min-score", type=float, default=0.0, help="score threshold used for the kept/dropped summary")
    rp.add_argument("--no-examples", action="store_true", help="leave out example runs and task wording (counts only)")
    sc = sub.add_parser("scrub", help="redact secrets and obvious personal data from traces")
    sc.add_argument("traces", help="input traces (.jsonl)")
    sc.add_argument("--out", help="where to write the scrubbed traces (.jsonl); never the input file")
    sc.add_argument("--check", action="store_true", help="only report: exit 1 if anything would be redacted")
    return parser


def _report(n: int, s) -> None:
    print(f"traces read    : {n}")
    print(f"traces changed : {s.traces_changed}")
    print(f"redactions     : {s.total}")
    for cat, count in sorted(s.counts.items()):
        print(f"  - {cat}: {count}")
    print("note           : names, addresses and free-text personal details are NOT detected. Review before training.")


def _run_report(args) -> int:
    from .report import ReportOptions, build_report

    if Path(args.out).resolve() == Path(args.traces).resolve():
        print("error: --out must be a different file from the input", file=sys.stderr)
        return 2
    try:
        rules = tuple(parse_evidence(spec) for spec in (args.require_evidence or []))
        traces = list(load_traces(args.traces))
        if not traces:
            print("error: no traces found in the input file", file=sys.stderr)
            return 1
        html_text = build_report(traces, ReportOptions(title=args.title, evidence=rules, min_score=args.min_score,
                                                       examples=not args.no_examples))
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(html_text, encoding="utf-8")
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"report : {args.out}  ({len(traces)} runs)")
    return 0


def _run_scrub(args) -> int:
    from .scrub import Scrubber

    if not args.out and not args.check:
        print("error: give --out FILE to write scrubbed traces, or --check to only report", file=sys.stderr)
        return 2
    if args.out and Path(args.out).resolve() == Path(args.traces).resolve():
        print("error: --out must be a different file from the input", file=sys.stderr)
        return 2
    s, n, fh = Scrubber(), 0, None
    try:
        if args.out:
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            fh = Path(args.out).open("w", encoding="utf-8")
        try:
            for t in load_traces(args.traces):
                n += 1
                clean = s.trace(t)
                if fh:
                    fh.write(json.dumps(asdict(clean), ensure_ascii=False) + "\n")
        finally:
            if fh:
                fh.close()
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    _report(n, s)
    if args.out:
        print(f"wrote          : {args.out}")
    return 1 if (args.check and s.total) else 0


def _run_import(args) -> int:
    from .importers.langfuse import ImportOptions, import_langfuse, write_traces

    opts = ImportOptions(
        feedback_scores=tuple(args.feedback_score) if args.feedback_score else ImportOptions().feedback_scores,
        positive_at=args.positive_at,
        negative_at=args.negative_at,
        tool_types=tuple(t.strip().upper() for t in args.tool_types.split(",") if t.strip()),
    )
    try:
        res = import_langfuse(args.path, opts)
        n = write_traces(res.traces, args.out)
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"imported : {n}  -> {args.out}")
    skipped = sum(res.skipped.values())
    print(f"skipped  : {skipped}")
    for reason, count in sorted(res.skipped.items()):
        print(f"  - {reason}: {count}")
    if n:
        print(f"next     : tracetune build --traces {args.out} --out dataset.jsonl")
    return 0


def _main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "import":
        return _run_import(args)
    if args.command == "scrub":
        return _run_scrub(args)
    if args.command == "report":
        return _run_report(args)

    if args.eval_out and not args.require_evidence:
        print("error: --eval-out needs at least one --require-evidence", file=sys.stderr)
        return 2
    if args.eval_out:
        distinct = {Path(p).resolve() for p in (args.traces, args.out, args.eval_out)}
        if len(distinct) != 3:
            print("error: input, --out and --eval-out must be three different files", file=sys.stderr)
            return 2

    scrubber = None
    try:
        rules = tuple(parse_evidence(spec) for spec in (args.require_evidence or []))
        traces = load_traces(args.traces)
        if args.scrub:
            from .scrub import Scrubber

            scrubber = Scrubber()
            traces = (scrubber.trace(t) for t in traces)
        result = select_traces(traces, min_score=args.min_score, dedup=args.dedup, evidence=rules)
        written = write_dataset(result.kept, args.out)
        if args.eval_out:
            Path(args.eval_out).parent.mkdir(parents=True, exist_ok=True)
            with Path(args.eval_out).open("w", encoding="utf-8") as fh:
                for t in result.held_out:
                    fh.write(json.dumps(asdict(t), ensure_ascii=False) + "\n")
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    print(f"traces read : {result.total}")
    print(f"kept        : {written}  -> {args.out}")
    print(f"dropped     : {result.dropped}")
    for reason, count in sorted(result.dropped_by_reason.items()):
        print(f"  - {reason}: {count}")
    if args.eval_out:
        print(f"held out    : {len(result.held_out)}  -> {args.eval_out}  (not trained on; use as eval cases)")
    if scrubber:
        print(f"scrubbed    : {scrubber.total} redactions in {scrubber.traces_changed} traces")
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        try:
            return _main(argv)
        finally:
            # Output is buffered when piped, so a closed reader would only be noticed when Python
            # shuts down, which prints "Exception ignored ... BrokenPipeError" and exits with 120.
            # Flushing here (also on argparse's SystemExit, e.g. --version) surfaces it in this handler.
            sys.stdout.flush()
    except BrokenPipeError:
        # The reader closed early (for example `tracetune build ... | head`). Exit quietly.
        # Point stdout at /dev/null so the final flush at shutdown cannot fail either.
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except (OSError, ValueError, AttributeError):
            pass
        return 0


if __name__ == "__main__":
    sys.exit(main())