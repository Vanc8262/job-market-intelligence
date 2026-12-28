import { NotAvailable } from "../../components/NotAvailable";
import { Section } from "../../components/Section";
import { count } from "../../format";
import { useSnapshot } from "../../snapshotContext";
import { labelsTitle } from "./sentences";

const LABEL = "Posting labels";

export function Labels() {
  const { project } = useSnapshot();
  if (!project) {
    return (
      <Section label={LABEL} title="How many postings are labelled?">
        <NotAvailable section="project" />
      </Section>
    );
  }
  return (
    <Section label={LABEL} title={labelsTitle(project.labels_done, project.labels_target)}>
      <dl className="label-counts">
        <div>
          <dt>Labelled</dt>
          <dd className="num">{count(project.labels_done)}</dd>
        </div>
        <div>
          <dt>Target</dt>
          <dd className="num">{count(project.labels_target)}</dd>
        </div>
      </dl>
      <p className="note">
        The target is the number of labels set for the first estimate of how often a role family is
        right.
      </p>
    </Section>
  );
}
