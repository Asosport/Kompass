import type { Clarification, StreamEvent } from "../hooks/useMeetingStream";

const PRIORITY_STYLES: Record<string, string> = {
  high: "bg-rose-100 text-rose-800",
  medium: "bg-amber-100 text-amber-800",
  low: "bg-slate-100 text-slate-700"
};

type StructuredEventFeedProps = {
  clarifications: Clarification[];
  events: StreamEvent[];
};

export default function StructuredEventFeed({ clarifications, events }: StructuredEventFeedProps) {
  const updates = events.filter((e) => e.event === "update" || e.event === "done");

  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <h2 className="text-lg font-semibold text-slate-900">Live clarifications</h2>
      <p className="mt-1 text-sm text-slate-600">Prioritized questions streamed from the orchestrator.</p>

      <ul className="mt-4 space-y-3">
        {clarifications.length === 0 ? (
          <li className="text-sm text-slate-500">No clarifications yet. Start a run to see output.</li>
        ) : (
          clarifications.map((item, index) => (
            <li key={`${item.timestamp}-${index}`} className="rounded-md border border-slate-200 p-3">
              <span
                className={`inline-block rounded px-2 py-0.5 text-xs font-medium uppercase ${
                  PRIORITY_STYLES[item.priority] ?? PRIORITY_STYLES.medium
                }`}
              >
                {item.priority}
              </span>
              <p className="mt-2 text-sm font-medium text-slate-900">{item.question}</p>
              <p className="mt-1 text-xs text-slate-600">{item.rationale}</p>
            </li>
          ))
        )}
      </ul>

      {updates.length > 0 ? (
        <details className="mt-4" open={updates.length <= 6}>
          <summary className="cursor-pointer text-xs text-slate-500">Agent status log</summary>
          <ul className="mt-2 space-y-1">
            {updates.slice(-8).map((item, index) => (
              <li key={`${item.timestamp}-${index}`} className="text-xs text-slate-500">
                {item.source}: {item.message}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </section>
  );
}
