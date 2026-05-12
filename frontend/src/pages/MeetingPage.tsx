import { useMemo, useState } from "react";
import AudioCapture from "../components/AudioCapture";
import ClarificationPanel, { type StreamEvent } from "../components/ClarificationPanel";

const API_BASE = "http://localhost:8000";

export default function MeetingPage() {
  const [meetingId, setMeetingId] = useState("kickoff-001");
  const [transcript, setTranscript] = useState(
    "Client wants a dashboard quickly but priorities and success metrics are still vague."
  );
  const [events, setEvents] = useState<StreamEvent[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);

  const streamUrl = useMemo(() => {
    const params = new URLSearchParams({ transcript });
    return `${API_BASE}/api/meetings/${encodeURIComponent(meetingId)}/clarifications/stream?${params.toString()}`;
  }, [meetingId, transcript]);

  const startStream = () => {
    setEvents([]);
    setIsStreaming(true);

    const source = new EventSource(streamUrl);

    const pushEvent = (event: string, payload: unknown) => {
      if (!payload || typeof payload !== "object") {
        return;
      }

      const data = payload as { source?: string; message?: string; timestamp?: string };
      setEvents((current) => [
        ...current,
        {
          event,
          source: data.source ?? "unknown",
          message: data.message ?? "",
          timestamp: data.timestamp ?? new Date().toISOString()
        }
      ]);
    };

    source.addEventListener("update", (raw) => {
      pushEvent("update", JSON.parse(raw.data));
    });

    source.addEventListener("clarification", (raw) => {
      pushEvent("clarification", JSON.parse(raw.data));
    });

    source.addEventListener("done", (raw) => {
      pushEvent("done", JSON.parse(raw.data));
      setIsStreaming(false);
      source.close();
    });

    source.onerror = () => {
      setIsStreaming(false);
      source.close();
      setEvents((current) => [
        ...current,
        {
          event: "error",
          source: "frontend",
          message: "Connection failed. Ensure backend is running on localhost:8000.",
          timestamp: new Date().toISOString()
        }
      ]);
    };
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-6">
      <AudioCapture meetingId={meetingId} />
      <div className="grid gap-6 lg:grid-cols-[1fr_1fr]">
      <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
        <h2 className="text-lg font-semibold text-slate-900">Meeting input</h2>
        <p className="mt-1 text-sm text-slate-600">Kick off a placeholder orchestrator run.</p>

        <label className="mt-4 block text-sm font-medium text-slate-700" htmlFor="meeting-id">
          Meeting ID
        </label>
        <input
          id="meeting-id"
          className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          value={meetingId}
          onChange={(event) => setMeetingId(event.target.value)}
        />

        <label className="mt-4 block text-sm font-medium text-slate-700" htmlFor="transcript">
          Transcript seed text
        </label>
        <textarea
          id="transcript"
          className="mt-1 h-40 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          value={transcript}
          onChange={(event) => setTranscript(event.target.value)}
        />

        <button
          type="button"
          onClick={startStream}
          disabled={isStreaming}
          className="mt-4 rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-60"
        >
          {isStreaming ? "Streaming..." : "Start SSE stream"}
        </button>
      </section>

      <ClarificationPanel events={events} />
      </div>
    </div>
  );
}

