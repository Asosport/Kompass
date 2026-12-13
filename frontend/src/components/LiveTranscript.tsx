import type { TranscriptLine } from "../hooks/useMeetingStream";

type LiveTranscriptProps = {
  lines: TranscriptLine[];
  backendPcmFrames?: number;
  isStreaming?: boolean;
};

export default function LiveTranscript({
  lines,
  backendPcmFrames = 0,
  isStreaming = false,
}: LiveTranscriptProps) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <h2 className="text-lg font-semibold text-slate-900">Live transcript</h2>
      <p className="mt-1 text-sm text-slate-600">
        Lines appear shortly after each pause in speech (Whisper on CPU).
      </p>

      {isStreaming ? (
        <p className="mt-2 text-xs text-slate-500">
          Backend audio frames received:{" "}
          <strong className={backendPcmFrames > 0 ? "text-emerald-700" : "text-amber-700"}>
            {backendPcmFrames}
          </strong>
          {backendPcmFrames === 0 ? (
            <span className="text-amber-700">
              {" "}
              (if this stays 0 while the meter moves, audio is not reaching the server)
            </span>
          ) : null}
        </p>
      ) : null}

      <div className="mt-3 max-h-48 overflow-y-auto space-y-2">
        {lines.length === 0 ? (
          <p className="text-sm text-slate-500">
            {isStreaming
              ? "Waiting for the first transcription. Lines appear after each pause in speech."
              : "Waiting for audio transcription…"}
          </p>
        ) : (
          lines.map((line, index) => (
            <p key={`${line.timestamp}-${index}`} className="text-sm text-slate-800">
              <span className="font-medium text-slate-600">[{line.speaker}]</span> {line.text}
            </p>
          ))
        )}
      </div>
    </section>
  );
}
