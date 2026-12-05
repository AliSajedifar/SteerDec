# Contributing to SteerDec

Follow the [maintainer guide](docs/public/DEVELOPMENT.md) to add a grouping summary in a disposable copy and verify it through the ordinary CLI. Find the producer and its dependencies in the [route registry](config/routes.json). The project-owned material is licensed under [Apache-2.0](LICENSE). Preserve existing attribution and identify third-party material contributed under separate terms.

- Put public onboarding prose in `README.md` and `docs/public`; keep configuration examples small, explicit, and free of credentials/private paths.
- Treat `components` as independent authenticated producers. Preserve each manifest/reader contract; do not deduplicate by import search or silently change the default lineage.
- Keep original frozen inputs/results and any active scientific task untouched. The full internal handoff is maintained separately from public documentation and is excluded from export.
- Check documented commands against actual parsers and consumers. `tools/steerdec.py list`, `inspect` and `check-assets` are file-only; producer `run`, admission and finalization are not generic smoke tests.
- Update the positive list in `config/public-files.json` for every new public file. Build a new source archive outside the source tree, verify member hashes and links in a clean extraction, and record what was exercised versus source-checked.

Use proportionate checks for the affected code/docs. Do not change scientific prompts, objectives, seeds, budgets, input semantics or frozen identities as an onboarding fix. Preserve unknown observations and original failure evidence. No publication, history rewrite, or scientific rerun is implied by a contribution.
