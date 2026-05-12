import { useCallback, useEffect, useRef, useState } from "react";
import {
  AudioWsClient,
  meetingAudioUrl,
  type SourceLabel,
  type WsStatus,
} from "../lib/wsClient";

type SourceKey = "consultant" | "client";

const SOURCE_LABEL: Record<SourceKey, SourceLabel> = {
  consultant: 0,
  client: 1,
};

const WORKLET_URL = "/audio-worklet/pcm-downsampler.js";
const WORKLET_NAME = "pcm-downsampler";

const DEFAULT_WS_BASE = "ws://localhost:8000/ws/audio";

export type CaptureStatus = "idle" | "starting" | "active" | "stopping" | "error";

export type SourceState = {
  active: boolean;
  level: number;
  error: string | null;
};

export type AudioCaptureState = {
  status: CaptureStatus;
  wsStatus: WsStatus;
  consultant: SourceState;
  client: SourceState;
  error: string | null;
};

type SourceHandle = {
  stream: MediaStream;
  node: AudioWorkletNode;
  source: MediaStreamAudioSourceNode;
};

const INITIAL_SOURCE: SourceState = { active: false, level: 0, error: null };

export function useAudioCapture(meetingId: string) {
  const [state, setState] = useState<AudioCaptureState>({
    status: "idle",
    wsStatus: "idle",
    consultant: { ...INITIAL_SOURCE },
    client: { ...INITIAL_SOURCE },
    error: null,
  });

  const contextRef = useRef<AudioContext | null>(null);
  const workletReadyRef = useRef<Promise<void> | null>(null);
  const sourcesRef = useRef<Partial<Record<SourceKey, SourceHandle>>>({});
  const wsRef = useRef<AudioWsClient | null>(null);
  const levelTickRef = useRef<number | null>(null);
  const pendingLevelsRef = useRef<Record<SourceKey, number>>({
    consultant: 0,
    client: 0,
  });

  const ensureContext = useCallback(async (): Promise<AudioContext> => {
    if (contextRef.current && contextRef.current.state !== "closed") {
      if (contextRef.current.state === "suspended") {
        await contextRef.current.resume();
      }
      return contextRef.current;
    }
    const ctx = new AudioContext();
    contextRef.current = ctx;
    workletReadyRef.current = ctx.audioWorklet.addModule(WORKLET_URL);
    await workletReadyRef.current;
    return ctx;
  }, []);

  const ensureWs = useCallback((): AudioWsClient => {
    if (wsRef.current) return wsRef.current;
    const base = import.meta.env.VITE_WS_URL ?? DEFAULT_WS_BASE;
    const client = new AudioWsClient(meetingAudioUrl(base, meetingId));
    client.onStatus((wsStatus) => {
      setState((prev) => ({ ...prev, wsStatus }));
    });
    client.connect();
    wsRef.current = client;
    return client;
  }, [meetingId]);

  const scheduleLevelFlush = useCallback(() => {
    if (levelTickRef.current !== null) return;
    levelTickRef.current = window.setInterval(() => {
      const next = pendingLevelsRef.current;
      pendingLevelsRef.current = { consultant: 0, client: 0 };
      setState((prev) => ({
        ...prev,
        consultant: { ...prev.consultant, level: next.consultant },
        client: { ...prev.client, level: next.client },
      }));
    }, 100);
  }, []);

  const clearLevelFlush = useCallback(() => {
    if (levelTickRef.current !== null) {
      window.clearInterval(levelTickRef.current);
      levelTickRef.current = null;
    }
  }, []);

  const attachSource = useCallback(
    async (key: SourceKey, stream: MediaStream) => {
      const ctx = await ensureContext();
      const ws = ensureWs();
      const source = ctx.createMediaStreamSource(stream);
      const node = new AudioWorkletNode(ctx, WORKLET_NAME, {
        numberOfInputs: 1,
        numberOfOutputs: 0,
        channelCount: 1,
        channelCountMode: "explicit",
        channelInterpretation: "speakers",
      });
      node.port.onmessage = (event: MessageEvent) => {
        const data = event.data as { pcm: ArrayBuffer; level: number };
        if (!data?.pcm) return;
        const pcm = new Int16Array(data.pcm);
        ws.send(pcm, SOURCE_LABEL[key]);
        if (data.level > pendingLevelsRef.current[key]) {
          pendingLevelsRef.current[key] = data.level;
        }
      };
      source.connect(node);
      sourcesRef.current[key] = { stream, node, source };
      scheduleLevelFlush();
      setState((prev) => ({
        ...prev,
        [key]: { active: true, level: 0, error: null },
        status: "active",
      }));
    },
    [ensureContext, ensureWs, scheduleLevelFlush]
  );

  const detachSource = useCallback((key: SourceKey) => {
    const handle = sourcesRef.current[key];
    if (!handle) return;
    try {
      handle.node.port.onmessage = null;
      handle.source.disconnect();
      handle.node.disconnect();
    } catch {
      // ignore — best-effort teardown
    }
    handle.stream.getTracks().forEach((track) => track.stop());
    delete sourcesRef.current[key];
    setState((prev) => ({
      ...prev,
      [key]: { active: false, level: 0, error: null },
    }));
  }, []);

  const startConsultant = useCallback(async () => {
    setState((prev) => ({ ...prev, status: "starting", error: null }));
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          channelCount: 1,
        },
        video: false,
      });
      await attachSource("consultant", stream);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Microphone denied.";
      setState((prev) => ({
        ...prev,
        status: prev.client.active ? "active" : "idle",
        consultant: { active: false, level: 0, error: message },
        error: message,
      }));
    }
  }, [attachSource]);

  const startClient = useCallback(async () => {
    setState((prev) => ({ ...prev, status: "starting", error: null }));
    try {
      const stream = await navigator.mediaDevices.getDisplayMedia({
        audio: true,
        // Chrome requires video: true even when only audio is wanted.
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
      const audioOnly = new MediaStream(audioTracks);
      await attachSource("client", audioOnly);
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Window share cancelled.";
      setState((prev) => ({
        ...prev,
        status: prev.consultant.active ? "active" : "idle",
        client: { active: false, level: 0, error: message },
        error: message,
      }));
    }
  }, [attachSource]);

  const stop = useCallback(async () => {
    setState((prev) => ({ ...prev, status: "stopping" }));
    detachSource("consultant");
    detachSource("client");
    clearLevelFlush();
    if (wsRef.current) {
      wsRef.current.close();
      wsRef.current = null;
    }
    if (contextRef.current && contextRef.current.state !== "closed") {
      try {
        await contextRef.current.close();
      } catch {
        // ignore — close races with worklet teardown sometimes
      }
    }
    contextRef.current = null;
    workletReadyRef.current = null;
    setState({
      status: "idle",
      wsStatus: "idle",
      consultant: { ...INITIAL_SOURCE },
      client: { ...INITIAL_SOURCE },
      error: null,
    });
  }, [clearLevelFlush, detachSource]);

  useEffect(() => {
    return () => {
      detachSource("consultant");
      detachSource("client");
      clearLevelFlush();
      wsRef.current?.close();
      wsRef.current = null;
      if (contextRef.current && contextRef.current.state !== "closed") {
        contextRef.current.close().catch(() => {
          // ignore — unmount race
        });
      }
      contextRef.current = null;
    };
  }, [clearLevelFlush, detachSource]);

  return {
    state,
    startConsultant,
    startClient,
    stop,
  };
}
