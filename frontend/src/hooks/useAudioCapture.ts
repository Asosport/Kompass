import { useCallback, useEffect, useRef, useState } from "react";
import { describeAudioTrack, startPcmCapture, type PcmCaptureHandle } from "../lib/pcmCapture";
import { postPcmFrame } from "../lib/postPcm";

type SourceKey = "consultant" | "client";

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
  uploadStatus: "idle" | "sending" | "error";
  consultant: SourceState;
  client: SourceState;
  framesSent: number;
  framesFailed: number;
  micInfo: string | null;
  contextState: string | null;
  captureMode: string;
  error: string | null;
};

type SourceHandle = {
  stream: MediaStream;
  capture: PcmCaptureHandle;
};

const INITIAL_SOURCE: SourceState = {
  active: false,
  level: 0,
  isSoundDetected: false,
  error: null,
};

export function useAudioCapture(meetingId: string, preferredDeviceId?: string) {
  const [state, setState] = useState<AudioCaptureState>({
    status: "idle",
    uploadStatus: "idle",
    consultant: { ...INITIAL_SOURCE },
    client: { ...INITIAL_SOURCE },
    framesSent: 0,
    framesFailed: 0,
    micInfo: null,
    contextState: null,
    captureMode: "HTTP PCM (~100 ms frames)",
    error: null,
  });

  const contextRef = useRef<AudioContext | null>(null);
  const sourcesRef = useRef<Partial<Record<SourceKey, SourceHandle>>>({});
  const framesSentRef = useRef(0);
  const framesFailedRef = useRef(0);
  const levelTickRef = useRef<number | null>(null);
  const pendingLevelsRef = useRef<Record<SourceKey, number>>({
    consultant: 0,
    client: 0,
  });

  const scheduleLevelFlush = useCallback(() => {
    if (levelTickRef.current !== null) return;
    levelTickRef.current = window.setInterval(() => {
      const next = pendingLevelsRef.current;
      pendingLevelsRef.current = { consultant: 0, client: 0 };
      setState((prev) => ({
        ...prev,
        consultant: {
          ...prev.consultant,
          level: next.consultant,
          isSoundDetected: next.consultant >= SOUND_THRESHOLD,
        },
        client: {
          ...prev.client,
          level: next.client,
          isSoundDetected: next.client >= SOUND_THRESHOLD,
        },
        framesSent: framesSentRef.current,
        framesFailed: framesFailedRef.current,
      }));
    }, 80);
  }, []);

  const clearLevelFlush = useCallback(() => {
    if (levelTickRef.current !== null) {
      window.clearInterval(levelTickRef.current);
      levelTickRef.current = null;
    }
  }, []);

  const ensureContext = useCallback(async (): Promise<AudioContext> => {
    if (contextRef.current && contextRef.current.state !== "closed") {
      if (contextRef.current.state === "suspended") {
        await contextRef.current.resume();
      }
      return contextRef.current;
    }
    const ctx = new AudioContext({ latencyHint: "interactive" });
    contextRef.current = ctx;
    await ctx.resume();
    return ctx;
  }, []);

  const attachSource = useCallback(
    async (key: SourceKey, stream: MediaStream) => {
      const ctx = await ensureContext();
      if (ctx.state === "suspended") {
        await ctx.resume();
      }

      const track = stream.getAudioTracks()[0];
      let trackWarning: string | null = null;
      if (track?.muted) {
        trackWarning =
          "Mic track is muted by the browser or OS — unmute in Windows Sound settings.";
      }

      setState((prev) => ({ ...prev, uploadStatus: "sending" }));

      const capture = startPcmCapture(ctx, stream, (pcm, level) => {
        if (level > pendingLevelsRef.current[key]) {
          pendingLevelsRef.current[key] = level;
        }
        void postPcmFrame(meetingId, pcm, key)
          .then(() => {
            framesSentRef.current += 1;
          })
          .catch(() => {
            framesFailedRef.current += 1;
          });
      });

      sourcesRef.current[key] = { stream, capture };
      scheduleLevelFlush();
      setState((prev) => ({
        ...prev,
        [key]: { active: true, level: 0, isSoundDetected: false, error: trackWarning },
        status: "active",
        uploadStatus: "sending",
        micInfo: describeAudioTrack(stream),
        contextState: ctx.state,
        captureMode: `HTTP PCM @ ${ctx.sampleRate} Hz → 16 kHz`,
        error: trackWarning ?? prev.error,
      }));
    },
    [ensureContext, meetingId, scheduleLevelFlush]
  );

  const detachSource = useCallback((key: SourceKey) => {
    const handle = sourcesRef.current[key];
    if (!handle) return;
    handle.capture.stop();
    handle.stream.getTracks().forEach((track) => track.stop());
    delete sourcesRef.current[key];
    setState((prev) => ({
      ...prev,
      [key]: { active: false, level: 0, isSoundDetected: false, error: null },
    }));
  }, []);

  const prepareConnection = useCallback(async () => {
    await ensureContext();
  }, [ensureContext]);

  const startConsultant = useCallback(async () => {
    setState((prev) => ({
      ...prev,
      status: "starting",
      error: null,
      framesSent: 0,
      framesFailed: 0,
    }));
    framesSentRef.current = 0;
    framesFailedRef.current = 0;

    try {
      const ctx = await ensureContext();
      await ctx.resume();

      const audioConstraints: MediaTrackConstraints = {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      };
      if (preferredDeviceId) {
        audioConstraints.deviceId = { ideal: preferredDeviceId };
      }

      const stream = await navigator.mediaDevices.getUserMedia({
        audio: audioConstraints,
        video: false,
      });

      await attachSource("consultant", stream);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Microphone denied.";
      setState((prev) => ({
        ...prev,
        status: prev.client.active ? "active" : "idle",
        consultant: { active: false, level: 0, isSoundDetected: false, error: message },
        error: message,
      }));
      throw err;
    }
  }, [attachSource, ensureContext, preferredDeviceId]);

  const startClient = useCallback(async () => {
    setState((prev) => ({ ...prev, status: "starting", error: null }));
    try {
      await ensureContext();
      const stream = await navigator.mediaDevices.getDisplayMedia({
        audio: true,
        video: true,
      });
      const audioTracks = stream.getAudioTracks();
      if (audioTracks.length === 0) {
        stream.getTracks().forEach((track) => track.stop());
        throw new Error(
          "No audio track in the shared window. Re-share and tick 'Share audio'."
        );
      }
      stream.getVideoTracks().forEach((track) => track.stop());
      await attachSource("client", new MediaStream(audioTracks));
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Window share cancelled.";
      setState((prev) => ({
        ...prev,
        status: prev.consultant.active ? "active" : "idle",
        client: { active: false, level: 0, isSoundDetected: false, error: message },
        error: message,
      }));
      throw err;
    }
  }, [attachSource, ensureContext]);

  const stop = useCallback(async () => {
    setState((prev) => ({ ...prev, status: "stopping" }));
    detachSource("consultant");
    detachSource("client");
    clearLevelFlush();
    if (contextRef.current && contextRef.current.state !== "closed") {
      try {
        await contextRef.current.close();
      } catch {
        // ignore
      }
    }
    contextRef.current = null;
    framesSentRef.current = 0;
    framesFailedRef.current = 0;
    setState({
      status: "idle",
      uploadStatus: "idle",
      consultant: { ...INITIAL_SOURCE },
      client: { ...INITIAL_SOURCE },
      framesSent: 0,
      framesFailed: 0,
      micInfo: null,
      contextState: null,
      captureMode: "HTTP PCM (~100 ms frames)",
      error: null,
    });
  }, [clearLevelFlush, detachSource]);

  useEffect(() => {
    return () => {
      detachSource("consultant");
      detachSource("client");
      clearLevelFlush();
      if (contextRef.current && contextRef.current.state !== "closed") {
        contextRef.current.close().catch(() => {
          // ignore
        });
      }
      contextRef.current = null;
    };
  }, [clearLevelFlush, detachSource]);

  return {
    state,
    prepareConnection,
    startConsultant,
    startClient,
    stop,
  };
}
