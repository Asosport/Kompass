import { useAudioCapture, type SourceState } from "../hooks/useAudioCapture";

type AudioCaptureProps = {
  meetingId: string;
};

const WS_STATUS_LABEL: Record<string, string> = {
  idle: "not connected",
  connecting: "connecting…",
  open: "connected",
  closed: "disconnected",
  error: "error",
};

const WS_STATUS_DOT: Record<string, string> = {
  idle: "bg-slate-300",
  connecting: "bg-amber-400 animate-pulse",
  open: "bg-emerald-500",
  closed: "bg-slate-400",
  error: "bg-rose-500",
};

export default function AudioCapture({ meetingId }: AudioCaptureProps) {
  const { state, startConsultant, startClient, stop } = useAudioCapture(meetingId);
  const { consultant, client, status, wsStatus, error } = state;
  const anyActive = consultant.active || client.active;

  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <header className="flex items-start justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Live audio</h2>
          <p className="mt-1 text-sm text-slate-600">
            Capture the meeting locally. Audio is streamed to the backend as
            16 kHz mono PCM frames.
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs text-slate-500">
          <span
            className={`inline-block h-2 w-2 rounded-full ${WS_STATUS_DOT[wsStatus] ?? "bg-slate-300"}`}
            aria-hidden
          />
          <span>backend {WS_STATUS_LABEL[wsStatus] ?? wsStatus}</span>
        </div>
      </header>

      {anyActive ? (
        <div
          role="status"
          className="mt-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900"
        >
          Kompass is listening. Please disclose recording to your client before
          this call continues.
        </div>
      ) : null}

      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <SourceRow
          title="Consultant mic"
          source={consultant}
          onStart={startConsultant}
          startLabel="Start mic"
          disabled={status === "starting" || status === "stopping"}
        />
        <SourceRow
          title="Client (Teams window)"
          source={client}
          onStart={startClient}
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
          {status === "stopping" ? "Stopping…" : "Stop"}
        </button>
      </div>

      {error ? (
        <p className="mt-3 text-xs text-rose-700">{error}</p>
      ) : null}
    </section>
  );
}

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
    <div className="rounded-md border border-slate-200 p-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm font-medium text-slate-800">{title}</p>
        <span
          className={`text-xs font-medium ${source.active ? "text-emerald-700" : "text-slate-500"}`}
        >
          {source.active ? "live" : "off"}
        </span>
      </div>
      <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-slate-100">
        <div
          className={`h-full rounded-full transition-[width] duration-100 ${
            source.active ? "bg-emerald-500" : "bg-slate-300"
          }`}
          style={{ width: `${source.active ? widthPct : 0}%` }}
        />
      </div>
      {source.error ? (
        <p className="mt-2 text-xs text-rose-700">{source.error}</p>
      ) : null}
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
