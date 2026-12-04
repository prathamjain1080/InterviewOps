# Evidence Chat evaluation

The evaluator exercises the same retrieval and generation code used by Evidence Chat. Its synthetic corpus covers candidate, opportunity, repository, and document-version isolation, filename lookup without a repository filter, authentication comparisons across repositories, author claims, follow-ups, abstention, and instructions embedded in retrieved text.

## Run the regression suite

From `apps/api`:

```sh
uv run python -m interviewops.evaluate_rag --stream
```

The default run creates a disposable SQLite database and disallows model-provider calls. It writes a JSON report to `.data/rag-evaluation.json`. Pass `--output` to choose a different path. The command exits with status 1 if any case fails, so it can serve as a regression gate.

Each case reports the expected, retrieved, and cited source labels. The summary gives:

| Measure | What it tells you |
| --- | --- |
| Retrieval source recall | Fraction of expected sources included among the retrieved passages |
| Reciprocal source rank | How early the first expected source appeared, after deduplicating source labels |
| Citation source recall | Fraction of expected sources cited in the answer |
| Citation source precision | Fraction of cited sources that are required or labeled as valid supporting evidence |

The checks fail if a source crosses an authorization boundary, even when the answer omits that source. They also check citation validity, refusal when evidence is absent, and selected content markers. These deterministic checks exercise retrieval and application behavior with fixture replies. They do not establish that a live model follows all instructions or writes accurate explanations.

## Evaluate the live models

Use a dedicated PostgreSQL test database with pgvector enabled. The runner creates and removes a unique schema. It ingests synthetic evidence into that schema and leaves existing schemas untouched. Configure the existing OpenRouter chat and embedding models. For independent scoring, set `OPENROUTER_JUDGE_MODEL` to a different model from `OPENROUTER_CHAT_MODEL`.

```sh
# Set RAG_EVAL_DB_URL to your test database connection URL in the shell.
uv run python -m interviewops.evaluate_rag \
  --live --judge --stream --postgres-url-env RAG_EVAL_DB_URL \
  --output .data/rag-live-evaluation.json
```

Live mode makes paid OpenRouter requests for embeddings, retrieval, and answer generation. It also adds a case that requires synthesizing and citing evidence across two documents. `--stream` evaluates the streamed reply and measures time to the first draft preview and the final answer. A case answered without generation may have no preview. `--judge` adds another request per evaluated answer. Only synthetic fixture text goes to the models. The judge grades correctness, grounding against the cited passages, and respect for scope and untrusted evidence. Each dimension scores 0 for failure, 1 for partial credit, or 2 for a pass. A case must satisfy the deterministic checks and earn a 2 on all three judge dimensions.

Add `--case reindex-code-path` to isolate the code walkthrough. It requires citations to the route, session middleware, and PostgreSQL write, and checks that the answer follows the active code when a README describes an older design.

Treat the judge output as a comparison aid. Review failures against the cited text, and add cases from recurring real-world failure patterns before making quality claims.
