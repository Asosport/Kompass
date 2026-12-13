import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMeetingContext, type MeetingMeta } from "../context/MeetingContext";
import { apiFetch, apiUrl, errorDetail, meetingUrl } from "../lib/api";

type Row = Omit<MeetingMeta, "team">;

const STATUS_STYLE: Record<Row["status"], string> = {
  running: "bg-sky-100 text-sky-800",
  done: "bg-emerald-100 text-emerald-800",
  error: "bg-rose-100 text-rose-800",
  interrupted: "bg-amber-100 text-amber-800",
};

function formatDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

export default function HistoryPage() {
  const { meetingId, openMeeting, newMeeting } = useMeetingContext();
  const navigate = useNavigate();
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const res = await apiFetch(apiUrl("/api/meetings"));
      if (!res.ok) throw new Error(await errorDetail(res));
      setRows((await res.json()) as Row[]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load meetings.");
      setRows([]);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const open = (id: string) => {
    openMeeting(id);
    navigate("/");
  };

  const remove = async (row: Row) => {
    const label = row.title || row.id;
    if (!window.confirm(`Delete "${label}" and its documents? This cannot be undone.`)) return;
    try {
      const res = await apiFetch(meetingUrl(row.id), { method: "DELETE" });
      if (!res.ok) throw new Error(await errorDetail(res));
      setRows((prev) => prev?.filter((r) => r.id !== row.id) ?? null);
      if (row.id === meetingId) newMeeting();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed.");
    }
  };

  return (
    <div className="mx-auto max-w-5xl space-y-4 p-6">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold text-slate-900">Past meetings</h2>
        <button
          type="button"
          onClick={() => void load()}
          className="rounded-md border border-slate-300 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50"
        >
          Refresh
        </button>
      </div>
      {error ? <p className="text-sm text-rose-700">{error}</p> : null}
      {rows === null ? (
        <p className="text-sm text-slate-500">Loading…</p>
      ) : rows.length === 0 ? (
        <p className="text-sm text-slate-600">No meetings yet. Run one from the Meeting page.</p>
      ) : (
        <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white">
          {rows.map((row) => (
            <li key={row.id} className="flex items-center gap-4 px-4 py-3">
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-slate-900">{row.title || "Untitled meeting"}</p>
                <p className="text-xs text-slate-500">
                  {formatDate(row.created_at)} · {row.mode === "live" ? "Live" : "Transcript"} ·{" "}
                  <code>{row.id}</code>
                </p>
              </div>
              <span className={`rounded px-2 py-0.5 text-xs font-medium ${STATUS_STYLE[row.status]}`}>
                {row.status}
              </span>
              <button
                type="button"
                onClick={() => open(row.id)}
                className="rounded-md border border-slate-300 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50"
              >
                Open
              </button>
              <button
                type="button"
                onClick={() => void remove(row)}
                disabled={row.status === "running"}
                className="rounded-md border border-rose-200 px-3 py-1.5 text-sm text-rose-700 hover:bg-rose-50 disabled:opacity-40"
              >
                Delete
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
