import { StackedBar, stackedValues } from "../../charts/StackedBar";
import { Limits } from "../../components/Limits";
import { NotAvailable } from "../../components/NotAvailable";
import { Section } from "../../components/Section";
import { ShowValues } from "../../components/ShowValues";
import { useSnapshot } from "../../snapshotContext";
import { ONSITE, workplaceLabel, workplaceTitle } from "./sentences";

const LABEL = "Workplace";

export function Workplace() {
  const { locations_pay: data } = useSnapshot();
  if (!data) {
    return (
      <Section label={LABEL} title="How many roles are remote or hybrid?">
        <NotAvailable section="locations_pay" />
      </Section>
    );
  }
  const parts = data.workplace.map((row) => ({ ...row, label: workplaceLabel(row.label) }));
  return (
    <Section
      label={LABEL}
      title={workplaceTitle(data.workplace)}
      actions={
        <>
          <ShowValues {...stackedValues(parts, "Market postings by workplace", "Workplace")} />
          <Limits place="locations_pay.places" about="workplace" />
        </>
      }
    >
      <p className="note">
        Remote and hybrid are postings marked so by the source or in the location text. {ONSITE}: marked
        onsite, or a location with neither mark.
      </p>
      <StackedBar parts={parts} label="Workplace types" />
    </Section>
  );
}
