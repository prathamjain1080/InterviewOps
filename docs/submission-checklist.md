# AgentForge submission checklist

## Deliverables

| Deliverable | Evidence | Final check |
| --- | --- | --- |
| Working application | [Reviewer quick start](../README.md#reviewer-quick-start) runs the isolated demo without credentials. | Launch it and confirm the seeded preparation, interview recovery, debrief, and approval flow. |
| Private source repository | Source, startup instructions, and tests are in the repository. | Keep it private through the hackathon and confirm the submitted link is accessible to authorized reviewers. Check the final CI run. |
| Detailed README | [README](../README.md) covers the problem, core features, technology choices, and demo and live setup. | Confirm the README opens from the submitted revision. |
| Architecture diagram | [Standalone SVG](architecture.svg) and [architecture notes](architecture.md). | Open the SVG at a readable size and point out the worker, graph, database, and external-action boundary. |
| Demo video | [4:15 recording script](demo.md) with exact screens, narration, and fallbacks. | Record, check that the video is 2–5 minutes, and verify reviewer access to the uploaded video. |
| Optional frontend and hosting | The Next.js workspace is part of the working demo. The repository includes container deployment files. | Show the actual frontend. Use a hosted URL only if it has been provisioned and verified. |

## Judging proof to capture

| Criterion | What to show | What to say |
| --- | --- | --- |
| Product and problem solving | Two opportunities in Overview, then one role’s cited preparation brief and tasks. | “InterviewOps turns the candidate’s own project evidence into prep for the role they’re interviewing for.” |
| AI engineering | Open a brief citation. Show how the next interview question uses the preceding answer. Open an evaluated answer and its worked example. | “The analyst, researcher, planner, interviewer, and evaluator have distinct jobs in the LangGraph workflow. I can open the evidence behind the brief.” |
| Workflow reliability | Reload on the follow-up and resume the same run with its preceding answer. Show a calendar proposal waiting for approval. | “The graph checkpoints while waiting for input. The API validates the run version before resuming, and the worker resumes the recorded interrupt.” |
| Technical architecture | Use the diagram briefly while the result stays clear. | “FastAPI queues work, a separate worker drives the graph, PostgreSQL persists the run, and every external write checks approval and its previous outcome.” |
| User experience | Show a progress state, source viewer, saved question, and expandable scorecard. | “At each stage I can see what’s running, where the evidence came from, and what to do next.” |
| Execution and presentation | Complete one coherent journey with seeded data. If you cut forward, keep the same session. | “This run uses deterministic demo fixtures. The calendar write is simulated.” |

### Updated features

- For a credential-free extra screen, open **Mock interviews → Practice mode** and select **Generate questions and answers**. Show a worked answer and distinguish immediate study feedback from the scored interview.
- For a live insert, use a verified synthetic workspace to show Evidence Chat’s streamed text, a named file citation, and the repository selector. Describe preview text as provisional until the final answer and sources arrive.
- For live model evidence, use [the RAG evaluation guide](rag-evaluation.md). Report the dataset, model, and scope with any score. Use only results you can reproduce or show. Treat voice and real Calendar execution as optional live clips that need their own rehearsal.
