# Implementation verification

Verified locally during implementation:

| Check | Result |
| --- | --- |
| Backend suite with SQLite | 62 passed; PostgreSQL-specific retrieval test skipped |
| Backend suite with PostgreSQL + real checkpoint tables | 63 passed in an isolated disposable PostgreSQL container |
| Detailed answer reviews | Every saved turn has a question, original response, gaps, and expected answer; explicit non-answers capped at 1/5; duplicate/missing reviews rejected; ownership, frozen rubrics, source preservation, and idempotent legacy upgrades verified |
| Grounded evaluation and recovery | Original answer/code excerpts resolved from IDs; foreign references and changed/duplicate rubric dimensions rejected; six saved answers survive evaluation failure and bounded retry; stale errors cleared on success |
| Approved live mock recovery | Saved six-answer interview completed through OpenRouter after a stack restart; four frozen rubric dimensions and original answer/code excerpts verified; five preparation tasks generated |
| Portable timezone data | Packaged timezone fallback, India timezone aliases, and invalid round/schedule input validation covered by regression tests |
| Timezone behavior in rebuilt backend image | Disposable demo container with system timezone files disabled: India aliases create/update rounds successfully; invalid round/schedule zones return HTTP 422 |
| Question speech cache | Replay reuse, model/voice/text invalidation, concurrent request deduplication, ownership, provider failure recovery, storage errors, and expiry passed using controlled speech responses |
| PostgreSQL lexical/vector SQL path | Passed using controlled embedding/reranking responses, without paid inference |
| Retrieval fixture experiment | 30 queries; mean document Recall@5 of 1.0 on the small demo corpus |
| TypeScript check | Passed |
| Next.js production build | Passed |
| Browser demo | Sign-in, cited preparation brief/tasks, mock answer submission, and resuming the saved answer-specific follow-up inspected |
| Answer-review browser workflow | Existing report upgraded using a separate demo worker; six expected answers and non-answer scoring verified; desktop and 390px mobile layouts inspected, no horizontal overflow or page errors |
| PostgreSQL migration | Passed |
| MinIO source container | Built and running; bucket initialization passed |
| Backend deployment image | Built with frozen dependencies; migrations and storage initialization passed inside container |
| Compose configuration | Validated |

The retrieval fixture score is not a production-quality claim: the corpus is small and demo retrieval does not call embeddings. PostgreSQL tests exercise vector and lexical SQL with controlled model responses.

Automated tests use controlled model responses and make no paid calls. The approved live recovery above used the account's configured OpenRouter models. This functional check does not establish assessment quality. Speech accuracy and voice compatibility, Google sign-in/consent/refresh flows, live Gmail/Calendar/GitHub actions, and publishing experiments to hosted LangSmith remain outside this verification. No real outbound email or calendar actions were executed during these checks.

Frontend, API, and worker deployment images build successfully. The per-question coaching feature was checked with fixtures and a separate no-credentials demo; its live model quality has not been benchmarked. No public deployment or remote repository was created.

Screenshot: [saved mock session](screenshots/mock-session.jpg).

Answer-review previews: [desktop](screenshots/answer-review-desktop.png), [mobile](screenshots/answer-review-mobile.png).
