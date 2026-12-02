---
name: mock-interview-ui
description: Design or refine InterviewOps mock interview screens, including voice and recording controls, coding or scratchpad layouts, session states, and post-interview scorecards. Use for the candidate practice and review experience.
---

# Mock Interview UI and Motion

Treat the live room as a focused recording studio and the review as a technical notebook. Preserve the app's existing navigation, keyboard access, and interview workflow unless the task explicitly changes them.

## Start with the real flow

- Inspect the practice view, recording and playback handlers in `apps/web/src/app/page.tsx`, review components in `apps/web/src/components/answer-reviews.tsx`, and styles in `apps/web/src/app/globals.css`.
- InterviewOps uses **turn-based voice**: play the prompt, record, transcribe, let the candidate edit, then submit. Model recording, transcription, submission, and evaluation as distinct phases. Drive UI state from media events and server workflow status, rather than elapsed-time guesses.
- Keep typed answers and saved turns usable when media permission, playback, transcription, or the worker fails. Preserve the draft answer and code across retries. Use existing endpoints and state transitions. Add camera, realtime audio, whiteboard, or end-session behavior only when the task includes it and the necessary flow exists.

## Live room

- Use a neutral slate or zinc room such as `#0B0D10` or `#111317`, with quiet borders and readable type. Keep the rest of the workspace aligned with the existing notebook design. Use one geometric sans and a monospace face with tabular numerals for time, pace, and code.
- Use cobalt for prompt playback, emerald for active recording, amber for processing, and rose for stop or urgent states. Pair color with text such as **Playing question**, **Recording**, or **Transcribing**. Keep status, prompt region, and controls anchored as phases change.
- Use an audio-reactive waveform or ring only when actual audio amplitude is available. Simulated motion belongs in a labeled demo or fixture. Provide a static equivalent under reduced motion.
- Dock supported controls near the bottom, with enough content padding and safe-area space for mobile. Use a lightly translucent surface only if labels remain legible. Keep **Finish recording** separate from **Submit answer** so the candidate can review the transcript. Give destructive or irreversible session actions a clear label and keep any unsaved work visible.
- If a camera preview is in scope, request access on explicit toggle, keep the tile small and collapsible, release tracks when disabled or leaving the room, and distinguish preview from recording or upload.
- On wide screens, target roughly 55% code or scratchpad and 45% prompt, controls, and transcript. Stack on narrow screens. Preserve editor state when toggling the panes. Use restrained layout motion if a compatible motion library is already installed or the task warrants adding it. Prefer local CSS for simple state changes.

## Scorecard

- Lead with the available session summary and relevant measures. Treat rubric-derived readiness as coaching. Use measured speaking duration and actual transcript data for pace, filler count, and timestamps. Avoid estimating pace from total session length. A 120–150 WPM range can be displayed as a practice reference when pace exists. Show unavailable metrics clearly.
- Make each question expandable. Show its original answer, applicable rubric, what worked, what to improve, and an example stronger answer. Use distinct side-by-side sections on wide screens and stack them on mobile. Keep examples visually distinct from candidate evidence and preserve source links.
- Offer timestamp seeking only when timestamps map to playable media. Make highlights and rewrite suggestions available to keyboard and touch users as well as on hover.

## Verify the interaction

Use the project's React, Tailwind, and Lucide components. Give icon buttons accessible names and visible focus. Use shortcuts for frequent actions where they help. Show the key next to its control, and ignore global shortcuts while the user types in editable fields, uses an input method editor, or has a dialog open. Announce state changes without announcing every timer tick.

Run the frontend typecheck and exercise the changed flow at desktop and phone widths. For room changes, cover idle, playback, recording start and stop, transcription failure, text fallback, pending submission, and reduced motion as relevant. For review changes, verify access to long answers, evidence links, and correct behavior with missing measurements. Use fixtures for UI verification where live model requests or device permissions are unnecessary.
