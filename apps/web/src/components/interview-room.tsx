"use client";

import { useEffect, useRef, useState, type RefObject } from "react";
import {
  ArrowUpRight,
  ChevronDown,
  Code2,
  Loader2,
  Mic,
  Square,
  Volume2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { useInterviewVoice } from "@/components/use-interview-voice";

export type SavedAnswer = {
  question: { question: string };
  answer: string;
  code: string;
};

const maxTurns = 6;
const bars = [
  5, 7, 10, 7, 13, 17, 11, 23, 34, 19, 42, 56, 29, 46, 65, 39, 52, 30, 41, 24,
  17, 24, 14, 9, 13, 7, 4,
];

function Signal({
  active,
  analyser,
}: {
  active: boolean;
  analyser: RefObject<AnalyserNode | null>;
}) {
  const signal = useRef<SVGGElement>(null);

  useEffect(() => {
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    if (!active) return;
    let frame: number;
    let level = 0;
    const samples = new Uint8Array(256);
    const measure = () => {
      if (analyser.current && !motion.matches) {
        analyser.current.getByteTimeDomainData(samples);
        const rms = Math.sqrt(
          samples.reduce(
            (sum, sample) => sum + ((sample - 128) / 128) ** 2,
            0,
          ) / samples.length,
        );
        level += (Math.min(rms * 6, 1) - level) * 0.24;
        signal.current?.setAttribute(
          "transform",
          `translate(0 36) scale(1 ${0.45 + level * 0.55}) translate(0 -36)`,
        );
      } else {
        signal.current?.removeAttribute("transform");
      }
      frame = requestAnimationFrame(measure);
    };
    measure();
    return () => {
      cancelAnimationFrame(frame);
      signal.current?.removeAttribute("transform");
    };
  }, [active, analyser]);

  return (
    <svg
      className="room-signal"
      width="216"
      height="72"
      viewBox="0 0 216 72"
      aria-hidden="true"
    >
      <g ref={signal}>
        {bars.map((height, index) => (
          <rect
            key={index}
            x={index * 8 + 2}
            y={(72 - height) / 2}
            width="4"
            height={height}
            rx="2"
            fill="currentColor"
          />
        ))}
      </g>
    </svg>
  );
}

export function SavedAnswers({ answers }: { answers: SavedAnswer[] }) {
  if (answers.length === 0) return null;
  return (
    <details className="saved-answers panel">
      <summary>
        <span>
          Saved answers <small>{answers.length}</small>
        </span>
        <ChevronDown size={17} aria-hidden="true" />
      </summary>
      {answers.map((turn, index) => (
        <details className="saved-answer" key={index}>
          <summary>
            <span className="question-index">Q{index + 1}</span>{" "}
            {turn.question.question}
          </summary>
          <p>{turn.answer}</p>
          {turn.code && (
            <pre tabIndex={0}>
              <code>{turn.code}</code>
            </pre>
          )}
        </details>
      ))}
    </details>
  );
}

export function InterviewRoom({
  runId,
  status,
  stage,
  question,
  answers,
  answer,
  code,
  transcript,
  onDraft,
  onSubmit,
  submitting,
  initialScratchpad,
}: {
  runId: string;
  status?: string;
  stage?: string;
  question?: { question: string; competency: string };
  answers: SavedAnswer[];
  answer: string;
  code: string;
  transcript: string;
  onDraft: (
    patch: Partial<{ answer: string; code: string; transcript: string }>,
  ) => void;
  onSubmit: () => void;
  submitting: boolean;
  initialScratchpad: boolean;
}) {
  const [showCode, setShowCode] = useState(initialScratchpad);
  const voice = useInterviewVoice(runId, (text) => {
    onDraft(answer.trim() ? { transcript: text } : { answer: text });
  });
  const micActive = voice.phase === "recording";
  const playing = voice.phase === "playing";
  const ready = status === "waiting" && !!question;
  const turn = Math.min(answers.length + 1, maxTurns);
  const evaluating =
    !ready &&
    (answers.length >= maxTurns || /reviewing each answer/i.test(stage || ""));
  const idle = voice.phase === "idle";
  const canRecord = ready && !submitting && !transcript && (idle || micActive);
  const canSubmit =
    ready && !submitting && idle && !transcript && !!answer.trim();
  const stateLabel = submitting
    ? "Submitting answer"
    : !ready
      ? evaluating
        ? "Evaluating interview"
        : answers.length || question
          ? "Preparing follow-up"
          : "Preparing first question"
      : {
          idle: "Ready for your answer",
          "loading-audio": "Loading question audio",
          playing: "Playing question",
          microphone: "Opening microphone",
          recording: "Recording",
          transcribing: "Transcribing",
        }[voice.phase];
  const stateColor = micActive
    ? "record"
    : playing
      ? "play"
      : ready && idle && !submitting
        ? "ready"
        : "busy";
  const elapsed = `${String(Math.floor(voice.elapsed / 60)).padStart(2, "0")}:${String(voice.elapsed % 60).padStart(2, "0")}`;
  const recordButton = useRef<HTMLButtonElement>(null);
  const submitButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const shortcuts = (event: KeyboardEvent) => {
      if (
        event.defaultPrevented ||
        event.repeat ||
        event.isComposing ||
        !event.altKey ||
        event.metaKey ||
        event.ctrlKey ||
        event.shiftKey ||
        document.querySelector(
          '[role="dialog"][aria-modal="true"], dialog[open]',
        ) ||
        (event.target instanceof Element &&
          event.target.closest(
            "input, textarea, select, [contenteditable]:not([contenteditable='false']), [role='textbox']",
          ))
      )
        return;
      const button =
        event.code === "KeyR"
          ? recordButton.current
          : event.code === "Enter"
            ? submitButton.current
            : null;
      if (!button || button.disabled) return;
      event.preventDefault();
      button.click();
    };
    document.addEventListener("keydown", shortcuts);
    return () => document.removeEventListener("keydown", shortcuts);
  }, []);

  return (
    <>
      <section
        className="interview-room"
        aria-label="Interview room"
        data-phase={stateColor}
      >
        <div className="room-header">
          <div className="room-phase" role="status">
            <span className="room-indicator" />
            {stateLabel}
            {ready && idle && !submitting && (
              <span className="sr-only"> · Question {turn}</span>
            )}
          </div>
          <div
            className="room-progress"
            role="progressbar"
            aria-label="Answers saved"
            aria-valuemin={0}
            aria-valuemax={maxTurns}
            aria-valuenow={answers.length}
          >
            <span>
              {String(turn).padStart(2, "0")} /{" "}
              {String(maxTurns).padStart(2, "0")}
            </span>
            <div aria-hidden="true">
              {Array.from({ length: maxTurns }, (_, index) => (
                <i
                  key={index}
                  data-step={
                    index < answers.length
                      ? "done"
                      : index === turn - 1
                        ? "current"
                        : undefined
                  }
                />
              ))}
            </div>
          </div>
        </div>
        <div className={`room-workbench${showCode ? " with-scratchpad" : ""}`}>
          <div className="room-conversation">
            <div className="room-prompt">
              <Signal analyser={voice.analyser} active={micActive} />
              <p className="room-prompt-meta">
                <span className="room-mono">
                  {ready
                    ? `Q${String(turn).padStart(2, "0")}`
                    : question
                      ? "Previous question"
                      : "Interviewer"}
                </span>
                {ready && question?.competency && (
                  <span>{question.competency}</span>
                )}
              </p>
              <h2>{question?.question || stage || stateLabel}</h2>
            </div>
            <div className="room-answer">
              <div className="room-field-heading">
                <label htmlFor="interview-answer">Your answer</label>
                <small>
                  {micActive ? (
                    <span className="room-mono">{elapsed} / 05:00</span>
                  ) : (
                    "Type or use voice"
                  )}
                </small>
              </div>
              <textarea
                id="interview-answer"
                value={answer}
                onChange={(event) => onDraft({ answer: event.target.value })}
                placeholder="Talk through your approach, or type your response…"
                disabled={
                  !ready ||
                  submitting ||
                  micActive ||
                  voice.phase === "microphone" ||
                  voice.phase === "transcribing"
                }
              />
              {voice.error && (
                <div className="room-error">
                  <p role="alert">{voice.error}</p>
                  {voice.canRetry && (
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={!ready || submitting || !idle}
                      onClick={voice.retry}
                    >
                      Retry transcription
                    </Button>
                  )}
                </div>
              )}
              {transcript && (
                <div className="room-transcript">
                  <h3>New transcript</h3>
                  <p>{transcript}</p>
                  <div>
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={!idle}
                      onClick={() => {
                        onDraft({
                          answer: answer.trim()
                            ? `${answer.trimEnd()}\n\n${transcript}`
                            : transcript,
                          transcript: "",
                        });
                      }}
                    >
                      Add to answer
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={!idle}
                      onClick={() => onDraft({ transcript: "" })}
                    >
                      Discard transcript
                    </Button>
                  </div>
                </div>
              )}
            </div>
          </div>
          <div className="room-scratchpad" hidden={!showCode}>
            <div className="room-field-heading">
              <label htmlFor="interview-code">
                <Code2 size={17} /> Code scratchpad
              </label>
              <small>{code ? "Draft code" : "Optional"}</small>
            </div>
            <textarea
              id="interview-code"
              value={code}
              onChange={(event) => onDraft({ code: event.target.value })}
              placeholder="// Sketch your solution, edge cases, or complexity"
              spellCheck={false}
              disabled={!ready || submitting}
            />
          </div>
        </div>
        <div className="room-dock">
          <div className="room-tools">
            <Button
              variant="outline"
              disabled={!ready || submitting || !(idle || playing)}
              onClick={playing ? voice.stopPlayback : voice.play}
            >
              {playing ? <Square size={16} /> : <Volume2 size={16} />}
              {playing ? "Stop playback" : "Play question"}
            </Button>
            <Button
              ref={recordButton}
              className={micActive ? "room-stop" : ""}
              variant="outline"
              disabled={!canRecord}
              aria-keyshortcuts="Alt+R"
              onClick={voice.toggleRecording}
            >
              {micActive ? <Square size={16} /> : <Mic size={16} />}
              {micActive ? "Finish recording" : "Record answer"}
              <kbd aria-hidden="true">Alt R</kbd>
            </Button>
            <Button
              variant="ghost"
              aria-pressed={showCode}
              aria-controls="interview-code"
              onClick={() => setShowCode((visible) => !visible)}
            >
              <Code2 size={16} /> Code
            </Button>
          </div>
          <Button
            ref={submitButton}
            className="room-submit"
            disabled={!canSubmit}
            aria-keyshortcuts="Alt+Enter"
            onClick={onSubmit}
          >
            {submitting ? (
              <Loader2 className="spin" size={17} />
            ) : (
              <ArrowUpRight size={17} />
            )}
            Submit answer
            <kbd aria-hidden="true">Alt ↵</kbd>
          </Button>
        </div>
      </section>
      <SavedAnswers answers={answers} />
    </>
  );
}
