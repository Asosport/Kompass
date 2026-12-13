import { BrowserRouter, Link, Route, Routes } from "react-router-dom";
import AuthGate from "./components/AuthGate";
import { MeetingProvider } from "./context/MeetingContext";
import DraftsPage from "./pages/DraftsPage";
import HistoryPage from "./pages/HistoryPage";
import MeetingPage from "./pages/MeetingPage";
import PlanPage from "./pages/PlanPage";

export default function App() {
  return (
    <MeetingProvider>
      <BrowserRouter>
        <main>
          <header className="border-b border-slate-200 bg-white">
            <div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-4">
              <div>
                <h1 className="text-xl font-bold text-slate-900">Kompass</h1>
                <p className="text-sm text-slate-600">AI engagement copilot</p>
              </div>
              <nav className="flex gap-4 text-sm font-medium text-slate-700">
                <Link to="/" className="hover:text-slate-900">
                  Meeting
                </Link>
                <Link to="/drafts" className="hover:text-slate-900">
                  Drafts
                </Link>
                <Link to="/plan" className="hover:text-slate-900">
                  Plan
                </Link>
                <Link to="/history" className="hover:text-slate-900">
                  History
                </Link>
              </nav>
            </div>
          </header>
          <Routes>
            <Route path="/" element={<MeetingPage />} />
            <Route path="/drafts" element={<DraftsPage />} />
            <Route path="/plan" element={<PlanPage />} />
            <Route path="/history" element={<HistoryPage />} />
          </Routes>
        </main>
        <AuthGate />
      </BrowserRouter>
    </MeetingProvider>
  );
}
