# Changelog
All notable changes go here. Format: Keep a Changelog; versions follow SemVer.

## [Unreleased]

## [0.1.7]
- New: `tracetune report` builds a self-contained HTML audit report: outcomes (confirmed, unsupported, verification failed, tool failure), tools that fail, repeated tasks, scrubbed examples, and counts of secrets and personal data found
- The report makes no network requests, contains no scripts, escapes all trace text, scrubs examples, and has a strict content policy; `--no-examples` leaves out all wording
- A public sample report built from synthetic data (`scripts/make_sample_report.py`)

## [0.1.6]
- New: `tracetune build --require-evidence STEP=TEXT` keeps only runs whose success is confirmed by a successful step (checked before dedup), so an unsupported "done" can no longer beat an honest stop or a confirmed run
- New: `--eval-out FILE` writes the runs that failed the check, to use as evaluation cases instead of discarding them
- The idea and the test pack come from a community tester on AI Lounge
- Fix: no traceback when output is piped to a program that closes early, for example `tracetune build ... | head`

## [0.1.5]
- Fix: `tracetune import langfuse` now reads the current Langfuse download shape (`{observations, scores}` with no top-level trace). It was skipped as an unrecognized record. Reported by a tester

## [0.1.4]
- New: `tracetune scrub` redacts API keys and tokens, emails, phone numbers, card numbers and some ID numbers from traces. Reports show counts only, never the matched values
- New: `tracetune scrub --check` exits 1 if anything would be redacted (for CI), and `tracetune build --scrub` scrubs while building
- Pattern-based: names, addresses and free-text personal details are not detected

## [0.1.3]
- New (beta): `tracetune import langfuse` converts a Langfuse JSON/JSONL export into tracetune traces. File-based: no network, no Langfuse keys needed
- Importer maps tool observations to steps, ERROR levels to failed steps and failed runs, and a named score to thumbs feedback (`--feedback-score`, `--positive-at`, `--negative-at`)
- Output is validated with the same checks as `tracetune build`

## [0.1.2]
- Security: `ingest` now has bearer-token auth (`INGEST_TOKEN`), refuses to listen on a non-loopback address without it, has request/connection timeouts, a storage cap (`MAX_FILE_BYTES`), owner-only trace files, and validates field types
- Security: Docker images run as non-root; compose publishes the collector on 127.0.0.1 only; systemd unit hardened
- tracetune: strict input validation with clear line-numbered errors (no more tracebacks on malformed traces)
- Packaging: PyPI metadata, license file, single-source version, trusted-publishing release workflow
- Removed the committed `bin/ingest` binary; `bin/` is now git-ignored
- CI: Go tests, Python 3.10-3.12 matrix, Dependabot

## [0.1.1]
- tracetune: dedup now happens after scoring and keeps the best run per input (`--dedup best|none`)
- tracecore: only drops invalid lines and exact duplicate lines
- scripts/demo.sh and `make demo`: 60-second Python-only demo
- toy agent for generating practice traces; docs and learn handbook
- website: browser playground and technical documentation (lectures 1 and 2)

## [0.1.0]
- tracetune: JSONL traces to scored, filtered chat-format dataset
- tracecore (Rust): streaming dedup
- ingest (Go): HTTP trace collector
- Astro website, Docker Compose, CI
