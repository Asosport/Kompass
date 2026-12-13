import { useEffect, useState, type FormEvent } from "react";
import { apiUrl, AUTH_REQUIRED_EVENT, getToken, setToken } from "../lib/api";

/**
 * Asks for the shared access token when the server needs one. Opens on
 * startup if /health says auth is on and no token is stored, and whenever
 * any request comes back 401 (wrong or rotated token).
 */
export default function AuthGate() {
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);

  useEffect(() => {
    const onRequired = () => {
      setError(getToken() ? "That access token was rejected." : null);
      setOpen(true);
    };
    window.addEventListener(AUTH_REQUIRED_EVENT, onRequired);
    void (async () => {
      try {
        const res = await fetch(apiUrl("/health"));
        const health = (await res.json()) as { auth_required?: boolean };
        if (health.auth_required && !getToken()) setOpen(true);
      } catch {
        /* the backend banner covers an unreachable server */
      }
    })();
    return () => window.removeEventListener(AUTH_REQUIRED_EVENT, onRequired);
  }, []);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const token = value.trim();
    if (!token) return;
    setChecking(true);
    setError(null);
    try {
      // Plain fetch: a 401 here should show an error, not re-fire the event.
      const res = await fetch(apiUrl("/api/meetings"), { headers: { Authorization: `Bearer ${token}` } });
      if (res.status === 401) {
        setError("That access token was rejected.");
        return;
      }
      setToken(token);
      // Reload so every view retries with the token (simplest correct thing).
      window.location.reload();
    } catch {
      setError("Cannot reach the backend.");
    } finally {
      setChecking(false);
    }
  };

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4">
      <form
        onSubmit={(e) => void submit(e)}
        className="w-full max-w-sm space-y-3 rounded-lg bg-white p-5 shadow-lg"
        aria-labelledby="auth-title"
      >
        <h2 id="auth-title" className="text-lg font-semibold text-slate-900">
          Access token
        </h2>
        <p className="text-sm text-slate-600">
          This Kompass server is protected. Enter the access token your admin set as{" "}
          <code className="text-xs">API_TOKEN</code>. It is stored in this browser only.
        </p>
        <input
          type="password"
          autoFocus
          autoComplete="current-password"
          className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          aria-label="Access token"
        />
        {error ? <p className="text-sm text-rose-700">{error}</p> : null}
        <button
          type="submit"
          disabled={checking || !value.trim()}
          className="w-full rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
        >
          {checking ? "Checking…" : "Continue"}
        </button>
      </form>
    </div>
  );
}
