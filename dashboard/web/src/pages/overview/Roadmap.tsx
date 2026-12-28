import { Link } from "react-router";
import { NotAvailable } from "../../components/NotAvailable";
import { count } from "../../format";
import type { ProjectItem } from "../../snapshot";
import { useSnapshot } from "../../snapshotContext";

/** How much is done, what is running or waiting, and the first item not started. */
export function roadmapLine(items: ProjectItem[]): string {
  if (items.length === 0) return "No roadmap items are listed.";
  const named = (status: ProjectItem["status"]) =>
    items.filter((item) => item.status === status).map((item) => item.name);
  const done = named("done").length;
  const parts = [`Roadmap: ${count(done)} of ${count(items.length)} items done.`];
  const running = named("in_progress");
  const waiting = named("waiting");
  const next = named("not_started")[0];
  if (running.length > 0) parts.push(`In progress: ${running.join("; ")}.`);
  if (waiting.length > 0) parts.push(`Waiting: ${waiting.join("; ")}.`);
  if (next !== undefined) parts.push(`Next: ${next}.`);
  return parts.join(" ");
}

export function Roadmap() {
  const { project } = useSnapshot();
  return (
    <section className="roadmap" aria-label="Roadmap">
      {project ? <p>{roadmapLine(project.items)}</p> : <NotAvailable section="project" />}
      <Link to="/project">Project status →</Link>
    </section>
  );
}
