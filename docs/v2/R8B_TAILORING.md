# R8B · Role-specific wording and evidence decisions

## Scope

Connected Studio resolves a selected R6 preview by turn, stable opportunity ID, exact listing fingerprint and profile head. An index hint speeds subsequent lookups and is checked against the key. A missing, closed, stale or changed listing blocks reuse. Private pasted descriptions have their own local fingerprint and do not create vacancies. Eligibility and review holds use the R5 policy. Confirmed skill fit, readiness and selected required coverage are separate. Structured skills and explicit Required or Preferred clauses count as requirements. Remaining sentences are labelled unclear. Coverage counts selected support over identified required terms, never an ATS score.

Suggestions remove an explicit first-person subject from reviewed actions or present them with an attribution label. They retain the confirmed project heading, role and qualifications. A linked measurement requires explicit confirmation of causation. A user's edit must exactly match a safe form derived from that bullet. Corrections outside that set go through fact review. Each request rebuilds the allowed forms against the server facts. The model path remains off. This limited grammar cannot verify arbitrary paraphrases or whether a student's personal attestation was true.

The browser keeps pending changes only in session memory, clears that memory on expiry and requires a checked preview after edits. Reordering moves the entire project or section, or a line within it. Reject restores the original. Omit removes the line from the document. The library is independent. An older version is viewable after withdrawal, but must pass fresh validation to become a new version. Up to 100 saved snapshots use the existing member planning state. No schema change or active-base replacement occurs.

## Offline acceptance

The fictional source read “I implemented PDF text extraction and evaluated the team’s NLP summarizer on 100 held-out documents”. The AI draft led with Document lab, labelled Team project, and accepted “Implemented PDF text extraction and evaluated the team’s NLP summarizer on 100 held-out documents.” The SDE draft led with Query lab, labelled Prototype, and edited “I implemented FastAPI endpoints and PostgreSQL indexes” to “My contribution — Implemented FastAPI endpoints and PostgreSQL indexes.” The independent observation read “Median query time changed from 120 ms to 80 ms in a local benchmark on 10,000 synthetic records”. Only the separately attested linked case allowed “As a result”. Redis stayed missing. The UI asks which project the student personally used it on.

Rejected controls include training a language model, 100% accuracy, sole authorship, production p95, serving 10,000 users, team-only Redis and swapping valid text between real project IDs. No model or hosted inference ran.

| Inputs | Lead project AI / backend | Existing whole-fact first | R8 first | Correct source | Rewrites | Unsupported admitted | Valid blocked | Redis gap |
|---|---|---|---|---|---|---|---|---|
| Original · observation | Page cloud / Query console | 2/2 | 2/2 | 2/2 | 4/4 | 0/30 | 0/8 | 2/2 |
| Original · linked | Page cloud / Query console | 2/2 | 2/2 | 2/2 | 4/4 | 0/30 | 0/8 | 2/2 |
| Reversed and renamed · observation | Cascade / Orchid | 2/2 | 2/2 | 2/2 | 4/4 | 0/30 | 0/8 | 2/2 |
| Reversed and renamed · linked | Cascade / Orchid | 2/2 | 2/2 | 2/2 | 4/4 | 0/30 | 0/8 | 2/2 |

Run `& .\.venv\Scripts\python.exe scripts/evaluate_studio.py` in D:\CareerPilot-V2. The printed rows split each pair. The existing whole-fact comparator handled these first choices too, with zero bullet rewrites. The historical section-priority assistant has no project-ranking decision to score. The reversed fixture exposed an irrelevant title entering the first draft. The default now omits projects without relevant action evidence, keeping them available for manual inclusion. Four later held-back pytest cases across AI, backend, ML and data include a long misleading title and explicit negation. All four selected the affirmative project and rejected an unrelated fact ID. The cases overlap by construction. These are contract checks, not estimates of real-world accuracy.

## Verification and rollback

The initial two gap tests failed before implementation. The final affected selection passed 95 tests covering R5, R6, R7, R8 and legacy workbench behavior with one existing Starlette warning. The browser sequence inspected synthetic sources, compared roles, opened the second after reordering, accepted a change, edited and undid another, rejected a line, saved independent versions and reopened both against restarted hosts. Axe and overflow checks include both themes at desktop and phone widths. Zoom checks resize the CSS viewport to the desktop equivalents of 125%, 150% and 200%. They do not change the browser's native zoom setting. The separate frontend gate includes 14 Vitest tests, 15 Playwright scenarios, lint, formatting, type checking and a production build. No external retrieval or inference ran.

Use the R8A rollback setting `$env:CAREERPILOT_AURORA_STUDIO='0'` in a local host. /studio/draft then rejects use, while the legacy manual Studio and R6 preview remain available. Remove the setting to resume. No persistent schema change.
