# Knowledge Hub: governed knowledge and search (prototype)

A prototype of a governed knowledge platform for a health plan's member-service team. It turns source documents into structured, approved knowledge units, and lets each role search only the knowledge it may read, with a citation to the approved unit.

All data is made up. No real member, provider or claims data is used.

## Name guard

This repo blocks a list of terms (kept outside the repo) in file contents, file names, commit messages and history.

- Local: run `scripts/install-hooks.sh` once, and put the terms, one per line, in `~/.config/kgd/blocked_terms`.
- CI: the `name-guard` workflow reads the terms from the `BLOCKED_TERMS` repository secret. If no terms are configured, it fails closed.
