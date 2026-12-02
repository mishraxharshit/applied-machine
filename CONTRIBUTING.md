# Contributing

Thanks for helping. Small, focused pull requests are easiest to review.

## Where to talk
Please keep conversations on GitHub, so everyone can see them and nothing gets lost in a private inbox.

| You want to | Go to |
|---|---|
| Ask a question, share a result, float an idea | [Discussions](https://github.com/mishraxharshit/applied-machine/discussions) |
| Report a bug, or a trace that is scored or imported wrongly | [Issues](https://github.com/mishraxharshit/applied-machine/issues/new/choose) |
| Propose a code change | A pull request (open an issue first for anything big) |
| Report a security problem | The repository's **Security** tab, never a public issue |

## Sharing data safely
Never post real user data, credentials or private logs, in an issue, a pull request or a discussion. Use synthetic or fully redacted examples. `tracetune scrub` removes secrets and obvious personal data, but it cannot catch names or addresses, so review before you share. Small test fixtures are welcome in a pull request under `packages/tracetune-py/tests/`.

## Setup
```bash
bash scripts/doctor.sh     # see what you have
make install            # venv + builds
make test
```

## Workflow
1. Open an issue first for anything big, so we agree on direction.
2. Fork, create a branch (`feat/importer-langfuse`), make your change.
3. Add or update tests. A change without a test is hard to trust.
4. Run `make test`. CI must be green.
5. Open a PR using the template.

## Style
- Python: type hints, small functions, errors that say what to fix.
- Go: `gofmt`, `go vet`. Rust: `cargo fmt`, `cargo clippy`.
- Commits: short imperative subject ("add langfuse importer").

## Licensing
By contributing you agree your work is licensed under Apache-2.0.
