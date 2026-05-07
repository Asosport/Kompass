import MeetingPage from "./pages/MeetingPage";

export default function App() {
  return (
    <main>
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-4">
          <div>
            <h1 className="text-xl font-bold text-slate-900">Kompass</h1>
            <p className="text-sm text-slate-600">AI engagement copilot scaffold</p>
          </div>
        </div>
      </header>
      <MeetingPage />
    </main>
  );
}

