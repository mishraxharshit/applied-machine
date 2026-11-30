---
layout: ../../layouts/Doc.astro
title: "Scrub secrets and personal data"
---

# Scrub secrets and personal data

<p class="lead">Traces carry real user data. Run the scrub step before a trace reaches a dataset, a trainer or a shared file.</p>

<div class="callout caution"><strong>It is pattern-based, so it is not a guarantee.</strong> It finds data with a recognizable shape, such as keys, emails and phone numbers. It does <strong>not</strong> detect names, street addresses, or personal details written in ordinary sentences. Always review the output before you train or share it.</div>

## Scrub a file

```bash
tracetune scrub traces.jsonl --out clean.jsonl
```

```text
traces read    : 120
traces changed : 17
redactions     : 31
  - email: 12
  - phone: 6
  - secret: 11
  - id_number: 2
wrote          : clean.jsonl
```

The report shows counts only. A matched value is never printed or logged. `--out` must be a different file from the input, so your original is never overwritten.

## Scrub while building

```bash
tracetune build --traces traces.jsonl --out dataset.jsonl --scrub
```

## Check without writing (for CI)

```bash
tracetune scrub traces.jsonl --check
```

Exits with code 1 if anything would be redacted, and 0 if the file is clean.

## What it catches

| Category | Examples | Becomes |
|---|---|---|
| `secret` | API keys and tokens (GitHub, OpenAI-style, AWS, Slack, Google, Stripe), JWTs, `Bearer` tokens, private key blocks, passwords in URLs, `password=` style values, and any argument whose name looks like `password`, `token` or `api_key` | `[SECRET]` |
| `email` | Email addresses | `[EMAIL]` |
| `phone` | `+` international numbers, Indian 10-digit mobiles, US style `(415) 555-2671` | `[PHONE]` |
| `card` | 13 to 19 digit card numbers that pass the Luhn check | `[CARD]` |
| `id_number` | Aadhaar-style (spaced), PAN-style, US SSN-style | `[ID_NUMBER]` |

It scrubs the input, output, error, and every step's arguments, result and error. Trace ids, step names, numbers and feedback are left untouched. Running it twice changes nothing the second time.

## What it does not catch

- Names, addresses and other personal details written as normal text
- IP addresses
- Anything that looks like ordinary data, such as a 10-digit order number that starts with 1 to 5
- Secrets with no recognizable shape or label

For sensitive data, combine scrubbing with a human review of a sample, and keep trace files off shared drives.
