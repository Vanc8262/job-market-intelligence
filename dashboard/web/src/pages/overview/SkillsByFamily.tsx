import { Link } from "react-router";
import { HeatTable, heatValues } from "../../charts/HeatTable";
import { Limits } from "../../components/Limits";
import { NotAvailable } from "../../components/NotAvailable";
import { Section } from "../../components/Section";
import { ShowValues } from "../../components/ShowValues";
import { count } from "../../format";
import { useSnapshot } from "../../snapshotContext";
import { skillSpreadTitle } from "./sentences";

const LABEL = "Skill demand by role family";
const SHOWN = 6;

/** The most asked-for skills across the role families. */
export function SkillsByFamily() {
  const { skills } = useSnapshot();
  if (!skills) {
    return (
      <Section label={LABEL} title="Which skills does each family ask for?">
        <NotAvailable section="skills" />
      </Section>
    );
  }
  const rows = skills.by_family.slice(0, SHOWN);
  return (
    <Section
      label={LABEL}
      title={skillSpreadTitle(rows, skills.families)}
      actions={
        <>
          <ShowValues
            {...heatValues(rows, skills.families, undefined, skills.credible_level)}
          />
          <Limits place="overview.skills_by_family" about="skills by role family" />
          <Link to="/skills">All {count(skills.distinct_skills)} skills →</Link>
        </>
      }
    >
      <HeatTable skills={rows} families={skills.families} level={skills.credible_level} />
    </Section>
  );
}
