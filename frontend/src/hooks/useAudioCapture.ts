import { useCallback, useEffect, useRef, useState } from "react";
import { audioWsUrl } from "../lib/api";
import { describeAudioTrack, startPcmCapture, type PcmCaptureHandle } from "../lib/pcmCapture";
import { AudioWsClient, type SourceLabel, type WsStatus } from "../lib/wsClient";

type SourceKey = "consultant" | "client";

const SOURCE_LABEL: Record<SourceKey, SourceLabel> = { consultant: 0, client: 1 };
const SOUND_THRESHOLD = 0.012;

export type CaptureStatus = "idle" | "starting" | "active" | "stopping" | "error";

export type SourceState = {
  active: boolean;
  level: number;
  isSoundDetected: boolean;
  error: string | null;
};

export type AudioCaptureState = {
  status: CaptureStatus;
  connection: WsStatus;
  consultant: SourceState;
  client: SourceState;
  framesSent: number;
  framesDropped: number;
  micInfo: string | null;
  captureMode: string | null;
  error: string | null;
};

type SourceHandle = {
  stream: MediaStream;
  capture: PcmCaptureHandle;
};

const INITIAL_SOURCE: SourceState = { active: false, level: 0, isSoundDetected: false, error: null };

const INITIAL_STATE: AudioCaptureState = {
  status: "idle",
  connection: "idle",
  consultant: { ...INITIAL_SOURCE },
  client: { ...INITIAL_SOURCE },
  framesSent: 0,
  framesDropped: 0,
  micInfo: null,
  captureMode: null,
  error: null,
};

export function useAudioCapture(meetingId: string, preferredDeviceId?: string) {
  const [state, setState] = useState<AudioCaptureState>(INITIAL_STATE);

  const contextRef = useRef<AudioContext | null>(null);
  const wsRef = useRef<AudioWsClient | null>(null);
  const sourcesRef = useRef<Partial<Record<SourceKey, SourceHandle>>>({});
  const levelsRef = useRef<Record<SourceKey, number>>({ consultant: 0, client: 0 });
  const tickRef = useRef<number | null>(null);

  // Batch meter + stats updates to ~12 fps instead of one render per frame.
  const startTicker = useCallback(() => {
    if (tickRef.current !== null) return;
    tickRef.current = window.setInterval(() => {
      const levels = levelsRef.current;
      levelsRef.current = { consultant: 0, client: 0 };
      const stats = wsRef.current?.stats;
      setState((prev) => ({
        ...prev,
        consultant: {
          ...prev.consultant,
          level: levels.consultant,
          isSoundDetected: levels.consultant >= SOUND_THRESHOLD,
        },
        client: {
          ...prev.client,
          level: levels.client,
          isSoundDetected: levels.client >= SOUND_THRESHOLD,
        },
        framesSent: stats?.framesSent ?? prev.framesSent,
        framesDropped: stats?.framesDropped ?? prev.framesDropped,
      }));
    }, 80);
  }, []);

  const stopTicker = useCallback(() => {
    if (tickRef.current !== null) {
      window.clearInterval(tickRef.current);
      tickRef.current = null;
    }
  }, []);

  const ensureContext = useCallback(async (): Promise<AudioContext> => {
    let ctx = contextRef.current;
    if (!ctx || ctx.state === "closed") {
      ctx = new AudioContext({ latencyHint: "interactive" });
      contextRef.current = ctx;
    }
    if (ctx.state === "suspended") await ctx.resume();
    return ctx;
  }, []);

  /** Open the audio WebSocket. Call before starting any source. */
  const prepareConnection = useCallback(async () => {
    await ensureContext();
    if (!wsRef.current) {
      const ws = new AudioWsClient(audioWsUrl(meetingId));
      ws.onStatus((connection) => setState((prev) => ({ ...prev, connection })));
      wsRef.current = ws;
      ws.connect();
    }
    await wsRef.current.waitForOpen();
  }, [ensureContext, meetingId]);

  const detachSource = useCallback((key: SourceKey) => {
    const handle = sourcesRef.current[key];
    if (!handle) return;
    handle.capture.stop();
    handle.stream.getTracks().forEach((track) => track.stop());
    delete sourcesRef.current[key];
    setState((prev) => ({ ...prev, [key]: { ...INITIAL_SOURCE } }));
  }, []);

  const attachSource = useCallback(
    async (key: SourceKey, stream: MediaStream) => {
      const ctx = await ensureContext();
      await prepareConnection();
      const track = stream.getAudioTracks()[0];
      const warning = track?.muted
        ? "The browser or OS reports this track as muted. Check your system input settings."
        : null;

      const capture = await startPcmCapture(
        ctx,
        stream,
        (pcm, level) => {
          if (level > levelsRef.current[key]) levelsRef.current[key] = level;
          wsRef.current?.send(pcm, SOURCE_LABEL[key]);
        },
        (mode) =>
          setState((prev) => ({
            ...prev,
            captureMode: `${mode} · ${ctx.sampleRate} Hz → 16 kHz · WebSocket (worklet stalled)`,
          }))
      );

      sourcesRef.current[key] = { stream, capture };
      // If the user ends the share from the browser's own UI, detach cleanly.
      track?.addEventListener("ended", () => detachSource(key));
      startTicker();
      setState((prev) => ({
        ...prev,
        [key]: { active: true, level: 0, isSoundDetected: false, error: warning },
        status: "active",
        micInfo: key === "consultant" ? describeAudioTrack(stream) : prev.micInfo,
        captureMode: `${capture.mode} · ${ctx.sampleRate} Hz → 16 kHz · WebSocket`,
        error: warning ?? prev.error,
      }));
    },
    [detachSource, ensureContext, prepareConnection, startTicker]
  );

  const failSource = (key: SourceKey, err: unknown, fallback: string) => {
    const message = err instanceof Error ? err.message : fallback;
    setState((prev) => ({
      ...prev,
      status: prev.consultant.active || prev.client.active ? "active" : "error",
      [key]: { ...INITIAL_SOURCE, error: message },
      error: message,
    }));
  };

  const startConsultant = useCallback(async () => {
    setState((prev) => ({ ...prev, status: "starting", error: null }));
    try {
      const audio: MediaTrackConstraints = {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      };
      if (preferredDeviceId) audio.deviceId = { ideal: preferredDeviceId };
      const stream = await navigator.mediaDevices.getUserMedia({ audio, video: false });
      await attachSource("consultant", stream);
    } catch (err) {
      failSource("consultant", err, "Microphone access denied.");
      throw err;
    }
  }, [attachSource, preferredDeviceId]);

  const startClient = useCallback(async () => {
    setState((prev) => ({ ...prev, status: "starting", error: null }));
    try {
      const stream = await navigator.mediaDevices.getDisplayMedia({ audio: true, video: true });
      const audioTracks = stream.getAudioTracks();
      stream.getVideoTracks().forEach((track) => track.stop());
      if (audioTracks.length === 0) {
        throw new Error("The shared window has no audio. Share again and tick 'Share audio'.");
      }
      await attachSource("client", new MediaStream(audioTracks));
    } catch (err) {
      failSource("client", err, "Window share cancelled.");
      throw err;
    }
  }, [attachSource]);

  /** Stop all capture and close the socket; the backend then drafts outputs. */
  const stop = useCallback(async () => {
    setState((prev) => ({ ...prev, status: "stopping" }));
    detachSource("consultant");
    detachSource("client");
    stopTicker();
    wsRef.current?.close();
    wsRef.current = null;
    const ctx = contextRef.current;
    contextRef.current = null;
    if (ctx && ctx.state !== "closed") await ctx.close().catch(() => undefined);
    setState(INITIAL_STATE);
  }, [detachSource, stopTicker]);

  useEffect(() => {
    return () => {
      detachSource("consultant");
      detachSource("client");
      stopTicker();
      wsRef.current?.close();
      wsRef.current = null;
      contextRef.current?.close().catch(() => undefined);
      contextRef.current = null;
    };
  }, [detachSource, stopTicker]);

  return { state, prepareConnection, startConsultant, startClient, stop };
}
