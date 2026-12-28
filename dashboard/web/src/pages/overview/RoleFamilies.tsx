import { RankBars, rankValues } from "../../charts/RankBars";
import { Limits } from "../../components/Limits";
import { NotAvailable } from "../../components/NotAvailable";
import { Section } from "../../components/Section";
import { ShowValues } from "../../components/ShowValues";
import { familyLabel } from "../../format";
import { useSnapshot } from "../../snapshotContext";
import { largestFamilyTitle } from "./sentences";

const LABEL = "Role families";
const SHOWN = 5;

/** The five largest named families, then the postings no rule matches. */
export function RoleFamilies() {
  const { roles } = useSnapshot();
  if (!roles) {
    return (
      <Section label={LABEL} title="Which roles are hiring?">
        <NotAvailable section="roles" />
      </Section>
    );
  }
  // familyLabel reads both "other" and "Not classified" as "Not classified".
  const rows = [...roles.families.slice(0, SHOWN), roles.unclassified].map((row) => ({
    ...row,
    label: familyLabel(row.label),
  }));
  return (
    <Section
      label={LABEL}
      title={largestFamilyTitle(roles.families)}
      actions={
        <>
          <ShowValues {...rankValues(rows, "Postings by role family", "Role family")} />
          <Limits place="overview.roles" about="role families" />
        </>
      }
    >
      <RankBars rows={rows} highlight={familyLabel(roles.unclassified.label)} label="Largest role families" />
      <p className="note">Not classified: the title matches no family rule yet.</p>
    </Section>
  );
}
