/**
 * Client-side meeting state, built by folding server events in order. The
 * same reducer handles live events and the replay of a stored meeting, so a
 * reopened meeting looks exactly like it did when it ran.
 */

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
  /** The transcript of a paste-mode run, kept apart from live transcript lines. */
  pastedTranscript: string | null;
  /** Server warnings, e.g. "no API key" or "Claude calls failed". */
  warnings: string[];
};

export const initialMeetingState: MeetingStreamState = {
  events: [],
  clarifications: [],
  transcriptLines: [],
  synthesis: null,
  draftEmail: null,
  draftBrief: null,
  plan: null,
  assignments: null,
  status: null,
  backendPcmFrames: 0,
  isStreaming: false,
  isDone: false,
  error: null,
  pastedTranscript: null,
  warnings: [],
};

export function applyEvent(prev: MeetingStreamState, raw: StreamEvent): MeetingStreamState {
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

  if (raw.event === "transcript" && raw.source === "paste") {
    next.pastedTranscript = String(data.text ?? "");
  } else if (raw.event === "transcript") {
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
  if (raw.event === "warning" && raw.message && !prev.warnings.includes(raw.message)) {
    next.warnings = [...prev.warnings, raw.message];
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
