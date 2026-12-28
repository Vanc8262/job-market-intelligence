import { RankBars, rankValues } from "../../charts/RankBars";
import { Limits } from "../../components/Limits";
import { NotAvailable } from "../../components/NotAvailable";
import { Section } from "../../components/Section";
import { ShowValues } from "../../components/ShowValues";
import { familyLabel } from "../../format";
import { useSnapshot } from "../../snapshotContext";
import { unclassifiedNote, unclassifiedTitle } from "./sentences";

const LABEL = "Role families";

/** Every named family, then the postings no rule matches, marked. */
export function Families() {
  const { roles } = useSnapshot();
  if (!roles) {
    return (
      <Section label={LABEL} title="How are postings spread across role families?">
        <NotAvailable section="roles" />
      </Section>
    );
  }
  const rows = [...roles.families, roles.unclassified].map((row) => ({
    ...row,
    label: familyLabel(row.label),
  }));
  return (
    <Section
      label={LABEL}
      title={unclassifiedTitle(roles.unclassified)}
      actions={
        <>
          <ShowValues {...rankValues(rows, "Postings by role family", "Role family")} />
          <Limits place="roles.families" about="role families" />
        </>
      }
    >
      <p className="note">
        {unclassifiedNote(roles.unclassified)} A posting's family comes from its title.
      </p>
      <RankBars
        rows={rows}
        highlight={familyLabel(roles.unclassified.label)}
        label="Role families by share of market postings"
      />
    </Section>
  );
}
