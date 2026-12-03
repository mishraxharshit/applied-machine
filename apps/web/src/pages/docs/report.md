---
layout: ../../layouts/Doc.astro
title: "Audit report"
---

# Audit report

<p class="lead">One command turns a file of agent runs into a self-contained report you can read, keep, or hand to a colleague. It runs on your machine.</p>

<p><a href="../../sample-report.html">Open a sample report</a> (built from fully synthetic data).</p>

## Build a report

```bash
tracetune report --traces runs.jsonl --out report.html \
  --require-evidence read_receiver_receipt=ACKNOWLEDGED \
  --title "Delivery agent, November"
```

Open `report.html` in any browser. Without `--require-evidence` the report still shows errors, tool failures and repeated tasks, but it cannot separate confirmed runs from unsupported ones.

## What is in it

| Section | What it tells you |
|---|---|
| What the data shows | The main findings in plain sentences |
| Runs by outcome | Confirmed, looks successful with no evidence, verification failed, tool failure, thumbs-down, crashed |
| What would be kept for training | How many runs survive scoring and deduplication, and why the rest were dropped |
| Tools that fail | Which tools fail most, and how often |
| Most repeated tasks | Which kinds of task dominate, and how many of them went well |
| Examples | A few runs per outcome, scrubbed and shortened |
| Secrets and personal data found | Counts only, never the matched values |

## Safe to open and share

- **No network.** The file makes no requests and contains no scripts. It also carries a strict content policy, so a browser will refuse to run script even if something slipped in.
- **Untrusted text is escaped.** Anything copied from a trace is shown as text, never as page code.
- **Examples are scrubbed.** Emails, phone numbers, keys and similar patterns are replaced before they are shown. The scrubber cannot catch names or addresses, so read the examples before sharing.
- **Counts only.** Add `--no-examples` to leave out all example runs and task wording.

## Limits

- It reports what the trace records: errors, feedback, and a named step that must succeed. It cannot judge whether the words of an answer are true.
- "Candidate" means the trace shows no evidence either way. A person should look at examples before drawing conclusions.
- The evidence rule applies to every run in the file, so use one file per kind of task.
- Scores are hand-set weights, not learned from outcomes.
