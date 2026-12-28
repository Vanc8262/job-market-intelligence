import { longDate } from "../../format";
import { ROUTES } from "../../routes";
import { useSnapshot } from "../../snapshotContext";
import { projectTitle } from "./sentences";

const QUESTION = ROUTES[6].question;

export function Lead() {
  const { project, gold_generated_at } = useSnapshot();
  return (
    <section className="lead">
      <p className="label">Project · {longDate(gold_generated_at)}</p>
      <h1>{project ? projectTitle(project.items) : QUESTION}</h1>
      {project && (
        <p className="lead-basis">
          The list and its statuses are kept by hand in the project&apos;s configuration; they are
          not measured from the data.
        </p>
      )}
    </section>
  );
}
