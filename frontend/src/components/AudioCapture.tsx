import { forwardRef, useEffect, useImperativeHandle, useState } from "react";
import { useAudioCapture, type SourceState } from "../hooks/useAudioCapture";

export type AudioCaptureHandle = {
  prepareConnection: () => Promise<void>;
  startConsultant: () => Promise<void>;
  startClient: () => Promise<void>;
  stop: () => Promise<void>;
};

type AudioCaptureProps = {
  meetingId: string;
  liveActive?: boolean;
};

const CONNECTION_LABEL: Record<string, string> = {
  idle: "not connected",
  connecting: "connecting",
  open: "connected",
  closed: "closed",
  error: "error",
};

const CONNECTION_DOT: Record<string, string> = {
  idle: "bg-slate-300",
  connecting: "bg-amber-400",
  open: "bg-emerald-500",
  closed: "bg-slate-300",
  error: "bg-rose-500",
};

const AudioCapture = forwardRef<AudioCaptureHandle, AudioCaptureProps>(function AudioCapture(
  { meetingId, liveActive = false },
  ref
) {
  const [inputDevices, setInputDevices] = useState<MediaDeviceInfo[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState("");

  useEffect(() => {
    const load = async () => {
      try {
        const devices = await navigator.mediaDevices.enumerateDevices();
        const mics = devices.filter((d) => d.kind === "audioinput");
        setInputDevices(mics);
        setSelectedDeviceId((prev) => {
          if (prev) return prev;
          if (mics.length === 0) return prev;
          const avoidVirtual = mics.find(
            (d) => !/virtual|surround/i.test(d.label) && d.label.length > 0
          );
          return (avoidVirtual ?? mics[0]).deviceId;
        });
      } catch {
        // ignore — picker stays empty until permission granted
      }
    };
    void load();
    navigator.mediaDevices?.addEventListener("devicechange", load);
    return () => navigator.mediaDevices?.removeEventListener("devicechange", load);
  }, []);

  const { state, prepareConnection, startConsultant, startClient, stop } =
    useAudioCapture(meetingId, selectedDeviceId || undefined);

  useImperativeHandle(
    ref,
    () => ({ prepareConnection, startConsultant, startClient, stop }),
    [prepareConnection, startConsultant, startClient, stop]
  );

  const {
    consultant,
    client,
    status,
    connection,
    framesSent,
    framesDropped,
    micInfo,
    captureMode,
    error,
  } = state;
  const anyActive = consultant.active || client.active;
  const anySound = consultant.isSoundDetected || client.isSoundDetected;
  const activeLevel = Math.max(consultant.level, client.level);

  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <header className="flex items-start justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Live audio</h2>
          <p className="mt-1 text-sm text-slate-600">
            Watch the meter while you speak. Green means Kompass hears you.
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs text-slate-500">
          <span
            className={`inline-block h-2 w-2 rounded-full ${CONNECTION_DOT[connection] ?? "bg-slate-300"}`}
            aria-hidden
          />
          <span>audio link {CONNECTION_LABEL[connection] ?? connection}</span>
        </div>
      </header>

      {/* Main sound level meter */}
      <div
        className={`mt-4 rounded-lg border-2 p-4 transition-colors ${
          anySound
            ? "border-emerald-400 bg-emerald-50"
            : anyActive
              ? "border-amber-300 bg-amber-50"
              : "border-slate-200 bg-slate-50"
        }`}
      >
        <div className="flex items-center justify-between gap-3">
          <p className="text-sm font-semibold text-slate-900">
            {anySound ? (
              <span className="text-emerald-800">Sound detected, streaming to the server</span>
            ) : anyActive ? (
              <span className="text-amber-800">Mic on, no signal yet. Speak up.</span>
            ) : (
              <span className="text-slate-600">Mic off</span>
            )}
          </p>
          {anySound ? (
            <span className="relative flex h-3 w-3">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-75" />
              <span className="relative inline-flex h-3 w-3 rounded-full bg-emerald-500" />
            </span>
          ) : null}
        </div>
        <div className="mt-3 h-4 w-full overflow-hidden rounded-full bg-slate-200">
          <div
            className={`h-full rounded-full transition-[width] duration-75 ${
              anySound ? "bg-emerald-500" : anyActive ? "bg-amber-400" : "bg-slate-300"
            }`}
            style={{ width: `${Math.min(100, Math.round(activeLevel * 120))}%` }}
          />
        </div>
        {liveActive || anyActive ? (
          <p className="mt-2 text-xs text-slate-600">
            Sent <strong>{framesSent}</strong> audio frames{captureMode ? ` (${captureMode})` : ""}
            {framesDropped > 0 ? (
              <span className="text-rose-700">
                {" "}
                · <strong>{framesDropped}</strong> dropped while the audio link was down
              </span>
            ) : null}
          </p>
        ) : null}
        {micInfo ? (
          <p className="mt-2 text-xs text-slate-500">
            Device: {micInfo}
          </p>
        ) : null}
        {anyActive && framesSent === 0 ? (
          <p className="mt-2 text-xs text-amber-800">
            If the meter stays empty, pick a different mic below (avoid &quot;Virtual
            Surround&quot; devices), check that your system input is not muted, then restart
            the live meeting.
          </p>
        ) : null}
      </div>

      {anyActive ? (
        <div
          role="status"
          className="mt-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900"
        >
          Kompass is listening. Please disclose recording to your client before
          this call continues.
        </div>
      ) : null}

      {inputDevices.length > 0 ? (
        <div className="mt-4">
          <label className="block text-xs font-medium text-slate-700" htmlFor="mic-select">
            Microphone device
          </label>
          <select
            id="mic-select"
            className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1.5 text-sm"
            value={selectedDeviceId}
            onChange={(e) => setSelectedDeviceId(e.target.value)}
            disabled={anyActive}
          >
            {inputDevices.map((d) => (
              <option key={d.deviceId} value={d.deviceId}>
                {d.label || `Microphone ${d.deviceId.slice(0, 8)}`}
              </option>
            ))}
          </select>
          <p className="mt-1 text-xs text-slate-500">
            Pick the real headset mic, not &quot;Virtual Surround&quot;, if levels stay at zero.
          </p>
        </div>
      ) : null}

      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <SourceRow
          title="Consultant mic"
          source={consultant}
          onStart={() => void startConsultant()}
          startLabel="Start mic"
          disabled={status === "starting" || status === "stopping"}
        />
        <SourceRow
          title="Client (Teams window)"
          source={client}
          onStart={() => void startClient()}
          startLabel="Share window"
          disabled={status === "starting" || status === "stopping"}
        />
      </div>

      <div className="mt-4 flex items-center justify-between gap-3">
        <p className="text-xs text-slate-500">
          Meeting id: <code className="text-slate-700">{meetingId}</code>
        </p>
        <button
          type="button"
          onClick={() => void stop()}
          disabled={!anyActive || status === "stopping"}
          className="rounded-md bg-rose-600 px-3 py-2 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-50"
        >
          {status === "stopping" ? "Stopping…" : "Stop audio and end"}
        </button>
      </div>

      {error ? <p className="mt-3 text-xs text-rose-700">{error}</p> : null}
    </section>
  );
});

export default AudioCapture;

type SourceRowProps = {
  title: string;
  source: SourceState;
  onStart: () => void;
  startLabel: string;
  disabled: boolean;
};

function SourceRow({ title, source, onStart, startLabel, disabled }: SourceRowProps) {
  const widthPct = Math.min(100, Math.round(source.level * 140));

  return (
    <div
      className={`rounded-md border p-3 ${
        source.isSoundDetected ? "border-emerald-400 bg-emerald-50/50" : "border-slate-200"
      }`}
    >
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm font-medium text-slate-800">{title}</p>
        <span
          className={`text-xs font-medium ${
            source.isSoundDetected
              ? "text-emerald-700"
              : source.active
                ? "text-amber-700"
                : "text-slate-500"
          }`}
        >
          {source.isSoundDetected ? "hearing sound" : source.active ? "mic on" : "off"}
        </span>
      </div>
      <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-slate-100">
        <div
          className={`h-full rounded-full transition-[width] duration-75 ${
            source.isSoundDetected
              ? "bg-emerald-500"
              : source.active
                ? "bg-amber-400"
                : "bg-slate-300"
          }`}
          style={{ width: `${source.active ? widthPct : 0}%` }}
        />
      </div>
      {source.error ? <p className="mt-2 text-xs text-rose-700">{source.error}</p> : null}
      {!source.active ? (
        <button
          type="button"
          onClick={onStart}
          disabled={disabled}
          className="mt-3 w-full rounded-md border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {startLabel}
        </button>
      ) : null}
    </div>
  );
}
