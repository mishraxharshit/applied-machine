# Applied Machine

Open-source tools that turn your AI agent's production traces into a better model.

[![PyPI](https://img.shields.io/pypi/v/tracetune)](https://pypi.org/project/tracetune/)
[![CI](https://github.com/mishraxharshit/applied-machine/actions/workflows/ci.yml/badge.svg)](https://github.com/mishraxharshit/applied-machine/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

> Working name. Early stage (pre-1.0). The tools below work today; training, evaluation and safe release are planned, not built. Everything marked Planned is a plan, not a promise of a date.

![tracetune turns 8 sample runs into 4 clean training examples and says why it dropped the other 4](docs/assets/terminal-build.svg)

*Real output, not a mock-up: `tracetune build` on the sample traces in this repo.*

### Why scoring alone is not enough

A run that says "done" is not always a run that worked. Here the same 3 runs are filtered twice. By default the unsupported "Delivery confirmed" is kept; with an evidence check, only the run whose receiver acknowledgment is on record is kept, and the other two go to an evaluation file instead of being thrown away.

![Same three runs: the default keeps the unsupported claim, the evidence check keeps the confirmed run](docs/assets/terminal-evidence.svg)

## What works today, and what does not

| Capability | Status |
|---|---|
| Load traces from JSONL, with line-numbered errors | Works |
| Score runs, keep the best per identical question, export a chat-format dataset | Works |
| Audit report as a single HTML file (`tracetune report`) | Works. [Sample report](apps/web/public/sample-report.html), synthetic data |
| Evidence check before training (`--require-evidence`, `--eval-out`) | Works, opt-in |
| Scrub secrets and obvious personal data (`tracetune scrub`) | Works. Pattern-based: names and addresses are **not** detected |
| Import a Langfuse export | Beta. Tested on synthetic data only |
| Trace collector (Go) | Works. Localhost-only and token-protected by default |
| Large-file preprocessing (Rust) | Works |
| OpenTelemetry import | Planned |
| Grouping near-duplicate questions | Planned |
| Training, before/after evaluation, release checks | Planned |



## Try it in 60 seconds (Python only)

```bash
git clone https://github.com/mishraxharshit/applied-machine
cd applied-machine
make demo
```

This generates 60 messy fake agent traces (retries, wrong answers, crashes), scores them, keeps the best run per question, and writes a training dataset to `data/demo_dataset.jsonl`.

## Use it on your own traces

```bash
pip install tracetune
tracetune build --traces my_traces.jsonl --out dataset.jsonl
```

Latest development version, straight from GitHub:

```bash
pip install "git+https://github.com/mishraxharshit/applied-machine#subdirectory=packages/tracetune-py"
```

Your traces must follow [the trace format](docs/trace-format.md) (one JSON object per line). A run that says "done" is not always a run that worked: `--require-evidence read_receiver_receipt=ACKNOWLEDGED` keeps only runs with confirmed success and sends the rest to `--eval-out` ([guide](apps/web/src/pages/docs/require-evidence.md)). Traces hold real user data: run `tracetune scrub traces.jsonl --out clean.jsonl` first (it catches keys, emails, phone numbers and card numbers, not names or addresses; see [the guide](apps/web/src/pages/docs/scrub-data.md)). Coming from Langfuse? Export your traces and run `tracetune import langfuse export.jsonl --out traces.jsonl` (beta, see [the guide](apps/web/src/pages/docs/import-langfuse.md)). An OpenTelemetry importer is next; until then, other sources need a small conversion script.

Useful flags:

| Flag | Meaning |
|---|---|
| `--min-score 0.5` | keep only traces scoring at least this (default 0.0) |
| `--dedup best` | keep the highest-scoring run per identical input (default) |
| `--dedup none` | keep every run, duplicates included |

## How it fits together

```
agent --> ingest (Go) --> tracecore (Rust) --> tracetune (Python) --> dataset --> train --> eval --> promote
                                                [works today]         [roadmap: train, eval, promote]
```

| Path | Language | Role |
|---|---|---|
| `packages/tracetune-py` | Python | score, filter, dedup, export training data |
| `crates/tracecore` | Rust | fast cleanup of huge files (invalid and exact-duplicate lines) |
| `services/ingest` | Go | HTTP collector for traces |
| `examples/toy-agent` | Python | generates practice traces |
| `apps/web` | Astro | project website |

## Full local stack

```bash
bash scripts/doctor.sh     # which tools you have
make test                  # Python, Go and Rust checks
make up                    # docker compose: collector on 127.0.0.1:8080 (localhost only)
```

Send a trace:

```bash
curl -i -X POST localhost:8080/v1/traces -d '{"trace_id":"a","input":"hi","output":"hello"}'
```

### Security of the collector

Traces often contain personal data, so the collector is locked down by default.

| Setting | Default | Meaning |
|---|---|---|
| `ADDR` | `127.0.0.1:8080` | listen address. Anything non-loopback requires a token |
| `INGEST_TOKEN` | unset | if set (16+ chars), clients must send `Authorization: Bearer <token>` |
| `MAX_FILE_BYTES` | 1 GiB | stop accepting traces at this file size (`0` = unlimited) |
| `INGEST_ALLOW_NO_AUTH` | unset | `true` allows a non-loopback address with no token (only if something else protects the port) |

It does not terminate TLS. If agents connect from other machines, run it behind a TLS reverse proxy. See [SECURITY.md](SECURITY.md).

## New here?

Read the [docs](docs/README.md) and the [learn notes](docs/learn/05-failures-and-wins.md). It explains everything from zero, and you do not need a degree or experience. See also [CONTRIBUTING.md](CONTRIBUTING.md).

## Roadmap

- [x] v0.1: traces to scored, deduplicated, chat-format dataset
- [ ] v0.2: Langfuse and OpenTelemetry importers
- [ ] v0.3: LoRA training recipe on a small model, with before/after report
- [ ] v0.4: promote or reject with regression checks

License: Apache-2.0.
