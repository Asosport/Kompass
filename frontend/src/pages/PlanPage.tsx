import { Link } from "react-router-dom";
import { useMeetingContext } from "../context/MeetingContext";
import RunWarnings from "../components/RunWarnings";

export default function PlanPage() {
  const { plan, assignments, isDone } = useMeetingContext();

  const milestones = (plan?.milestones as Array<Record<string, string | number>>) ?? [];
  const tasks = (plan?.tasks as Array<Record<string, string>>) ?? [];
  const assignmentList =
    (assignments?.assignments as Array<Record<string, string>>) ?? [];
  const assigneeHeader = assignments?.mode === "team" ? "Assignee" : "Suggested role";

  const assigneeByTask = Object.fromEntries(
    assignmentList.map((a) => [a.task_id, a.assignee as string])
  );

  if (!plan && !isDone) {
    return (
      <div className="mx-auto max-w-4xl p-6">
        <p className="text-sm text-slate-600">
          No plan yet.{" "}
          <Link to="/" className="font-medium text-slate-900 underline">
            Run a meeting
          </Link>{" "}
          first.
        </p>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6 p-6">
      <RunWarnings />
      <header>
        <Link to="/" className="text-sm text-slate-600 hover:text-slate-900">
          ← Back to meeting
        </Link>
        <h1 className="mt-2 text-xl font-bold text-slate-900">Plan & tasks</h1>
      </header>

      <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
        <h2 className="text-lg font-semibold text-slate-900">Milestones</h2>
        <table className="mt-3 w-full text-left text-sm">
          <thead>
            <tr className="border-b text-slate-500">
              <th className="py-2 pr-4">Name</th>
              <th className="py-2 pr-4">Week</th>
              <th className="py-2">Success criteria</th>
            </tr>
          </thead>
          <tbody>
            {milestones.map((m) => (
              <tr key={String(m.name)} className="border-b border-slate-100">
                <td className="py-2 pr-4 font-medium">{m.name}</td>
                <td className="py-2 pr-4">Week {m.target_week}</td>
                <td className="py-2 text-slate-600">{m.success_criteria}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
        <h2 className="text-lg font-semibold text-slate-900">Tasks</h2>
        <table className="mt-3 w-full text-left text-sm">
          <thead>
            <tr className="border-b text-slate-500">
              <th className="py-2 pr-4">ID</th>
              <th className="py-2 pr-4">Title</th>
              <th className="py-2 pr-4">Effort</th>
              <th className="py-2 pr-4">Milestone</th>
              <th className="py-2">{assigneeHeader}</th>
            </tr>
          </thead>
          <tbody>
            {tasks.map((t) => (
              <tr key={t.id} className="border-b border-slate-100">
                <td className="py-2 pr-4 font-mono text-xs">{t.id}</td>
                <td className="py-2 pr-4">{t.title}</td>
                <td className="py-2 pr-4">{t.effort}</td>
                <td className="py-2 pr-4 text-slate-600">{t.target_milestone}</td>
                <td className="py-2 font-medium">{assigneeByTask[t.id] ?? "unassigned"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
