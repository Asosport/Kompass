import { useCallback, useRef } from "react";
import { useMeetingContext } from "../context/MeetingContext";
import { meetingUrl } from "../lib/api";
import { consumeSseResponse } from "../lib/sseClient";
import type { TeamMember } from "../lib/types";

export type StreamEvent = {
  event: string;
  source: string;
  message: string;
  timestamp: string;
  data?: Record<string, unknown>;
};

export type Clarification = {
  priority: string;
  question: string;
  rationale: string;
  timestamp: string;
};

export type TranscriptLine = {
  speaker: string;
  text: string;
  start: number;
  end: number;
  timestamp: string;
};

export type MeetingStreamState = {
  events: StreamEvent[];
  clarifications: Clarification[];
  transcriptLines: TranscriptLine[];
  synthesis: Record<string, unknown> | null;
  draftEmail: { subject: string; body: string; eml_filename: string; eml_base64: string } | null;
  draftBrief: string | null;
  plan: Record<string, unknown> | null;
  assignments: { mode: "team" | "roles"; assignments: Array<Record<string, unknown>> } | null;
  status: Record<string, unknown> | null;
  backendPcmFrames: number;
  isStreaming: boolean;
  isDone: boolean;
  error: string | null;
};

function applyEvent(prev: MeetingStreamState, raw: StreamEvent): MeetingStreamState {
  const next: MeetingStreamState = {
    ...prev,
    events: [...prev.events, raw]
  };

  const data = raw.data ?? {};

  if (raw.event === "clarification" && data.question) {
    next.clarifications = [
      ...prev.clarifications,
      {
        priority: String(data.priority ?? "medium"),
        question: String(data.question),
        rationale: String(data.rationale ?? ""),
        timestamp: raw.timestamp
      }
    ];
  }

  if (raw.event === "update" && typeof data.pcm_frames === "number") {
    next.backendPcmFrames = data.pcm_frames;
  }

  if (raw.event === "transcript") {
    const text = String(data.text ?? raw.message ?? "").trim();
    if (text) {
      next.transcriptLines = [
        ...prev.transcriptLines,
        {
          speaker: String(data.speaker ?? "unknown"),
          text,
          start: Number(data.start ?? 0),
          end: Number(data.end ?? 0),
          timestamp: raw.timestamp
        }
      ];
    }
  }

  if (raw.event === "synthesis") {
    next.synthesis = data;
  }
  if (raw.event === "draft_email") {
    next.draftEmail = {
      subject: String(data.subject ?? ""),
      body: String(data.body ?? ""),
      eml_filename: String(data.eml_filename ?? "followup.eml"),
      eml_base64: String(data.eml_base64 ?? "")
    };
  }
  if (raw.event === "draft_brief") {
    next.draftBrief = String(data.text ?? "");
  }
  if (raw.event === "plan") {
    next.plan = data;
  }
  if (raw.event === "assignments") {
    next.assignments = data as MeetingStreamState["assignments"];
  }
  if (raw.event === "status") {
    next.status = data;
  }
  if (raw.event === "error") {
    next.error = raw.message || "The run failed on the server.";
  }
  if (raw.event === "done") {
    next.isDone = true;
    next.isStreaming = false;
    next.error = null;
  }

  return next;
}

export function useMeetingStream() {
  const { meetingId, mergeStreamState, resetStream } = useMeetingContext();
  const abortRef = useRef<AbortController | null>(null);

  const dispatchSse = useCallback(
    (eventName: string, rawData: string) => {
      try {
        const payload = JSON.parse(rawData) as {
          source?: string;
          message?: string;
          timestamp?: string;
          data?: Record<string, unknown>;
        };
        const streamEvent: StreamEvent = {
          event: eventName,
          source: payload.source ?? "unknown",
          message: payload.message ?? "",
          timestamp: payload.timestamp ?? new Date().toISOString(),
          data: payload.data
        };
        mergeStreamState((prev) => applyEvent(prev, streamEvent));
      } catch {
        mergeStreamState({ error: "Failed to parse SSE payload." });
      }
    },
    [mergeStreamState]
  );

  const stop = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    mergeStreamState({ isStreaming: false });
  }, [mergeStreamState]);

  const start = useCallback(
    (options: { transcript?: string; live?: boolean; team?: TeamMember[] }) => {
      stop();
      resetStream();
      mergeStreamState({ isStreaming: true, isDone: false, error: null });

      const streamUrl = meetingUrl(meetingId, "/stream");

      const controller = new AbortController();
      abortRef.current = controller;

      void (async () => {
        try {
          const response = await fetch(streamUrl, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              transcript: options.transcript ?? "",
              live: Boolean(options.live),
              team: options.team ?? []
            }),
            signal: controller.signal
          });

          if (!response.ok) {
            const detail = await response.text().catch(() => response.statusText);
            throw new Error(`Backend rejected the run (${response.status}): ${detail}`);
          }

          await consumeSseResponse(
            response,
            (eventName, data) => dispatchSse(eventName, data),
            controller.signal
          );

          mergeStreamState((prev) =>
            prev.isDone ? prev : { ...prev, isStreaming: false, isDone: !prev.error }
          );
        } catch (err) {
          if (controller.signal.aborted) {
            return;
          }
          const message = err instanceof Error ? err.message : "Stream connection failed.";
          mergeStreamState((prev) => ({
            isStreaming: false,
            isDone: prev.isDone,
            error:
              message === "Failed to fetch"
                ? "Cannot reach the backend. Start uvicorn on port 8000, then reload this page."
                : message
          }));
        }
      })();
    },
    [meetingId, mergeStreamState, resetStream, stop, dispatchSse]
  );

  return { start, stop };
}
