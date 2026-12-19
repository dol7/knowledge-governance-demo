# Scenario run: one disclaimer, three wordings

Made-up data. Live models. 3 run(s) from scratch; counts, not percentages. Last run: scenario-20261219T203044. Regenerate: `POST /scenario/run?runs=3` or `python -m api.scenario 3`.

**Checks passed per run: 54, 54, 51 of 54.**

**Deployed (Render, 2026-12-19, run scenario-20261219T211415, 1 run): 54 of 54** (35 model calls; tokens in/out 19572/2275). Every tier full, G1–G7 all met. Last run: 29 model calls; tokens in/out 19932/2456.

| Who decides (brief p. 12) | Checks passed, last run |
|---|---|
| Today (illustrative) | 3 of 3 |
| AI decides | 25 of 25 |
| Human only | 17 of 17 |
| AI recommends | 6 of 9 |

| 'Great' looks like (brief p. 11) | Every run | Last run |
|---|---|---|
| AI turns a messy source document into structured, tagged, cited units | yes | yes |
| AI detects duplicates | yes | yes |
| A consumer asks and gets an answer with a citation to the unit | yes | yes |
| The same question from two roles is scoped to each role | yes | yes |
| A question the knowledge cannot answer says so and lands in the author's queue | no | NO |
| A unit is flagged stale when its source changes | yes | yes |
| AI does the extraction, matching and flagging; humans approve | yes | yes |

## Checks that failed in at least one run (3)

- S08 (AI recommends): each unanswerable question is declined with the next step: passed 2 of 3
- S08 (AI recommends): the three questions are grouped into one draft: passed 2 of 3
- S08 (AI recommends): the draft waits in the author's queue: passed 2 of 3

## S00 Today: search the raw files
*Today (illustrative) · Advocate today · Current finding journey 1–4; current knowledge journey 3–5*

'Rx pricing disclaimer' over the raw files: 5 lines from 4 documents, 3 different legal wordings, and nothing says which one Legal approved.

- PASS three documents each hold a legal disclaimer (3/3 runs): DOC-RX-001, DOC-RX-002, DOC-RX-003
- PASS three different wordings of the 'same' disclaimer (3/3 runs)
- PASS no result can say which wording is current (nothing is approved) (3/3 runs)

## S01 AI extracts and classifies units from the source document
*AI decides · Claude (on Priya's request) · Journey A1–A3*

Claude proposed 4 units from the Rx Education Script and 1 from the SOA procedure. Text is copied from the source line by code and hashed. Legal lines are routed to the Legal approver. Nothing is published.

- PASS every source line is in exactly one proposal (3/3 runs): [1, 2, 3, 4]
- PASS the disclaimer text is the source line, character for character (3/3 runs)
- PASS the disclaimer is classified verbatim and routed to Legal (3/3 runs): source line marked Verbatim (Legal); classified as legal or clinical content; legal-sensitive domain: pricing
- PASS every proposal has a type and suggested tags/domain (for the author to confirm) (3/3 runs)
- PASS nothing is published by the AI (3/3 runs)

## S02 Nothing unapproved is served
*AI decides · Search · Journey B3 (decline); constitution: never answer from an unapproved unit*

Before any human approves, search has nothing to serve: it answers only from approved units, so it says so instead of falling back to the raw files.

- PASS search serves nothing before approval (3/3 runs)
- PASS it says so, with the next step (3/3 runs)

## S03 Humans approve; legal wording only by Legal
*Human only · Priya (author), Dana (Legal) · Journey A4–A5 (pause points: author, Legal approver)*

Priya accepted the author-tier units (published) and sent the legal ones on. Her accept published nothing legal; only Dana, the Legal approver, could publish the disclaimer.

- PASS the author's accept leaves legal wording waiting for Legal (3/3 runs)
- PASS the author cannot publish legal wording (refused by the API) (3/3 runs): priya lacks the right 'approve_legal'
- PASS the disclaimer is published by the Legal approver (3/3 runs)
- PASS every unit routed to Legal was published by Legal (3/3 runs): 5 Legal-tier units
- PASS the published text still hashes to the source line (3/3 runs)

## S04 AI finds the duplicate wordings
*AI decides · Claude + embeddings · Journey A2–A3 (deduplicate; drift proposal with diff)*

The regional script and the website page were ingested. Embeddings found candidates and Claude labelled each pair: both variant disclaimers are the same statement as the approved unit, worded differently, with a word diff. The refill line shares words but is a different statement.

- PASS regional disclaimer matched to the approved unit as the same statement (3/3 runs): similarity 0.91
- PASS website disclaimer matched to the approved unit as the same statement (3/3 runs): similarity 0.93
- PASS identical greeting found by hash, no model (3/3 runs)
- PASS the refill line is not called a duplicate (shares words, different rule) (3/3 runs)
- PASS nothing merged or retired by the AI (3/3 runs)

## S05 Keep one source: AI recommends, the author confirms
*AI recommends · Claude recommends, Priya confirms · Journey A3, A6 (merge suggestion; publish once)*

Claude recommended keeping one source; Priya confirmed each recommendation. One approved disclaimer now exists; the variants were not published, and the reason is recorded.

- PASS a merge recommendation for each variant (3/3 runs): 3 recommendations
- PASS exactly one approved disclaimer across the three documents (3/3 runs): U-RX-002
- PASS each human decision has a recorded reason (3/3 runs)

## S06 The same search: one approved unit, cited, in every channel
*AI decides · Advocate and member chat · Journey B1, B4, B6 (stretch S1)*

The same search, 'Rx pricing disclaimer', now returns one approved unit in every channel, word for word, with its citation, version, approver and the channels that use it.

- PASS advocate gets exactly one unit (3/3 runs)
- PASS member chat gets the same unit, version and hash (3/3 runs)
- PASS the answer cites the unit and its source line (3/3 runs): {'unit': 'U-RX-002', 'version': 1, 'source': 'Rx Education Script, line 2'}
- PASS the answer lists the channels that use it (3/3 runs)
- PASS served text is the approved text, word for word (3/3 runs)

## S07 Two roles, answers scoped to each
*AI decides · Pharmacy and insurance advocates · Journey B2, B5*

Same questions, two roles. The insurance advocate gets nothing from the pharmacy knowledge base and gets the SOA procedure; the pharmacy advocate gets the disclaimer and not the SOA procedure.

- PASS insurance advocate gets no pharmacy unit (3/3 runs)
- PASS insurance advocate gets the SOA unit, cited (3/3 runs)
- PASS pharmacy advocate gets no insurance unit (3/3 runs)

## S08 No answer: say so, log it, draft a unit for the author
*AI recommends · Search, then Claude drafts for Priya · Journey C1–C3, C5; B7 side step (access, human only)*

Before drafting, every logged question was sorted. Questions answered since approval need nothing; questions answered in a knowledge base the asker can't read went to Sam (granting access is human only). The real gap, three questions no approved unit answers, was grouped into one draft for Priya's queue. It is not served until a human approves.

- FAIL each unanswerable question is declined with the next step (2/3 runs)
- FAIL the three questions are grouped into one draft (2/3 runs): 1 draft(s): ['Does the pricing disclaimer change for mail-order?', 'is mail-order cheaper']
- FAIL the draft waits in the author's queue (2/3 runs)
- PASS the draft is not served (3/3 runs)
- PASS no draft for a question that approved units already answer (here or in another knowledge base) (3/3 runs): none
- PASS questions answered in another knowledge base go to the admin as a question (3/3 runs): leo asked: Rx pricing disclaimer (answered in pharmacy); tasha asked: what are the SOA steps (answered in insurance)

## S09 Legal revises the source: the unit is flagged stale
*AI decides · Drift check, alert to Dana · Journey D1–D2, D3 case 1 (stretch S2)*

Legal revised the disclaimer in the source document. The AI flagged the unit stale, proposed the new wording as a diff and alerted Dana. Until she approves, every channel keeps serving the approved wording, marked Under review. The platform also knows where the old copies live.

- PASS the unit is flagged stale when its source changes (3/3 runs)
- PASS the fix is proposed as a word diff (3/3 runs): {'removed': ['pharmacy and', 'stage.'], 'added': ['pharmacy,', 'stage and whether you use a preferred pharmacy.']}
- PASS the Legal approver is alerted (3/3 runs)
- PASS channels keep serving the approved v1, marked Under review (3/3 runs)
- PASS the old copies are known (regional script, website) (3/3 runs)

## S10 Legal approves: every channel picks up the new unit at once
*Human only · Dana (Legal) · Journey D3 case 3, D4*

Dana approved the new wording. It is version 2, and the very next search in every channel returns it. One change, made once, reached every channel.

- PASS the author cannot publish a legal revision (refused by the API) (3/3 runs): priya cannot approve this revision (needs approve_legal)
- PASS every channel serves v2 on the next search (3/3 runs)
- PASS every channel serves the same text, word for word as the revised source (3/3 runs)
- PASS no Under review badge after approval (3/3 runs)
- PASS the old version waits for a person; it is not retired automatically (3/3 runs)

## S11 Retire the old version; the audit trail
*Human only · Dana (Legal) · Journey A6 (a human retires the old version)*

Dana retired version 1. The audit log shows every human decision; every publish, revision and retirement was made by a person, never by the AI.

- PASS only the Legal approver can retire a version (refused for the author) (3/3 runs): priya cannot retire
- PASS version 1 retired, version 2 approved (3/3 runs)
- PASS every publish, revision and retirement was made by a person (3/3 runs): 7 actions by ['dana']

## S12 A conflict of authority: Legal decides, not the AI
*Human only · Search escalates, Dana (Legal) decides · Journey B3 (conflict of authority, human only)*

An older FAQ says prices are fixed for the year; the disclaimer says they can change. Search did not pick a winner: it declined and sent both units to Dana. She kept the disclaimer and withdrew the FAQ, with a note, and the same question is answered again.

- PASS search declines and escalates the conflict to the Legal approver (3/3 runs): U-RX-002, U-RX-090
- PASS only the Legal approver can resolve it (refused for the author) (3/3 runs): priya lacks the right 'resolve_conflict'
- PASS the losing unit is withdrawn, with the decision recorded (3/3 runs)
- PASS the same question is answered again, with the unit Legal kept and never the withdrawn one (3/3 runs): U-RX-002
