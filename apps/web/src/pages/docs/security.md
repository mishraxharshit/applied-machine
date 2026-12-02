---
layout: ../../layouts/Doc.astro
title: "Security"
---

# Security

<p class="lead">Traces often contain personal data, so the collector and the tools are locked down by default.</p>

## The collector

`services/ingest` accepts traces over HTTP. These settings control it:

| Setting | Default | Meaning |
|---|---|---|
| `ADDR` | `127.0.0.1:8080` | Listen address. Any non-loopback address requires a token. |
| `INGEST_TOKEN` | unset | If set (16+ characters), clients must send `Authorization: Bearer <token>`. |
| `MAX_FILE_BYTES` | 1 GiB | Stop accepting traces at this file size. `0` means unlimited. |
| `INGEST_ALLOW_NO_AUTH` | unset | `true` allows a non-loopback address with no token. Use only if something else protects the port. |

<div class="callout caution"><strong>No TLS.</strong> The collector does not terminate TLS. If agents connect from other machines, run it behind a TLS reverse proxy.</div>

## Your data

- Trace files are created readable by their owner only, and capped in size.
- Trace contents are never written to logs.
- `data/` is git-ignored. Never commit trace files.
- Run [`tracetune scrub`](../scrub-data/) before you train or share a dataset. It redacts secrets and obvious personal data, but not names or addresses, so review the output.

## The tools

- `tracetune` has no runtime dependencies, which keeps its supply-chain surface small.
- Malformed input stops with the file and line number instead of a stack trace.
- The Docker images run as a non-root user.

## Report a vulnerability

Do not open a public issue. Open the repository's **Security** tab and choose **Report a vulnerability**. We aim to acknowledge reports within 3 working days. While the project is before 1.0, only the latest release receives fixes.
