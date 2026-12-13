import { useMeetingContext } from "../context/MeetingContext";

/** Server warnings about this meeting's output (no API key, failed Claude calls). */
export default function RunWarnings() {
  const { warnings } = useMeetingContext();
  if (warnings.length === 0) return null;
  return (
    <div role="status" className="space-y-1 rounded-md border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900">
      {warnings.map((w) => (
        <p key={w}>{w}</p>
      ))}
    </div>
  );
}
