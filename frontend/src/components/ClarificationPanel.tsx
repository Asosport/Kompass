export type StreamEvent = {
  event: string;
  source: string;
  message: string;
  timestamp: string;
};

type ClarificationPanelProps = {
  events: StreamEvent[];
};

export default function ClarificationPanel({ events }: ClarificationPanelProps) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <h2 className="text-lg font-semibold text-slate-900">Live clarifications</h2>
      <p className="mt-1 text-sm text-slate-600">
        Events streamed from the FastAPI SSE endpoint.
      </p>
      <ul className="mt-4 space-y-3">
        {events.length === 0 ? (
          <li className="text-sm text-slate-500">No events yet. Start a run to see output.</li>
        ) : (
          events.map((item, index) => (
            <li key={`${item.timestamp}-${index}`} className="rounded-md border border-slate-200 p-3">
              <p className="text-xs uppercase tracking-wide text-slate-500">
                {item.event} · {item.source}
              </p>
              <p className="mt-1 text-sm text-slate-800">{item.message}</p>
              <p className="mt-1 text-xs text-slate-500">{item.timestamp}</p>
            </li>
          ))
        )}
      </ul>
    </section>
  );
}

