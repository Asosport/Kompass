import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import AudioCapture, { type AudioCaptureHandle } from "../components/AudioCapture";
import DocumentUpload from "../components/DocumentUpload";
import LiveTranscript from "../components/LiveTranscript";
import StructuredEventFeed from "../components/StructuredEventFeed";
import { useMeetingContext } from "../context/MeetingContext";
import { apiFetch, apiUrl, errorDetail, meetingUrl } from "../lib/api";
import type { TeamMember } from "../lib/types";
import RunWarnings from "../components/RunWarnings";

const SAMPLE_URL = "/sample_meetings/kickoff_transcript.txt";

/** "Ana Lopez - engagement lead" -> { name, role }, one person per line. */
function parseTeam(text: string): TeamMember[] {
  return text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => {
      const [name, ...rest] = line.split(/\s+[-–:]\s+|,\s*/);
      return { name: name.trim(), role: rest.join(" ").trim() };
    })
    .filter((m) => m.name.length > 0)
    .slice(0, 30);
}

export default function MeetingPage() {
  const {
    meetingId,
    meeting,
    loadState,
    start,
    newMeeting,
    pastedTranscript,
    clarifications,
    transcriptLines,
    events,
    isStreaming,
    isDone,
    error,
    status,
    backendPcmFrames,
  } = useMeetingContext();
  const audioRef = useRef<AudioCaptureHandle>(null);
  const [transcript, setTranscript] = useState(
    "Client wants a dashboard quickly but priorities and success metrics are still vague."
  );
  const [liveStarted, setLiveStarted] = useState(false);
  const [backendOk, setBackendOk] = useState<boolean | null>(null);
  const [liveHint, setLiveHint] = useState<string | null>(null);
  const [teamText, setTeamText] = useState("");
  const [liveEnding, setLiveEnding] = useState(false);
  const team = parseTeam(teamText);
  const liveMode = liveStarted || meeting?.mode === "live";
  const hasRun = loadState !== "fresh";

  // A reopened meeting shows the inputs it ran with.
  useEffect(() => {
    if (meeting?.team.length) {
      setTeamText(meeting.team.map((m) => (m.role ? `${m.name} - ${m.role}` : m.name)).join("\n"));
    }
  }, [meeting]);

  useEffect(() => {
    if (pastedTranscript) setTranscript(pastedTranscript);
  }, [pastedTranscript]);

  // Switching meetings resets the per-meeting UI.
  useEffect(() => {
    setLiveStarted(false);
    setLiveEnding(false);
    setLiveHint(null);
  }, [meetingId]);

  useEffect(() => {
    const check = async () => {
      try {
        const res = await fetch(apiUrl("/health"));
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
    setLiveStarted(false);
    setLiveHint(null);
    start({ transcript, team });
  };

  const stopLiveMeeting = async () => {
    setLiveEnding(true);
    setLiveHint("Meeting ended. Drafting the follow-up, plan and status update…");
    try {
      await apiFetch(meetingUrl(meetingId, "/live/stop"), { method: "POST" });
    } catch {
      /* closing the audio socket below also ends the session */
    }
    await audioRef.current?.stop();
    // Keep the SSE stream open: the drafts arrive on it after audio ends.
  };

  const testWhisperPipeline = async () => {
    if (!isStreaming || !liveStarted) {
      setLiveHint("Start a live meeting first, then run the pipeline test.");
      return;
    }
    setLiveHint("Injecting demo speech into Whisper pipeline…");
    const url = meetingUrl(meetingId, "/live/inject-demo");
    try {
      const res = await apiFetch(url, { method: "POST" });
      if (!res.ok) {
        setLiveHint(`Pipeline test failed (HTTP ${res.status}): ${await errorDetail(res)}`);
        return;
      }
      const data = (await res.json()) as { status?: string; frames?: number; message?: string };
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
    setLiveStarted(true);
    setLiveEnding(false);
    setLiveHint("Starting live session. Allow the microphone when prompted.");
    try {
      start({ live: true, team });
      await audioRef.current?.prepareConnection();
      await audioRef.current?.startConsultant();
      setLiveHint(
        "Listening. The first transcript line appears after your first pause (a few seconds)."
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
    a.download = `${meetingId}_status.docx`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-6">
      <RunWarnings />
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

      <AudioCapture ref={audioRef} meetingId={meetingId} liveActive={liveStarted && isStreaming} />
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

          <div className="mt-4 flex items-center justify-between gap-3 rounded-md bg-slate-50 px-3 py-2">
            <div className="min-w-0 text-sm">
              <span className="text-slate-500">Meeting </span>
              <code className="text-xs text-slate-800">{meetingId}</code>
              {meeting?.title ? (
                <p className="truncate text-xs text-slate-600" title={meeting.title}>
                  {meeting.title}
                </p>
              ) : null}
            </div>
            <button
              type="button"
              onClick={newMeeting}
              disabled={isStreaming && liveStarted && !liveEnding}
              className="shrink-0 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              New meeting
            </button>
          </div>
          {loadState === "loading" ? (
            <p className="mt-2 text-xs text-slate-500">Loading this meeting…</p>
          ) : hasRun && !isStreaming ? (
            <p className="mt-2 text-xs text-slate-500">
              This meeting has already run{meeting?.status === "interrupted" ? " (interrupted)" : ""}. Start a
              new meeting to run again.
            </p>
          ) : null}

          <label className="mt-4 block text-sm font-medium text-slate-700" htmlFor="team">
            Team (optional, one per line: <span className="font-normal">Name - role</span>)
          </label>
          <textarea
            id="team"
            className="mt-1 h-20 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            placeholder={"Ana Lopez - engagement lead\nBo Chen - data analyst"}
            value={teamText}
            onChange={(e) => setTeamText(e.target.value)}
            disabled={isStreaming || hasRun}
          />
          <p className="mt-1 text-xs text-slate-500">
            {team.length > 0
              ? `Tasks will be assigned to these ${team.length} people.`
              : "Without a team, tasks get suggested roles instead of names."}
          </p>

          <label className="mt-4 block text-sm font-medium text-slate-700" htmlFor="transcript">
            Transcript seed text (paste mode only)
          </label>
          <textarea
            id="transcript"
            className="mt-1 h-32 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            value={transcript}
            onChange={(e) => setTranscript(e.target.value)}
            disabled={hasRun}
          />

          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => void loadSample()}
              disabled={hasRun}
              className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              Load sample transcript
            </button>
            <button
              type="button"
              onClick={startPasteRun}
              disabled={hasRun}
              className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
            >
              {isStreaming && !liveMode ? "Streaming…" : "Run transcript"}
            </button>
            <button
              type="button"
              onClick={() => void startLiveMeeting()}
              disabled={hasRun}
              className="rounded-md bg-emerald-700 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
            >
              {isStreaming && liveMode ? "Live meeting…" : "Start live meeting"}
            </button>
            {isStreaming && liveMode && liveEnding ? (
              <span className="self-center text-sm text-slate-600">Drafting outputs…</span>
            ) : isStreaming && liveStarted ? (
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
            ) : isStreaming && liveMode ? (
              <span className="self-center text-sm text-slate-600">Audio ended. Drafting outputs…</span>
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
                  Download status .docx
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
