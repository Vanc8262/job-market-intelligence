import { RankBars, rankValues } from "../../charts/RankBars";
import { NotAvailable } from "../../components/NotAvailable";
import { Section } from "../../components/Section";
import { ShowValues } from "../../components/ShowValues";
import { useSnapshot } from "../../snapshotContext";
import { levelLabel, NO_LEVEL, seniorityTitle } from "./sentences";

const LABEL = "Seniority";

/** Levels read from job titles, with the postings whose title states none last and marked. */
export function Seniority() {
  const { roles } = useSnapshot();
  if (!roles) {
    return (
      <Section label={LABEL} title="How senior are the roles?">
        <NotAvailable section="roles" />
      </Section>
    );
  }
  const rows = [...roles.seniority]
    .sort((a, b) => Number(a.label === "unknown") - Number(b.label === "unknown"))
    .map((row) => ({ ...row, label: levelLabel(row.label) }));
  return (
    <Section
      label={LABEL}
      title={seniorityTitle(roles.seniority)}
      actions={<ShowValues {...rankValues(rows, "Postings by seniority", "Level")} />}
    >
      <p className="note">
        Levels come from words in the job title, not from the duties: a title with “manager” can
        count as Manager when the role manages no one, and an engineer, analyst, developer or
        scientist title with no other level word counts as Mid. {NO_LEVEL} is not a level: the title has no level word.
      </p>
      <RankBars rows={rows} highlight={NO_LEVEL} label="Seniority by share of market postings" />
    </Section>
  );
}
