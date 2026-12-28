import type { ReactNode } from "react";
import { NotAvailable } from "../../components/NotAvailable";
import { Section } from "../../components/Section";
import type { Pipeline } from "../../snapshot";
import { useSnapshot } from "../../snapshotContext";

/** A block that reads the pipeline section: its question stands in when the section is missing. */
export function PipelineSection({
  label,
  question,
  title,
  actions,
  children,
}: {
  label: string;
  question: string;
  title: (run: Pipeline) => string;
  actions?: (run: Pipeline) => ReactNode;
  children: (run: Pipeline) => ReactNode;
}) {
  const run = useSnapshot().pipeline;
  if (!run) {
    return (
      <Section label={label} title={question}>
        <NotAvailable section="pipeline" />
      </Section>
    );
  }
  return (
    <Section label={label} title={title(run)} actions={actions?.(run)}>
      {children(run)}
    </Section>
  );
}
