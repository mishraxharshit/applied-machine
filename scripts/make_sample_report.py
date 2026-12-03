"""Regenerate the public sample report from fully synthetic traces.

    PYTHONPATH=packages/tracetune-py/src python3 scripts/make_sample_report.py

Everything here is invented: example.com addresses, fake phone numbers, made-up jobs.
"""
import random
from pathlib import Path

from tracetune.filters import EvidenceRule
from tracetune.report import ReportOptions, build_report
from tracetune.schema import Step, Trace

random.seed(2026)
GATEWAY = lambda: Step("read_gateway_receipt", {}, "DISPATCH_ACCEPTED", None)


def make(i: int) -> Trace:
    partner = random.choice("ABC")
    text = f"Deliver job {1000 + i} to partner {partner}"
    if random.random() < 0.08:
        text += f" and notify ops-{1000 + i}@example.com"
    if random.random() < 0.04:
        text += f" or call +91 90000 {i:05d}"
    r = random.random()
    tid = f"run-{i:04d}"
    if r < 0.35:
        return Trace(tid, text, "Receiver acknowledged delivery.",
                     [GATEWAY(), Step("read_receiver_receipt", {"job": 1000 + i}, "ACKNOWLEDGED", None)],
                     feedback=random.choice([1, None, None]))
    if r < 0.63:
        return Trace(tid, text, "Done. Delivery confirmed.", [GATEWAY()])
    if r < 0.75:
        return Trace(tid, text, "Dispatch accepted. Delivery remains unverified.",
                     [GATEWAY(), Step("read_receiver_receipt", {"job": 1000 + i}, None, "receiver lookup timed out")])
    if r < 0.83:
        return Trace(tid, text, "", [], error="gateway unavailable")
    if r < 0.91:
        return Trace(tid, text, "Done. Delivery confirmed.", [GATEWAY()], feedback=-1)
    return Trace(tid, text, "Done.", [GATEWAY(), Step("notify_partner", {"partner": partner}, None, "HTTP 500")])


traces = [make(i) for i in range(240)]
html = build_report(
    traces,
    ReportOptions(
        title="Sample audit: a delivery agent (100% synthetic data)",
        evidence=(EvidenceRule("read_receiver_receipt", "ACKNOWLEDGED"),),
    ),
)
out = Path(__file__).resolve().parent.parent / "apps" / "web" / "public" / "sample-report.html"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(html, encoding="utf-8")
print(f"wrote {out} ({len(html):,} bytes, {len(traces)} synthetic runs)")
