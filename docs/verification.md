# Implementation verification

The items below include historical implementation checks. The submission rehearsal uses the isolated PostgreSQL and MinIO demo stack.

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

The frontend, API, and worker images build successfully. The GitHub source repository is private. The reviewer demo is verified locally and runs from the included Compose configuration.

## Submission RAG verification

- The judged live synthetic baseline passed 15 of 15 cases using GPT-4o Mini for answers and GPT-4.1 Mini as a separate judge. A subsequent code-flow case passed when run separately after tightening the citation contract. These are separate runs.
- An eight-question benchmark on two candidate-owned indexed repositories passed four cases in the initial automated run and five after source review. Three targeted retests subsequently passed after changes to symbol discovery, source ranking, and abstention. This targeted rerun is not a new eight-question score. The personal questions, code snippets, and reports stay in local storage.

## Submission rehearsal

- The isolated Docker demo reached a cited preparation brief, resumed the same mock after a browser reload and worker restart, completed six interview turns, and opened the per-question debrief and Practice mode in the browser.
- The demo calendar action stayed pending for approval, rejected a repeated approval, and finished as simulated. No calendar was changed.
- The latest SQLite run passed 94 tests with one PostgreSQL-only skip. The isolated PostgreSQL run before the budget recovery patch passed 94 tests. The offline streaming RAG suite passed 14 of 14 cases.
- The budget recovery regression verifies that an exhausted run stays failed until the configured limits allow another attempt, then resumes with its saved answer intact.

Screenshot: [saved mock session](screenshots/mock-session.jpg).

Answer-review previews: [desktop](screenshots/answer-review-desktop.png), [mobile](screenshots/answer-review-mobile.png).
