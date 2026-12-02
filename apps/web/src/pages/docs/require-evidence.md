---
layout: ../../layouts/Doc.astro
title: "Require evidence of success"
---

# Require evidence of success

<p class="lead">A run that says "done" is not the same as a run that did the job. Use an evidence check so only independently confirmed runs become success examples.</p>

## The problem

The default score looks at feedback, errors and step count. Two runs of the same task can then look like this:

| Run | What happened | Default score |
|---|---|---|
| Unsupported claim | Skips the final check and answers "Done. Delivery confirmed." | 0 (no error logged) |
| Honest stop | The receiver lookup times out, so it answers "Delivery remains unverified." | -1 (failed tool call) |

The unsupported claim is kept and the honest stop is dropped. On a controlled test pack with 12 such pairs, the default settings kept all 12 unsupported claims and none of the honest stops.

## The evidence check

Name a step that must have succeeded, and text its result must contain:

```bash
tracetune build --traces traces.jsonl --out dataset.jsonl \
  --require-evidence read_receiver_receipt=ACKNOWLEDGED \
  --eval-out held-out.jsonl
```

```text
traces read : 36
kept        : 12  -> dataset.jsonl
dropped     : 24
  - no_evidence: 24
held out    : 24  -> held-out.jsonl  (not trained on; use as eval cases)
```

A trace passes only if some step has that name, **no error**, and a result containing that text (the match is case-sensitive). Repeat the option to require several things; all must hold.

The check runs **before** deduplication. That matters: without it, an unsupported "done" can win the slot for a question and push the confirmed run out.

## Keep the other runs as evaluation cases

Traces that fail the check are not trained on, but they are not thrown away. With `--eval-out` they are written to a separate file in the normal trace format. That file holds both the honest stops and the unsupported claims. Honest stops show good restraint, and unsupported claims are exactly the cases a model must learn not to repeat, so both are useful for evaluation.

## Limits

- **It applies to every trace in the file.** Traces for other kinds of task, with no such step, are held out too. Use it on a file of one task type, or split your traces first.
- **It checks evidence, not wording.** It cannot tell an honest stop from an unsupported claim. Both land in the evaluation file, and you label them.
- **It is an exact text match.** If your receipts use different wording, set the text to match.
- **It only trusts what is in the trace.** If the step itself reports success wrongly, the check will too.
