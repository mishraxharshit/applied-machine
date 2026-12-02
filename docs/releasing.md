# Release checklist

Docs ship with the code. A release is not done until these are ticked.

- [ ] Bump `__version__` in `packages/tracetune-py/src/tracetune/__init__.py`. This is the only
      place the version lives (`pyproject.toml` and the docs badge both read it).
- [ ] Move the `[Unreleased]` notes in `CHANGELOG.md` under the new version.
- [ ] For every user-visible change, update the matching page in `apps/web/src/pages/docs/`.
- [ ] Any feature that is not built yet is marked **Planned**, never described as working.
- [ ] Add or update a diagram if the architecture changed.
- [ ] `make verify` prints READY TO PUSH (it checks the version line, the changelog, Node 22, the website build step and the tests).
- [ ] `cd apps/web && npm run build` succeeds.
- [ ] Open a PR and merge it. CI must be green.
- [ ] Tag the release: `git tag tracetune-vX.Y.Z && git push --tags`.
      The `publish-pypi` workflow tests, builds and uploads to PyPI (trusted publishing, no stored token).
      It refuses to publish if the tag does not match `__version__`.
- [ ] Check https://pypi.org/project/tracetune/ and try `pip install tracetune` in a clean venv.
