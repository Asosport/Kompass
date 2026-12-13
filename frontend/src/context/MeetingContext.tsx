import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode
} from "react";
import {
  apiFetch,
  AuthRequiredError,
  errorDetail,
  meetingUrl,
  newMeetingId
} from "../lib/api";
import {
  applyEvent,
  initialMeetingState,
  type MeetingStreamState,
  type StreamEvent
} from "../lib/meetingState";
import { consumeSseResponse } from "../lib/sseClient";
import type { TeamMember } from "../lib/types";

const CURRENT_MEETING_KEY = "kompass_meeting";

export type MeetingMeta = {
  id: string;
  title: string;
  mode: "live" | "transcript";
  status: "running" | "done" | "error" | "interrupted";
  team: TeamMember[];
  created_at: string;
};

/** "fresh": this id has never run. "loading": fetching a stored meeting. */
export type LoadState = "fresh" | "loading" | "loaded";

type StartOptions = { transcript?: string; live?: boolean; team?: TeamMember[] };

type MeetingContextValue = MeetingStreamState & {
  meetingId: string;
  meeting: MeetingMeta | null;
  loadState: LoadState;
  /** Start a run for the current (fresh) meeting and follow its events. */
  start: (options: StartOptions) => void;
  /** Stop following the event stream. The server-side run keeps going. */
  detach: () => void;
  openMeeting: (id: string) => void;
  newMeeting: () => void;
};

const MeetingContext = createContext<MeetingContextValue | null>(null);

function initialMeetingId(): string {
  // ?m=<id> opens a specific meeting (shareable link). Strip it afterwards so
  // a later reload restores whatever meeting is current, not this one.
  const params = new URLSearchParams(window.location.search);
  const fromUrl = params.get("m");
  if (fromUrl) {
    params.delete("m");
    const query = params.toString();
    window.history.replaceState(null, "", `${window.location.pathname}${query ? `?${query}` : ""}`);
    return fromUrl;
  }
  try {
    return window.localStorage.getItem(CURRENT_MEETING_KEY) || newMeetingId();
  } catch {
    return newMeetingId();
  }
}

function connectionError(err: unknown): string {
  if (err instanceof AuthRequiredError) return err.message;
  const message = err instanceof Error ? err.message : "Stream connection failed.";
  return message === "Failed to fetch"
    ? "Cannot reach the backend. Start uvicorn on port 8000, then reload this page."
    : message;
}

export function MeetingProvider({ children }: { children: ReactNode }) {
  const [meetingId, setMeetingId] = useState(initialMeetingId);
  const [meeting, setMeeting] = useState<MeetingMeta | null>(null);
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [stream, setStream] = useState<MeetingStreamState>(initialMeetingState);
  const abortRef = useRef<AbortController | null>(null);
  // Set when this tab creates the id itself, so there is nothing to load.
  const freshIds = useRef(new Set<string>());

  const merge = useCallback(
    (partial: Partial<MeetingStreamState> | ((prev: MeetingStreamState) => Partial<MeetingStreamState>)) =>
      setStream((prev) => ({ ...prev, ...(typeof partial === "function" ? partial(prev) : partial) })),
    []
  );

  const detach = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    merge({ isStreaming: false });
  }, [merge]);

  const refreshMeta = useCallback(async (id: string) => {
    try {
      const res = await apiFetch(meetingUrl(id));
      if (res.ok) setMeeting((await res.json()) as MeetingMeta);
    } catch {
      /* metadata is a nicety; the event stream is what matters */
    }
  }, []);

  /** Read SSE from ``response`` into state until the run ends or we detach. */
  const follow = useCallback(
    async (id: string, response: Response, controller: AbortController) => {
      await consumeSseResponse(
        response,
        (eventName, raw) => {
          try {
            const payload = JSON.parse(raw) as Omit<StreamEvent, "event">;
            const event: StreamEvent = {
              event: eventName,
              source: payload.source ?? "unknown",
              message: payload.message ?? "",
              timestamp: payload.timestamp ?? new Date().toISOString(),
              data: payload.data
            };
            setStream((prev) => applyEvent(prev, event));
          } catch {
            merge({ error: "Failed to parse an event from the server." });
          }
        },
        controller.signal
      );
      if (controller.signal.aborted) return;
      merge((prev) => ({ isStreaming: false, isDone: prev.isDone }));
      void refreshMeta(id);
    },
    [merge, refreshMeta]
  );

  // Load (replay, or re-attach to) whatever meeting is selected.
  useEffect(() => {
    try {
      window.localStorage.setItem(CURRENT_MEETING_KEY, meetingId);
    } catch {
      /* private mode */
    }
    if (freshIds.current.has(meetingId)) {
      setLoadState("fresh");
      return;
    }
    const controller = new AbortController();
    abortRef.current?.abort();
    abortRef.current = controller;
    setStream(initialMeetingState);
    setMeeting(null);
    setLoadState("loading");

    void (async () => {
      try {
        const res = await apiFetch(meetingUrl(meetingId, "/stream"), { signal: controller.signal });
        if (res.status === 404 || res.status === 422) {
          setLoadState("fresh");
          return;
        }
        if (!res.ok) throw new Error(await errorDetail(res));
        setLoadState("loaded");
        void refreshMeta(meetingId);
        merge({ isStreaming: true });
        await follow(meetingId, res, controller);
      } catch (err) {
        if (controller.signal.aborted) return;
        setLoadState("fresh");
        merge({ isStreaming: false, error: connectionError(err) });
      }
    })();
    return () => controller.abort();
  }, [meetingId, follow, merge, refreshMeta]);

  const start = useCallback(
    (options: StartOptions) => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      setStream({ ...initialMeetingState, isStreaming: true });
      setLoadState("loaded");
      const id = meetingId;

      void (async () => {
        try {
          const response = await apiFetch(meetingUrl(id, "/stream"), {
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
            const detail = await errorDetail(response);
            if (response.status !== 409) setLoadState("fresh");
            throw new Error(detail);
          }
          void refreshMeta(id);
          await follow(id, response, controller);
        } catch (err) {
          if (controller.signal.aborted) return;
          merge({ isStreaming: false, error: connectionError(err) });
        }
      })();
    },
    [meetingId, follow, merge, refreshMeta]
  );

  const openMeeting = useCallback((id: string) => {
    freshIds.current.delete(id);
    setMeetingId(id);
  }, []);

  const newMeeting = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    const id = newMeetingId();
    freshIds.current.add(id);
    setStream(initialMeetingState);
    setMeeting(null);
    setMeetingId(id);
  }, []);

  const value = useMemo(
    () => ({ ...stream, meetingId, meeting, loadState, start, detach, openMeeting, newMeeting }),
    [stream, meetingId, meeting, loadState, start, detach, openMeeting, newMeeting]
  );

  return <MeetingContext.Provider value={value}>{children}</MeetingContext.Provider>;
}

export function useMeetingContext() {
  const ctx = useContext(MeetingContext);
  if (!ctx) {
    throw new Error("useMeetingContext must be used within MeetingProvider");
  }
  return ctx;
}
