"""Command-line entry point:  tracetune build --traces X.jsonl --out Y.jsonl"""
from __future__ import annotations

import argparse
import sys

from . import __version__
from .export import write_dataset
from .filters import select_traces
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
    return parser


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


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "import":
        return _run_import(args)

    try:
        result = select_traces(load_traces(args.traces), min_score=args.min_score, dedup=args.dedup)
        written = write_dataset(result.kept, args.out)
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    print(f"traces read : {result.total}")
    print(f"kept        : {written}  -> {args.out}")
    print(f"dropped     : {result.dropped}")
    for reason, count in sorted(result.dropped_by_reason.items()):
        print(f"  - {reason}: {count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
