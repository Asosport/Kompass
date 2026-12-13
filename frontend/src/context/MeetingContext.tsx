import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode
} from "react";
import type { MeetingStreamState } from "../hooks/useMeetingStream";
import { newMeetingId } from "../lib/api";

const initialState: MeetingStreamState = {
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
  error: null
};

type MeetingContextValue = MeetingStreamState & {
  meetingId: string;
  setMeetingId: (id: string) => void;
  mergeStreamState: (
    partial: Partial<MeetingStreamState> | ((prev: MeetingStreamState) => Partial<MeetingStreamState>)
  ) => void;
  resetStream: () => void;
};

const MeetingContext = createContext<MeetingContextValue | null>(null);

export function MeetingProvider({ children }: { children: ReactNode }) {
  const [meetingId, setMeetingId] = useState(newMeetingId);
  const [stream, setStream] = useState<MeetingStreamState>(initialState);

  const mergeStreamState = useCallback(
    (
      partial: Partial<MeetingStreamState> | ((prev: MeetingStreamState) => Partial<MeetingStreamState>)
    ) => {
      setStream((prev) => ({
        ...prev,
        ...(typeof partial === "function" ? partial(prev) : partial)
      }));
    },
    []
  );

  const resetStream = useCallback(() => {
    setStream(initialState);
  }, []);

  const value = useMemo(
    () => ({
      meetingId,
      setMeetingId,
      mergeStreamState,
      resetStream,
      ...stream
    }),
    [meetingId, stream, mergeStreamState, resetStream]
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
