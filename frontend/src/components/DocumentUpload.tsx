import { useState } from "react";

const API_BASE = import.meta.env.VITE_API_BASE ?? "";

type DocumentUploadProps = {
  meetingId: string;
  onUploaded?: (chars: number) => void;
};

export default function DocumentUpload({ meetingId, onUploaded }: DocumentUploadProps) {
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const onFile = async (file: File | null) => {
    if (!file) return;
    setBusy(true);
    setStatus(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const res = await fetch(
        `${API_BASE}/api/meetings/${encodeURIComponent(meetingId)}/documents`,
        { method: "POST", body: form }
      );
      if (!res.ok) {
        throw new Error(`Upload failed (${res.status})`);
      }
      const data = (await res.json()) as { chars_ingested: number };
      setStatus(`Ingested ${data.chars_ingested} characters from ${file.name}.`);
      onUploaded?.(data.chars_ingested);
    } catch (err) {
      setStatus(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <h2 className="text-sm font-semibold text-slate-900">Meeting documents</h2>
      <p className="mt-1 text-xs text-slate-600">Upload a PDF or DOCX for context (optional).</p>
      <input
        type="file"
        accept=".pdf,.docx,.doc,.txt,.md"
        disabled={busy}
        className="mt-3 block w-full text-xs text-slate-600"
        onChange={(e) => void onFile(e.target.files?.[0] ?? null)}
      />
      {status ? <p className="mt-2 text-xs text-slate-600">{status}</p> : null}
    </section>
  );
}
