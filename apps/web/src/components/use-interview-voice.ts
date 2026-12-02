"use client";

import { useEffect, useRef, useState } from "react";
import { API, request } from "@/lib/api";

const recordingLimit = 5 * 60 * 1000;
const recordingByteLimit = 9 * 1024 * 1024;
type VoicePhase =
  | "idle"
  | "loading-audio"
  | "playing"
  | "microphone"
  | "recording"
  | "transcribing";

export function useInterviewVoice(
  runId: string,
  onTranscript: (text: string) => void,
) {
  const [phase, setPhase] = useState<VoicePhase>("idle");
  const [error, setError] = useState("");
  const [retryFile, setRetryFile] = useState<File | null>(null);
  const [startedAt, setStartedAt] = useState(0);
  const [elapsed, setElapsed] = useState(0);
  const lifetime = useRef<AbortController | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const releaseRecording = useRef<(() => void) | null>(null);
  const releasePlayer = useRef<(() => void) | null>(null);
  const actionInProgress = useRef(false);
  const analyser = useRef<AnalyserNode | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    return () => {
      controller.abort();
      releaseRecording.current?.();
      releasePlayer.current?.();
    };
  }, []);

  useEffect(() => {
    if (phase !== "recording") return;
    const clock = setInterval(() => {
      setElapsed(Math.floor((performance.now() - startedAt) / 1000));
    }, 250);
    return () => clearInterval(clock);
  }, [phase, startedAt]);

  const idle = () => {
    actionInProgress.current = false;
    setPhase("idle");
  };

  const transcribe = async (file: File, signal: AbortSignal) => {
    actionInProgress.current = true;
    setPhase("transcribing");
    setError("");
    const form = new FormData();
    form.append("file", file);
    try {
      const result = await request<{ text: string }>(
        `/mocks/${runId}/transcribe`,
        { method: "POST", body: form, signal },
      );
      if (signal.aborted) return;
      if (!result.text.trim()) throw new Error("No speech detected");
      setRetryFile(null);
      onTranscript(result.text);
    } catch {
      if (signal.aborted) return;
      setRetryFile(file);
      setError(
        "Couldn’t transcribe the recording. Retry transcription or type your answer.",
      );
    } finally {
      if (!signal.aborted) idle();
    }
  };

  const play = async () => {
    const signal = lifetime.current?.signal;
    if (!signal || actionInProgress.current) return;
    actionInProgress.current = true;
    setError("");
    setPhase("loading-audio");
    try {
      const response = await fetch(`${API}/mocks/${runId}/speech`, {
        credentials: "include",
        signal,
      });
      if (!response.ok) throw new Error("Speech request failed");
      const blob = await response.blob();
      if (signal.aborted) return;

      const url = URL.createObjectURL(blob);
      const player = new Audio(url);
      const dispose = () => {
        player.onplaying = player.onended = player.onerror = null;
        player.pause();
        URL.revokeObjectURL(url);
        releasePlayer.current = null;
      };
      releasePlayer.current = dispose;
      player.onplaying = () => setPhase("playing");
      player.onended = () => {
        dispose();
        idle();
      };
      player.onerror = () => {
        dispose();
        setError(
          "Couldn’t play the audio. You can read the displayed question.",
        );
        idle();
      };
      await player.play();
    } catch {
      if (signal.aborted) return;
      releasePlayer.current?.();
      setError("Couldn’t play the audio. You can read the displayed question.");
      idle();
    }
  };

  const toggleRecording = async () => {
    if (recorder.current) {
      if (recorder.current.state === "recording") recorder.current.stop();
      return;
    }
    const signal = lifetime.current?.signal;
    if (!signal || actionInProgress.current) return;

    actionInProgress.current = true;
    setError("");
    setPhase("microphone");
    let stream: MediaStream | undefined;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (signal.aborted) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      const format = [
        "audio/webm;codecs=opus",
        "audio/mp4",
        "audio/ogg;codecs=opus",
      ].find((value) => MediaRecorder.isTypeSupported(value));
      const rec = new MediaRecorder(stream, format ? { mimeType: format } : {});
      recorder.current = rec;
      let context: AudioContext | undefined;
      try {
        context = new AudioContext();
        const meter = context.createAnalyser();
        meter.fftSize = 256;
        context.createMediaStreamSource(stream).connect(meter);
        analyser.current = meter;
        void context.resume().catch(() => {});
      } catch {
        // Recording still works if the browser cannot provide a level meter.
      }
      const parts: BlobPart[] = [];
      let bytes = 0;
      const stop = () => {
        if (rec.state === "recording") rec.stop();
      };
      const limit = setTimeout(stop, recordingLimit);
      const dispose = () => {
        clearTimeout(limit);
        rec.ondataavailable = rec.onstop = rec.onerror = null;
        stop();
        stream?.getTracks().forEach((track) => track.stop());
        analyser.current = null;
        if (context) void context.close().catch(() => {});
        recorder.current = null;
        releaseRecording.current = null;
      };
      releaseRecording.current = dispose;
      rec.ondataavailable = (event) => {
        parts.push(event.data);
        bytes += event.data.size;
        if (bytes > recordingByteLimit) stop();
      };
      rec.onerror = () => {
        dispose();
        setError(
          "Recording stopped unexpectedly. You can record again or type your answer.",
        );
        idle();
      };
      rec.onstop = () => {
        const mime = rec.mimeType.split(";")[0];
        dispose();
        if (signal.aborted) return;
        if (!bytes || !mime) {
          setError(
            "No audio was saved. Try recording again or type your answer.",
          );
          idle();
          return;
        }
        const extension = mime.split("/")[1];
        void transcribe(
          new File(parts, `answer.${extension}`, { type: mime }),
          signal,
        );
      };
      rec.start(500);
      setRetryFile(null);
      setElapsed(0);
      setStartedAt(performance.now());
      setPhase("recording");
    } catch {
      releaseRecording.current?.();
      stream?.getTracks().forEach((track) => track.stop());
      if (signal.aborted) return;
      setError(
        "Microphone access is unavailable. Check browser permissions or type your answer.",
      );
      idle();
    }
  };

  return {
    phase,
    error,
    elapsed,
    analyser,
    play,
    stopPlayback: () => {
      releasePlayer.current?.();
      idle();
    },
    toggleRecording,
    canRetry: retryFile !== null,
    retry: () => {
      const signal = lifetime.current?.signal;
      if (retryFile && signal && !actionInProgress.current)
        void transcribe(retryFile, signal);
    },
  };
}
