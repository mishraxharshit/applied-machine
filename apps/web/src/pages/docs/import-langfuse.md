---
layout: ../../layouts/Doc.astro
title: "Import from Langfuse"
---

# Import from Langfuse

<p class="lead">Convert a Langfuse export into tracetune traces, then build a training dataset from it. This importer reads files you exported yourself. It does not connect to Langfuse and never needs your keys.</p>

<div class="callout caution"><strong>Beta.</strong> Built from Langfuse's public API reference and tested on synthetic exports. Real exports vary, so please report anything that does not convert. An OpenTelemetry importer is planned.</div>

## Export your data

Either of these works:

- **One trace:** open it in Langfuse and click **Download JSON**. Both the current shape (`{observations, scores}`) and the older one with a `trace` wrapper are accepted.
- **Many traces:** use the export button on the traces or observations table and choose **JSONL**.

## Run the import

```bash
tracetune import langfuse export.jsonl --out traces.jsonl
tracetune build --traces traces.jsonl --out dataset.jsonl
```

```text
imported : 42  -> traces.jsonl
skipped  : 3
  - no_input: 2
  - unrecognized_record: 1
next     : tracetune build --traces traces.jsonl --out dataset.jsonl
```

Files over 512 MiB must be exported as `.jsonl`, which is read line by line.

## How Langfuse data is mapped

| Langfuse | tracetune |
|---|---|
| Trace `input` and `output` (or the root observation's) | `input` and `output`. Chat messages become the last user message and the last assistant reply. |
| Observations of type `TOOL` | `steps`, in time order, with `name`, `args` and `result` |
| An observation with level `ERROR` | A failed step, or a failed run if it is the root observation |
| A score named `user-feedback`, `feedback` or `thumbs` | `feedback` of `1` or `-1` |

## Tell it about your scores

Langfuse has no fixed name for a thumbs score, so tell the importer yours:

```bash
tracetune import langfuse export.jsonl --out traces.jsonl \
  --feedback-score stars --positive-at 4 --negative-at 2
```

| Option | Default | Meaning |
|---|---|---|
| `--feedback-score NAME` | `user-feedback`, `feedback`, `thumbs` | Score names to read as feedback. Repeat to add more. |
| `--positive-at` | `1` | A numeric score at or above this is a thumbs-up. |
| `--negative-at` | `0` | A numeric score at or below this is a thumbs-down. Scores in between are ignored. |
| `--tool-types` | `TOOL` | Comma-separated observation types that count as tool calls. |

Boolean scores map `true` to thumbs-up and `false` to thumbs-down. Categorical scores such as `good` or `thumbs up` are understood too. If a trace has several matching scores, the latest wins.

## Limits

- Only traces with an input are imported. Others are counted under `skipped`.
- Scores that belong to a session or experiment rather than one trace are ignored.
- Big inputs or outputs that Langfuse left out of a download cannot be recovered.
