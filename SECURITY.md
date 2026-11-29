# Security Policy

## Reporting a vulnerability

Please do **not** open a public issue. Use GitHub's private reporting: go to the repository's
**Security** tab and click **Report a vulnerability**. We aim to acknowledge reports within
3 working days.

## Supported versions

Only the latest release receives security fixes while the project is pre-1.0.

## Scope notes

- `services/ingest` accepts data over HTTP. By default it listens on `127.0.0.1` only. It
  refuses to start on any other address unless `INGEST_TOKEN` is set (clients then send
  `Authorization: Bearer <token>`). If agents connect from other machines, put it behind a
  TLS reverse proxy. It does not terminate TLS itself.
- Trace files are created owner-only (`0600`) and capped at 1 GiB by default
  (`MAX_FILE_BYTES`, `0` = unlimited).
- Production traces may contain personal data. Scrub or anonymize before training. Never
  commit trace files: `data/` is git-ignored.
- `tracetune` has zero runtime dependencies, which keeps its supply-chain surface small.
