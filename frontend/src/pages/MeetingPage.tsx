import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import AudioCapture, { type AudioCaptureHandle } from "../components/AudioCapture";
import DocumentUpload from "../components/DocumentUpload";
import LiveTranscript from "../components/LiveTranscript";
import StructuredEventFeed from "../components/StructuredEventFeed";
import { useMeetingContext } from "../context/MeetingContext";
import { useMeetingStream } from "../hooks/useMeetingStream";

const SAMPLE_URL = "/sample_meetings/kickoff_transcript.txt";
const API_BASE = (import.meta.env.VITE_API_BASE || "").replace(/\/$/, "");

export default function MeetingPage() {
  const {
    meetingId,
    setMeetingId,
    clarifications,
    transcriptLines,
    events,
    isStreaming,
    isDone,
    error,
    status,
    backendPcmFrames,
  } = useMeetingContext();
  const { start, stop } = useMeetingStream();
  const audioRef = useRef<AudioCaptureHandle>(null);
  const [transcript, setTranscript] = useState(
    "Client wants a dashboard quickly but priorities and success metrics are still vague."
  );
  const [liveMode, setLiveMode] = useState(false);
  const [backendOk, setBackendOk] = useState<boolean | null>(null);
  const [liveHint, setLiveHint] = useState<string | null>(null);

  useEffect(() => {
    const check = async () => {
      try {
        const res = await fetch("/health");
        setBackendOk(res.ok);
      } catch {
        setBackendOk(false);
      }
    };
    void check();
    const id = window.setInterval(() => void check(), 8000);
    return () => window.clearInterval(id);
  }, []);

  const loadSample = async () => {
    try {
      const res = await fetch(SAMPLE_URL);
      const text = await res.text();
      setTranscript(text);
    } catch {
      setTranscript(
        "Client wants a single analytics dashboard by June 1 with revenue and pipeline metrics."
      );
    }
  };

  const startPasteRun = () => {
    setLiveMode(false);
    setLiveHint(null);
    start({ transcript });
  };

  const stopLiveMeeting = async () => {
    setLiveHint("Finishing live session…");
    const stopUrl = API_BASE
      ? `${API_BASE}/api/meetings/${encodeURIComponent(meetingId)}/live/stop`
      : `/api/meetings/${encodeURIComponent(meetingId)}/live/stop`;
    try {
      await fetch(stopUrl, { method: "POST" });
    } catch {
      /* WS close still triggers end_pcm_stream */
    }
    await audioRef.current?.stop();
    stop();
  };

  const testWhisperPipeline = async () => {
    if (!isStreaming || !liveMode) {
      setLiveHint("Start a live meeting first, then run the pipeline test.");
      return;
    }
    setLiveHint("Injecting demo speech into Whisper pipeline…");
    const url = API_BASE
      ? `${API_BASE}/api/meetings/${encodeURIComponent(meetingId)}/live/inject-demo`
      : `/api/meetings/${encodeURIComponent(meetingId)}/live/inject-demo`;
    try {
      const res = await fetch(url, { method: "POST" });
      let data: { status?: string; frames?: number; message?: string; detail?: string };
      try {
        data = (await res.json()) as typeof data;
      } catch {
        data = {};
      }
      if (!res.ok) {
        const detail = data.message ?? data.detail ?? res.statusText;
        setLiveHint(
          `Pipeline test HTTP ${res.status}: ${detail}. Restart the backend (uvicorn) to load new routes.`
        );
        return;
      }
      if (data.status === "injected") {
        setLiveHint(
          `Demo audio sent (${data.frames ?? "?"} frames). Transcript lines should appear in ~30–90s.`
        );
      } else {
        setLiveHint(data.message ?? `Pipeline test failed (status: ${data.status ?? "unknown"}).`);
      }
    } catch (err) {
      setLiveHint(err instanceof Error ? err.message : "Pipeline test request failed.");
    }
  };

  const startLiveMeeting = async () => {
    setLiveMode(true);
    setLiveHint("Connecting audio channel…");
    try {
      setLiveHint("Starting live stream — allow microphone when prompted.");
      await audioRef.current?.prepareConnection();
      start({ live: true });
      await new Promise((r) => setTimeout(r, 300));
      await audioRef.current?.startConsultant();
      setLiveHint(
        "Listening — watch the green meter. First transcript line usually appears within ~10 seconds."
      );
    } catch (err) {
      setLiveHint(err instanceof Error ? err.message : "Could not start live meeting.");
    }
  };

  const downloadDocx = () => {
    const b64 = status?.docx_base64 as string | undefined;
    if (!b64) return;
    const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
    const blob = new Blob([bytes], {
      type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "weekly_status.docx";
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-6">
      {backendOk === false ? (
        <div
          role="alert"
          className="rounded-md border border-rose-300 bg-rose-50 px-4 py-3 text-sm text-rose-900"
        >
          Backend is not reachable. Run{" "}
          <code className="text-xs">uvicorn app.main:app --reload --port 8000</code> and{" "}
          <code className="text-xs">npm run dev</code>, then open{" "}
          <strong>http://localhost:5173</strong>.
        </div>
      ) : null}

      <AudioCapture ref={audioRef} meetingId={meetingId} liveActive={liveMode && isStreaming} />
      <DocumentUpload meetingId={meetingId} />

      {liveMode || transcriptLines.length > 0 ? (
        <LiveTranscript
          lines={transcriptLines}
          backendPcmFrames={backendPcmFrames}
          isStreaming={isStreaming && liveMode}
        />
      ) : null}

      <div className="grid gap-6 lg:grid-cols-[1fr_1fr]">
        <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
          <h2 className="text-lg font-semibold text-slate-900">Meeting input</h2>
          <p className="mt-1 text-sm text-slate-600">
            Paste a transcript, or run a <strong>live meeting</strong> with your mic.
          </p>

          <label className="mt-4 block text-sm font-medium text-slate-700" htmlFor="meeting-id">
            Meeting ID
          </label>
          <input
            id="meeting-id"
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            value={meetingId}
            onChange={(e) => setMeetingId(e.target.value)}
            disabled={isStreaming}
          />

          <label className="mt-4 block text-sm font-medium text-slate-700" htmlFor="transcript">
            Transcript seed text (paste mode only)
          </label>
          <textarea
            id="transcript"
            className="mt-1 h-32 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            value={transcript}
            onChange={(e) => setTranscript(e.target.value)}
            disabled={liveMode && isStreaming}
          />

          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => void loadSample()}
              disabled={isStreaming && liveMode}
              className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              Load sample transcript
            </button>
            <button
              type="button"
              onClick={startPasteRun}
              disabled={isStreaming}
              className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
            >
              {isStreaming && !liveMode ? "Streaming…" : "Run transcript"}
            </button>
            <button
              type="button"
              onClick={() => void startLiveMeeting()}
              disabled={isStreaming}
              className="rounded-md bg-emerald-700 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
            >
              {isStreaming && liveMode ? "Live meeting…" : "Start live meeting"}
            </button>
            {isStreaming && liveMode ? (
              <>
                <button
                  type="button"
                  onClick={() => void testWhisperPipeline()}
                  className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700"
                >
                  Test Whisper (no mic)
                </button>
                <button
                  type="button"
                  onClick={() => void stopLiveMeeting()}
                  className="rounded-md border border-rose-300 px-3 py-2 text-sm font-medium text-rose-700"
                >
                  End live meeting
                </button>
              </>
            ) : isStreaming ? (
              <button
                type="button"
                onClick={stop}
                className="rounded-md border border-rose-300 px-3 py-2 text-sm text-rose-700"
              >
                Stop stream
              </button>
            ) : null}
          </div>

          {liveHint ? <p className="mt-3 text-sm text-emerald-800">{liveHint}</p> : null}
          {error && !isDone ? <p className="mt-3 text-sm text-rose-700">{error}</p> : null}

          {isDone ? (
            <div className="mt-4 flex flex-wrap gap-3 rounded-md border border-emerald-200 bg-emerald-50 p-3">
              <span className="text-sm text-emerald-900">Run complete.</span>
              <Link to="/drafts" className="text-sm font-medium text-emerald-900 underline">
                Review drafts
              </Link>
              <Link to="/plan" className="text-sm font-medium text-emerald-900 underline">
                View plan
              </Link>
              {status?.docx_base64 ? (
                <button
                  type="button"
                  onClick={downloadDocx}
                  className="text-sm font-medium text-emerald-900 underline"
                >
                  Download weekly .docx
                </button>
              ) : null}
            </div>
          ) : null}
        </section>

        <StructuredEventFeed clarifications={clarifications} events={events} />
      </div>
    </div>
  );
}
