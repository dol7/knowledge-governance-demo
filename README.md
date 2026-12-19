# Knowledge Hub: governed knowledge and search (prototype)

A prototype of a governed knowledge platform for a health plan's member-service team. It turns source documents into structured, approved knowledge units, and lets each role search only the knowledge it may read, with a citation to the approved unit.

All data is made up. No real member, provider or claims data is used.

## Live demo

- UI: https://knowledge-hub-ui.onrender.com
- API: https://knowledge-hub-api-dbyi.onrender.com (interactive docs at `/docs`, health at `/health`)

Free Render instances sleep when idle: the first request can take about 50 seconds. Open `/health` on the API and the UI a minute before presenting. A small rate limit applies (see "Demo rate limit").

Deployed check (2026-12-19, commit 91e4266): all 11 UI pages load against the live API; the scenario passed 54 of 54 checks in one run (35 model calls, about 36 seconds).

## Demo script (about 5 minutes)

1. **Reset demo** page: one click, back to the starting state.
2. **Scenario** page (first page): the "Rx pricing disclaimer" case from three documents and three wordings to one approved unit. Step through it, or "Run the whole scenario" to see every check, tagged by who decides (AI decides, AI recommends, human only).
3. **Search**: as Tasha, ask "Rx pricing disclaimer": one unit, cited, word for word, with its checks under "How this answer was found". Switch to Leo: the same question is declined; his knowledge base doesn't hold it. Tick "Also show what the other channel would get": member chat gets the same unit and hash.
4. **Approvals**: try to publish the legal line as the author (refused by the API), then as Dana (Legal). After scenario step 12, Dana resolves the conflict between two approved wordings: she keeps one, and the other is withdrawn.
5. **Gap queue**: "Sort questions" splits unanswered questions into answered now, held in another knowledge base, and real gaps; the gaps cluster into one proposed unit for the author, never published by the model.
6. **Drift**: "Change the source line", then "Run drift check now"; the old approved version keeps serving with an "Under review" badge while the fix goes to the approver.
7. **Evals**: counts, not percentages: search log, golden set, zero-tolerance checks, and the judges scored by TPR/TNR.

## Run locally

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env   # add ANTHROPIC_API_KEY and GEMINI_API_KEY
.venv/bin/uvicorn api.main:app --port 8000                       # API, docs at /docs
cd ui && API_URL=http://localhost:8000 ../.venv/bin/streamlit run app.py   # UI
```

The UI is a thin client. Every rule, including who may approve what, is checked by the API; picking another person in the UI only shows the API refusing.

| Page | What it shows |
|---|---|
| Scenario | The brief's scenario step by step: one disclaimer in three documents with three wordings becomes one approved unit, cited in every channel, revised once. Each step says who decides (AI decides / AI recommends / Human only) and shows its checks |
| Search | Role switch (pharmacy advocate, insurance advocate, member chat); answers with citation, version, effective date, approver, evidence label and "Under review" badge; one decline message, or "Approved wording withdrawn: follow the escalation procedure." when the only answer is withdrawn or expired wording; a "How this answer was found" panel (plan, iterations, checks: in scope, approved and in date, verbatim hash matched, evidence sufficient, no conflict); access request |
| Member chat | The member-facing channel: approved wording and the citation only |
| Author | Ingest a seeded document; accept, edit or reject each proposal with a reason; possible duplicates |
| Approvals | Legal queue, revisions from source changes, conflicts, versions to retire |
| Gap queue | Unanswered questions, grouped; repeated ones drafted into one proposal for the author |
| Drift | Source change, expiry, version history |
| Access | Requests to read another knowledge base; only the admin decides |
| Evals | Check counts, labelled failure taxonomy, judge TPR/TNR with confusion matrices, traces |
| Audit log | Append-only log of every action |
| Reset demo | Rebuild from seed data; load the conflict fixture |

Tests: `python -m pytest`. Tests that call live models (a few cents) run only when both API keys are set; otherwise they are skipped.

## Name guard

This repo blocks a list of terms (kept outside the repo) in file contents, file names, commit messages and history.

- Local: run `scripts/install-hooks.sh` once, and put the terms, one per line, in `~/.config/kgd/blocked_terms`.
- CI: the `name-guard` workflow reads the terms from the `BLOCKED_TERMS` repository secret. If no terms are configured, it fails closed.

## Demo rate limit

The public demo has a small in-memory limit per client IP (`api/ratelimit.py`): 30 requests a minute on endpoints that call a model, 3 per 10 minutes on `/scenario/run` and `/eval/full`, 300 a minute on everything else. `/health` is never limited. Over the limit the API returns 429 with `Retry-After`. The UI calls the API from its own server, so UI visitors share one limit, which also caps model spend. Turn it off locally with `KH_RATE_LIMIT=off`.
