"""Build a self-contained HTML audit report from agent traces.

The report makes no network requests and contains no scripts. Every value that comes from a
trace is HTML-escaped, and examples are passed through the scrubber and shortened first.
It describes what the traces show; it cannot judge whether a claim in an output is true.
"""
from __future__ import annotations

import html
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date

from . import __version__
from .filters import EvidenceRule, has_evidence, select_traces
from .schema import Trace
from .scrub import Scrubber

LABELS = {
    "confirmed": "Confirmed by evidence",
    "unverified": "Looks successful, no evidence (candidate unsupported claims)",
    "verification_failed": "Verification attempted and failed (honest-stop candidates)",
    "step_failed": "A tool call failed",
    "thumbs_down": "Thumbs-down",
    "crashed": "Run crashed",
    "clean": "No errors (no evidence rule was given)",
}
ORDER = ["confirmed", "clean", "unverified", "verification_failed", "step_failed", "thumbs_down", "crashed"]


@dataclass
class ReportOptions:
    title: str = "Agent reliability audit"
    evidence: tuple = ()
    min_score: float = 0.0
    examples: bool = True
    max_examples: int = 4
    top_tasks: int = 8


def classify(t: Trace, rules) -> str:
    if t.error:
        return "crashed"
    if t.feedback == -1:
        return "thumbs_down"
    if rules:
        if has_evidence(t, rules):
            return "confirmed"
        attempted = {r.step for r in rules}
        if any(s.name in attempted and s.error for s in t.steps):
            return "verification_failed"
        if any(s.error for s in t.steps):
            return "step_failed"
        return "unverified"
    if any(s.error for s in t.steps):
        return "step_failed"
    return "clean"


def _pct(n: int, total: int) -> str:
    return f"{(100.0 * n / total):.1f}%" if total else "0.0%"


def _runs(n: int) -> str:
    return f"{n:,} run" + ("" if n == 1 else "s")


def _clip(s: str, n: int) -> str:
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[: n - 1] + "\u2026"


def _shape(text: str) -> str:
    return re.sub(r"\d+", "#", " ".join(text.lower().split()))


def _e(v) -> str:
    return html.escape(str(v), quote=True)


def _table(headers, rows) -> str:
    head = "".join(f"<th>{_e(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="tw"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


CSS = """
:root{--bg:#fff;--fg:#14181f;--muted:#566074;--line:#dde2ea;--card:#f6f8fb;--good:#0f7b5f;--warn:#9a5b00;--bad:#b42318;--link:#2747e6}
@media (prefers-color-scheme:dark){:root{--bg:#0e1116;--fg:#e8ebf1;--muted:#9aa4b6;--line:#262c38;--card:#151a22;--good:#58d3a8;--warn:#f0c36a;--bad:#ff8a7d;--link:#8da2ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:960px;margin:0 auto;padding:2rem 1.25rem 4rem}h1{font-size:2rem;line-height:1.15;margin:.2rem 0}h2{margin:2.4rem 0 .6rem;font-size:1.3rem;border-top:1px solid var(--line);padding-top:1.2rem}
.sub{color:var(--muted);margin:.2rem 0 1.2rem}.cards{display:grid;gap:.8rem;grid-template-columns:repeat(auto-fit,minmax(170px,1fr))}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:.8rem 1rem}.card b{display:block;font-size:1.6rem}.card span{color:var(--muted);font-size:.9rem}
.good b{color:var(--good)}.warn b{color:var(--warn)}.bad b{color:var(--bad)}
.tw{overflow-x:auto;border:1px solid var(--line);border-radius:10px;margin:.6rem 0}table{border-collapse:collapse;width:100%;font-size:.92rem}
th,td{text-align:left;padding:.5rem .75rem;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--muted);font-weight:600;font-size:.82rem}tr:last-child td{border-bottom:0}
code,.mono{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:.88em}ul{padding-left:1.2rem}li{margin:.35rem 0}
.note{background:var(--card);border:1px solid var(--line);border-left:3px solid var(--warn);border-radius:8px;padding:.8rem 1rem;margin:1rem 0}
footer{margin-top:3rem;color:var(--muted);font-size:.85rem}
"""


def build_report(traces: list, opts: ReportOptions) -> str:
    rules = tuple(opts.evidence)
    n = len(traces)
    cats = [classify(t, rules) for t in traces]
    count = Counter(cats)

    # Data-safety counts (numbers only; matched values are never kept).
    safety = Scrubber()
    for t in traces:
        safety.trace(t)

    sel = select_traces(traces, min_score=opts.min_score, evidence=rules)

    calls, errors = Counter(), Counter()
    for t in traces:
        for s in t.steps:
            calls[s.name] += 1
            if s.error:
                errors[s.name] += 1

    shapes = defaultdict(list)
    for t, c in zip(traces, cats):
        shapes[_shape(t.input)].append(c)

    show = Scrubber()  # for anything displayed from a trace

    def view(text: str, size: int) -> str:
        return _e(_clip(show.text(text or ""), size))

    good = count["confirmed"] + count["clean"]
    findings = []
    if rules:
        rtxt = ", ".join(f"step {r.step} succeeds and contains {r.contains}" for r in rules)
        findings.append(f"{_pct(count['confirmed'], n)} of runs ({count['confirmed']:,}) are confirmed by evidence ({_e(rtxt)}).")
        if count["unverified"]:
            findings.append(
                f"{_pct(count['unverified'], n)} ({count['unverified']:,}) look successful, with no error and no thumbs-down, "
                "but show no evidence. These are candidates for unsupported success claims.")
        if count["verification_failed"]:
            findings.append(
                f"Runs that tried to verify and failed the check: {count['verification_failed']:,}. They may be honest stops or tool problems.")
        findings.append(
            f"Training only on confirmed runs would use {count['confirmed']:,} of {_runs(n)}. Training on everything that merely looks "
            f"successful would add {_runs(count['unverified'])} with no evidence of success.")
    else:
        findings.append(
            f"{_pct(count['clean'], n)} of runs ({count['clean']:,}) have no errors. No evidence rule was given, so success itself is not "
            "checked. Re-run with --require-evidence to separate confirmed runs from unsupported ones.")
    if errors:
        name, bad = errors.most_common(1)[0]
        findings.append(f"The tool with the most failures is {_e(name)}: {bad:,} of {calls[name]:,} calls failed ({_pct(bad, calls[name])}).")
    if shapes:
        top_shape, top_runs = max(shapes.items(), key=lambda kv: len(kv[1]))
        findings.append(f"The most repeated task shape covers {_pct(len(top_runs), n)} of runs, so it would dominate a training set without grouping.")
    if safety.total:
        findings.append(f"{safety.total:,} items that look like secrets or personal data were found, in {safety.traces_changed:,} runs. Scrub before sharing or training.")

    parts = [
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">",
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">",
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">",
        f"<title>{_e(opts.title)}</title><style>{CSS}</style></head><body><main>",
        f"<h1>{_e(opts.title)}</h1>",
        f"<p class=\"sub\">{_runs(n)} analysed &middot; generated {date.today().isoformat()} by tracetune {_e(__version__)}. "
        "This file runs locally: it makes no network requests and contains no scripts.</p>",
        "<div class=\"cards\">",
        f"<div class=\"card\"><b>{n:,}</b><span>runs analysed</span></div>",
        f"<div class=\"card good\"><b>{good:,}</b><span>{'confirmed' if rules else 'with no errors'}</span></div>",
    ]
    if rules:
        parts.append(f"<div class=\"card warn\"><b>{count['unverified']:,}</b><span>look successful, no evidence</span></div>")
        parts.append(f"<div class=\"card warn\"><b>{count['verification_failed']:,}</b><span>verification failed</span></div>")
    parts += [
        f"<div class=\"card bad\"><b>{count['crashed'] + count['thumbs_down'] + count['step_failed']:,}</b><span>crashed, thumbs-down or tool failure</span></div>",
        "</div>",
        "<h2>What the data shows</h2><ul>" + "".join(f"<li>{f}</li>" for f in findings) + "</ul>",
        "<h2>Runs by outcome</h2>",
        _table(["Outcome", "Runs", "Share"],
               [[_e(LABELS[c]), f"{count[c]:,}", _pct(count[c], n)] for c in ORDER if count[c]]),
        "<h2>What would be kept for training</h2>",
        f"<p>With the default score threshold ({_e(opts.min_score)}) and one best run per identical question, <b>{len(sel.kept):,}</b> runs "
        f"would be kept out of {_runs(n)}.</p>",
    ]
    if sel.dropped_by_reason:
        parts.append(_table(["Dropped because", "Runs"],
                            [[_e(k), f"{v:,}"] for k, v in sorted(sel.dropped_by_reason.items(), key=lambda kv: -kv[1])]))
    if rules:
        parts.append(f"<p>{_runs(len(sel.held_out))} failed the evidence check. They are not used for training and are good candidates "
                     "for evaluation cases.</p>")

    if errors:
        rows = [[_e(nm), f"{calls[nm]:,}", f"{errors[nm]:,}", _pct(errors[nm], calls[nm])] for nm, _ in errors.most_common(8)]
        parts += ["<h2>Tools that fail</h2>", _table(["Tool", "Calls", "Failures", "Failure rate"], rows)]

    ranked = sorted(shapes.items(), key=lambda kv: -len(kv[1]))[: opts.top_tasks]
    rows = []
    for i, (shape, cs) in enumerate(ranked, 1):
        ok = sum(1 for c in cs if c in ("confirmed", "clean"))
        label = f"Task shape {i}" if not opts.examples else view(shape, 90)
        rows.append([label, f"{len(cs):,}", f"{ok:,}", f"{len(cs) - ok:,}"])
    parts += ["<h2>Most repeated tasks</h2>",
              "<p class=\"sub\">Grouped by wording, with numbers ignored.</p>",
              _table(["Task", "Runs", "Good", "Not good"], rows)]

    if opts.examples:
        parts.append("<h2>Examples</h2><p class=\"sub\">Passed through the scrubber and shortened. Review before sharing.</p>")
        shown = defaultdict(int)
        rows = []
        for t, c in zip(traces, cats):
            if c == "clean" or shown[c] >= opts.max_examples:
                continue
            shown[c] += 1
            steps = ", ".join(f"{s.name}{' (ERROR)' if s.error else ''}" for s in t.steps) or "no tool calls"
            rows.append([_e(LABELS[c]), f"<span class=\"mono\">{view(t.trace_id, 40)}</span>", view(t.input, 110), view(t.output, 110), view(steps, 110)])
        if rows:
            parts.append(_table(["Outcome", "Run", "Input", "Output", "Steps"], rows))

    parts += [
        "<h2>Secrets and personal data found</h2>",
        (_table(["Kind", "Items found"], [[_e(k), f"{v:,}"] for k, v in sorted(safety.counts.items())])
         if safety.total else "<p>None of the patterns the scrubber looks for were found.</p>"),
        "<div class=\"note\"><b>Limits.</b> The scrubber is pattern-based: it finds keys, emails, phone numbers, card numbers and some ID "
        "numbers, but not names, addresses or personal details written as normal text.</div>",
        "<h2>Method and limits</h2><ul>",
        "<li>Outcomes are decided from what the trace records: errors, feedback, and (if given) a named step that must succeed with a "
        "matching result. The report cannot judge whether the wording of an answer is true.</li>",
        "<li>&ldquo;Candidate&rdquo; means the trace shows no evidence either way. A person should look at examples before drawing conclusions.</li>",
        "<li>The evidence rule applies to every run in the file. Use one file per kind of task.</li>",
        "<li>Scores are hand-set weights, not learned from outcomes.</li></ul>",
        f"<footer>tracetune {_e(__version__)} &middot; open source, Apache-2.0</footer>",
        "</main></body></html>",
    ]
    return "".join(parts)
