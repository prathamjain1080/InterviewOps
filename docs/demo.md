# InterviewOps demo recording guide

**Target length: 4 minutes 15 seconds.** Follow one candidate and one opportunity from project evidence to practice, a resumed interview, and an approved next action. Use actual application screens throughout.

## Rehearse before recording

1. Start the isolated environment with `./start.sh demo`. Open [127.0.0.1:3100](http://127.0.0.1:3100) and choose **Explore the demo**. Use that exact host throughout. This opens Alex Morgan’s seeded workspace and uses no account credentials. The [manual demo setup](../README.md#quick-start-without-docker) is also available.
2. Use **Fieldwork AI · AI Engineer** and the **AI engineering** track. In **Evidence library**, confirm that `Alex-Morgan-resume.md` and `Searchbench-architecture.md` appear. These are fictional examples.
3. Rehearse the path below. Queue a preparation run, check a cited passage, submit the first interview answer, reload at the second question, and open the same session in **Your sessions**. Complete a rehearsal mock to confirm the scorecard opens.
4. In **Approvals**, rehearse a schedule with a window from 9:00 a.m. to 6:00 p.m. on the following day in your local timezone. Choose two pending actions to demonstrate approval and rejection. If earlier rehearsals already reserved your tasks, use a fresh window and preparation run with unreserved tasks.
5. Use a fresh mock for the recording. Close private tabs, terminals that display credentials, and personal notifications. Keep [the architecture diagram](architecture.svg) ready in a second tab. Check `./start.sh demo-status` if a workflow stays queued and `./start.sh demo-logs` if it fails.

## Recording sequence

| Time | Show in the application | Say |
| --- | --- | --- |
| 0:00–0:25 | Overview with Fieldwork AI and Northstar. Keep the demo label visible. | “When two technical interviews are close together, I need to know which parts of my own work to practice for each. InterviewOps turns a role and project evidence into a preparation workflow. This workspace uses fictional data and deterministic demo responses.” |
| 0:25–1:10 | Under **Opportunities**, select **Fieldwork AI**, click **Generate preparation**, and open a source on the **Interview brief**. Point to a resulting preparation task. | “The analyst identifies what the role asks for. The researcher matches that against Alex’s indexed material. The planner turns the brief and evidence into tasks. This source lets me inspect the passage behind the brief.” |
| 1:10–1:55 | Open **Mock interviews → Interview mode**. Select **Fieldwork AI**, **AI engineering**, and **Start mock interview**. Submit the first answer. Keep the answer-specific follow-up on screen. | “The interviewer sees the previous answer and relevant evidence. The follow-up asks me to explain what would demonstrate my approach and where it could fail.” |
| 1:55–2:30 | At the follow-up, reload the browser. Return to **Mock interviews → Your sessions**, open the same run marked **Resume**, and show the same question and saved answer. | “The graph is paused for my next answer. The checkpoint and saved run outlive this page. The browser sends the run version and the server attaches the saved interrupt ID. That keeps an old answer from consuming a newer question.” |
| 2:30–3:10 | Cut forward to the last turn in the **same run**. Submit the final answer, open **Question by question**, and expand a review to compare your saved response with the worked example. | “The evaluator uses the track’s fixed rubric and cites saved answer evidence. Its feedback goes back to the planner. These demo scores illustrate the report format.” |
| 3:10–3:50 | Open **Approvals → Propose a schedule**, enter the rehearsed window, and select **Propose sessions**. Show the exact time and task. Approve one and reject another if two are available. | “InterviewOps proposes free blocks. I approve each exact calendar action. This demo simulates the write. On a connected test calendar, the server rechecks availability and action state before writing.” |
| 3:50–4:15 | Hold the architecture diagram briefly, then return to the interview report or approvals outcome. | “LangGraph coordinates the specialists, PostgreSQL saves checkpoints, and the worker can reclaim expired jobs. Live evidence search adds vector retrieval and reranking. External writes still need a separate action ledger and reconciliation after an uncertain result.” |

For the seeded AI engineering opener, a short example answer is: “I’d label relevant passages and measure retrieval with Recall@5. Separately, I’d check whether each answer claim is supported by its cited passage. I’d report those scores independently with latency.”

Trim model and worker wait time in the edit. A cut between turns works best if the next shot retains the same opportunity, track, and interview run. If you use a completed rehearsal report instead, tell the viewer it came from the rehearsal.

To show the new Practice mode without credentials, add a 15-second clip after the debrief and finish around 4:30. Open **Mock interviews → Practice mode**, select **AI engineering**, and click **Generate questions and answers**. Say “I can also study a worked answer immediately when I’m preparing a topic. In Interview mode, I answer first and get feedback afterward.”

## What judges can verify

| Judging criterion | Proof in the video | Submission material |
| --- | --- | --- |
| Product and problem solving | Two upcoming opportunities and one candidate moving from scattered evidence to a focused plan and the next action | [README](../README.md) and runnable demo |
| AI engineering | A passage behind the interview brief, the analyst → researcher → planner handoff, an answer-specific follow-up, and a rubric-based review | [Architecture](architecture.md), [RAG evaluation](rag-evaluation.md), and the workflow implementation in `apps/api/interviewops/workflows.py` |
| Workflow reliability | The same session resumes after a reload. The approval inbox shows an action that remains pending until selected. | [Failure recovery design](architecture.md#failure-recovery) and tests in `apps/api/tests/` |
| Technical architecture | The diagram and a short explanation of the API, worker, graph, database, separate checkpoints, and tool boundary | [Architecture diagram](architecture.svg), [README](../README.md), and `infra/compose.yaml` |
| User experience | Source viewer, saved-run status, follow-up question, and expandable scorecard in the frontend | Next.js workspace in `apps/web/` and runnable demo |
| Execution and presentation | One complete story in the real app, with a clearly identified fixture mode and live integrations shown only when exercised | Private source repository, [setup and launch instructions](../README.md#reviewer-quick-start), and your 2–5 minute recording |

For the workflow close, say: “I started with Alex’s project evidence, practiced in a session I could resume, and approved the next prep step. Each stage produced something Alex could inspect.”

## Optional live proof

Replace part of the recording with **one** of these if you have a separate live workspace with synthetic material and have already verified it. Keep the whole video under five minutes.

- **Streaming Evidence Chat.** Ask about a known implementation detail in an indexed test repository. Show text streaming, open the final file citation, and compare the answer with the cited code. Use a question that passed your own rehearsal.
- **Voice.** Record one short answer, show the editable transcript, correct a technical term, then submit. The core recording works with text if speech is unavailable.
- **Real calendar execution.** Approve one block on a dedicated test calendar. Open the created event after InterviewOps reports success. Avoid live email sends in the main recording.
- **LangSmith.** Open a trace from a synthetic live run. Show the analyst, researcher, and planner calls and their timings. A trace of the fixture path demonstrates orchestration. A live trace also demonstrates model calls.

If live voice, OAuth, or tracing fails, continue the seeded text workflow and keep the demo label visible. If a new run stalls during filming, show the corresponding result from a rehearsal and identify it as a prior run. A browser reload demonstrates session recovery. Discuss lease expiry and retry behavior as an engineering design unless you also record a worker interruption.

## Delivery checklist

- The video runs for 2–5 minutes and shows the application, a candidate action, a result, and the workflow handoff.
- Captions or narration identify any demo fixtures, simulations, or cuts.
- The repository is private through the hackathon, with access for the reviewer, a [README](../README.md), and a readable [architecture diagram](architecture.svg).
- The evaluator’s file links and each demonstrated citation open. For evaluation commands and interpretation, use the [RAG evaluation guide](rag-evaluation.md).
