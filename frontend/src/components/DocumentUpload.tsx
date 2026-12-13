import { useEffect, useState } from "react";
import { apiFetch, errorDetail, meetingUrl } from "../lib/api";

type DocumentUploadProps = {
  meetingId: string;
};

type StoredDocument = { filename: string; chars: number };

export default function DocumentUpload({ meetingId }: DocumentUploadProps) {
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [docs, setDocs] = useState<StoredDocument[]>([]);

  useEffect(() => {
    let cancelled = false;
    setDocs([]);
    setStatus(null);
    void (async () => {
      try {
        const res = await apiFetch(meetingUrl(meetingId, "/documents"));
        if (res.ok && !cancelled) setDocs((await res.json()) as StoredDocument[]);
      } catch {
        /* the list is informational */
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [meetingId]);

  const onFile = async (file: File | null) => {
    if (!file) return;
    setBusy(true);
    setStatus(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const res = await apiFetch(meetingUrl(meetingId, "/documents"), { method: "POST", body: form });
      if (!res.ok) throw new Error(await errorDetail(res));
      const data = (await res.json()) as { chars_ingested: number };
      setStatus(`Ingested ${data.chars_ingested} characters from ${file.name}.`);
      setDocs((prev) => [...prev, { filename: file.name, chars: data.chars_ingested }]);
    } catch (err) {
      setStatus(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <h2 className="text-sm font-semibold text-slate-900">Meeting documents</h2>
      <p className="mt-1 text-xs text-slate-600">
        Upload a PDF, Word (.docx), or text file for context (optional). Upload before starting so the
        whole run can use it.
      </p>
      <input
        type="file"
        accept=".pdf,.docx,.txt,.md,.csv"
        disabled={busy}
        className="mt-3 block w-full text-xs text-slate-600"
        onChange={(e) => void onFile(e.target.files?.[0] ?? null)}
      />
      {docs.length > 0 ? (
        <ul className="mt-2 space-y-0.5 text-xs text-slate-700">
          {docs.map((d, i) => (
            <li key={`${d.filename}-${i}`}>
              {d.filename} <span className="text-slate-500">({d.chars.toLocaleString()} chars)</span>
            </li>
          ))}
        </ul>
      ) : null}
      {status ? <p className="mt-2 text-xs text-slate-600">{status}</p> : null}
    </section>
  );
}
