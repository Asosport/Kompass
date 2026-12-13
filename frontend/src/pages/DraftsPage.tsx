import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useMeetingContext } from "../context/MeetingContext";
import RunWarnings from "../components/RunWarnings";

export default function DraftsPage() {
  const { draftEmail, draftBrief, isDone } = useMeetingContext();
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [brief, setBrief] = useState("");

  useEffect(() => {
    if (draftEmail) {
      setSubject(draftEmail.subject);
      setBody(draftEmail.body);
    }
  }, [draftEmail]);

  useEffect(() => {
    if (draftBrief) {
      setBrief(draftBrief);
    }
  }, [draftBrief]);

  const downloadEml = () => {
    if (!draftEmail?.eml_base64) return;
    const bytes = Uint8Array.from(atob(draftEmail.eml_base64), (c) => c.charCodeAt(0));
    const blob = new Blob([bytes], { type: "message/rfc822" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = draftEmail.eml_filename || "client_followup.eml";
    a.click();
    URL.revokeObjectURL(url);
  };

  if (!draftEmail && !isDone) {
    return (
      <div className="mx-auto max-w-3xl p-6">
        <p className="text-sm text-slate-600">
          No drafts yet.{" "}
          <Link to="/" className="font-medium text-slate-900 underline">
            Run a meeting
          </Link>{" "}
          first.
        </p>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6 p-6">
      <RunWarnings />
      <header>
        <Link to="/" className="text-sm text-slate-600 hover:text-slate-900">
          ← Back to meeting
        </Link>
        <h1 className="mt-2 text-xl font-bold text-slate-900">Drafts review</h1>
        <p className="text-sm text-slate-600">Edit before sending. AI drafts, human approves.</p>
      </header>

      <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
        <h2 className="text-lg font-semibold text-slate-900">Client follow-up email</h2>
        <label className="mt-3 block text-sm font-medium text-slate-700">Subject</label>
        <input
          className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          value={subject}
          onChange={(e) => setSubject(e.target.value)}
        />
        <label className="mt-3 block text-sm font-medium text-slate-700">Body</label>
        <textarea
          className="mt-1 h-48 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          value={body}
          onChange={(e) => setBody(e.target.value)}
        />
        <button
          type="button"
          onClick={downloadEml}
          disabled={!draftEmail?.eml_base64}
          className="mt-4 rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          Download .eml
        </button>
      </section>

      <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
        <h2 className="text-lg font-semibold text-slate-900">Internal brief</h2>
        <textarea
          className="mt-3 h-40 w-full rounded-md border border-slate-300 px-3 py-2 text-sm font-mono"
          value={brief}
          onChange={(e) => setBrief(e.target.value)}
        />
      </section>
    </div>
  );
}
