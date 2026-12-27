"use client";

import { useEffect, useRef, useState } from "react";
import { type Chat, open, request } from "@/lib/api";
import { Icon } from "@/components/icons";

const MAX_SECONDS = 28; // Sarvam takes up to 30
const SILENCE = 0.02; // the loudest moment, from 0 to 1. Sarvam invents words, even "yes", for a silent recording
const TYPES = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"];

const NOTHING_HEARD = "We did not hear anything. Please try again.";

type Step = "idle" | "asking" | "recording" | "reading";

const ROUND = "flex size-11 shrink-0 items-center justify-center rounded-full disabled:opacity-50";

/** Records after a warning, and gives back the text so that the customer can check it before sending. */
export function Microphone({
  token,
  labels,
  onText,
}: {
  token: string;
  labels: Chat["labels"];
  onText: (text: string) => void;
}) {
  const [step, setStep] = useState<Step>("idle");
  const [seconds, setSeconds] = useState(0);
  const [problem, setProblem] = useState<string | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const recorder = useRef<MediaRecorder | null>(null);

  useEffect(() => () => release(recorder.current), []);

  useEffect(() => {
    if (step !== "recording") return;
    const timer = setInterval(() => setSeconds((old) => old + 1), 1000);
    const limit = setTimeout(() => stop(recorder.current), MAX_SECONDS * 1000);
    return () => {
      clearInterval(timer);
      clearTimeout(limit);
    };
  }, [step]);

  async function start() {
    dialog.current?.close();
    setProblem(null);
    const type = typeof MediaRecorder === "undefined" ? undefined : TYPES.find((one) => MediaRecorder.isTypeSupported(one));
    if (!type || !navigator.mediaDevices) {
      setProblem("This browser cannot record. Please type your message.");
      return;
    }
    setStep("asking");
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      setStep("idle");
      setProblem("We cannot use the microphone. Please allow it in your browser, or type your message.");
      return;
    }
    const pieces: Blob[] = [];
    const loudest = measure(stream);
    const made = new MediaRecorder(stream, { mimeType: type, audioBitsPerSecond: 32_000 });
    recorder.current = made;
    made.ondataavailable = ({ data }) => pieces.push(data);
    made.onstop = () => {
      stream.getTracks().forEach((track) => track.stop());
      if (loudest() < SILENCE) {
        setStep("idle");
        setProblem(NOTHING_HEARD);
        return;
      }
      void read(new Blob(pieces, { type: type.split(";")[0] }));
    };
    made.start();
    setSeconds(0);
    setStep("recording");
  }

  async function read(audio: Blob) {
    setStep("reading");
    try {
      const { text } = await request<{ text: string }>("/chat/voice", {
        method: "POST",
        headers: { "Content-Type": audio.type, "X-Chat-Token": token },
        body: audio,
      });
      if (text) onText(text);
      else setProblem(NOTHING_HEARD);
    } catch {
      setProblem("We could not turn that into text. Please try again, or type your message.");
    }
    setStep("idle");
  }

  return (
    <>
      {step === "recording" ? (
        <button
          type="button"
          onClick={() => stop(recorder.current)}
          aria-label={labels.stop}
          title={labels.stop}
          className={`${ROUND} w-auto gap-2 bg-bad px-4 text-sm font-medium text-white`}
        >
          <span aria-hidden="true" className="size-3 rounded-sm bg-white" />
          <span aria-hidden="true" className="tabular-nums">{`0:${String(seconds).padStart(2, "0")}`}</span>
        </button>
      ) : (
        <button
          type="button"
          onClick={() => dialog.current?.showModal()}
          disabled={step !== "idle"}
          aria-label={labels.speak}
          title={labels.speak}
          className={`${ROUND} bg-background text-chat-green shadow-xs enabled:hover:bg-side ${step === "reading" ? "animate-pulse" : ""}`}
        >
          <Icon name="mic" className="size-5" />
        </button>
      )}

      {problem && (
        <p role="alert" lang="en" className="absolute inset-x-3 bottom-full mb-1 rounded-lg bg-bad-soft px-4 py-2 text-sm text-bad">
          {problem}
        </p>
      )}

      <dialog
        ref={dialog}
        aria-label={labels.speak}
        className="m-auto w-[min(26rem,calc(100vw-2rem))] rounded-lg bg-background p-5 text-foreground shadow-lg backdrop:bg-black/40"
      >
        <p className="text-[0.9375rem]">{labels.voice_note}</p>
        <div lang="en" className="mt-4 rounded-md bg-side p-3 text-sm">
          <p className="font-semibold">Note for judges</p>
          <p className="mt-1">
            Voice is a demo feature. In the future we could run the speech model inside our own backend, so recordings never
            leave our system.
          </p>
        </div>
        <div className="mt-5 flex justify-end gap-2">
          <button type="button" onClick={() => dialog.current?.close()} className="rounded px-4 py-2 text-sm font-medium hover:bg-side">
            {labels.cancel}
          </button>
          <button type="button" onClick={start} className="rounded bg-chat-green px-4 py-2 text-sm font-medium text-white">
            {labels.start}
          </button>
        </div>
      </dialog>
    </>
  );
}

/** Listens to the loudness of a recording. Call the result once, at the end, to get the loudest moment. */
function measure(stream: MediaStream): () => number {
  const context = new AudioContext();
  const analyser = context.createAnalyser();
  context.createMediaStreamSource(stream).connect(analyser);
  const wave = new Float32Array(analyser.fftSize);
  let loudest = 0;
  const timer = setInterval(() => {
    analyser.getFloatTimeDomainData(wave);
    for (const value of wave) loudest = Math.max(loudest, Math.abs(value));
  }, 40);
  return () => {
    clearInterval(timer);
    void context.close();
    return loudest;
  };
}

function stop(recorder: MediaRecorder | null) {
  if (recorder?.state === "recording") recorder.stop();
}

/** The page is closing, so the recording is dropped instead of sent. */
function release(recorder: MediaRecorder | null) {
  if (recorder?.state !== "recording") return;
  recorder.onstop = null;
  recorder.stop();
  recorder.stream.getTracks().forEach((track) => track.stop());
}

let playing: HTMLAudioElement | null = null;

/** Reads one reply out. Starting another one stops the first. */
export function Listen({ token, id, label }: { token: string; id: number; label: string }) {
  const [state, setState] = useState<"idle" | "loading" | "failed">("idle");

  async function play() {
    playing?.pause();
    const audio = (playing = new Audio());
    setState("loading");
    try {
      const response = await open(`/chat/speech/${id}`, { headers: { "X-Chat-Token": token } });
      const url = URL.createObjectURL(await response.blob());
      audio.onended = () => URL.revokeObjectURL(url);
      audio.src = url;
      if (playing === audio) await audio.play();
      setState("idle");
    } catch {
      setState(playing === audio ? "failed" : "idle");
    }
  }

  return (
    <button
      type="button"
      onClick={play}
      disabled={state === "loading"}
      className="mt-0.5 flex items-center gap-1 rounded px-1.5 py-1 text-xs text-muted hover:text-foreground disabled:opacity-50"
    >
      <Icon name="speaker" className="size-3.5" />
      {state === "failed" ? <span lang="en">Not available. Try again</span> : label}
    </button>
  );
}
