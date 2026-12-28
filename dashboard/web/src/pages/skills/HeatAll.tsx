import { HeatTable, heatValues } from "../../charts/HeatTable";
import { Limits } from "../../components/Limits";
import { NotAvailable } from "../../components/NotAvailable";
import { Section } from "../../components/Section";
import { ShowValues } from "../../components/ShowValues";
import { wholePercent } from "../../format";
import { useSnapshot } from "../../snapshotContext";

const LABEL = "Skills by role family";

/** Every skill with a family estimate, across the role families. */
export function HeatAll() {
  const { skills } = useSnapshot();
  if (!skills) {
    return (
      <Section label={LABEL} title="Which skills does each family ask for?">
        <NotAvailable section="skills" />
      </Section>
    );
  }
  const { by_family: rows, families, credible_level: level } = skills;
  return (
    <Section
      label={LABEL}
      title={
        `The ${rows.length} skills most often named in all market postings, ` +
        `across ${families.length} role families`
      }
      actions={
        <>
          <ShowValues {...heatValues(rows, families, undefined, level)} />
          <Limits place="skills.by_family" about="all skills by family" />
        </>
      }
    >
      <p className="note">Posterior means with {wholePercent(level)} credible intervals.</p>
      <HeatTable skills={rows} families={families} level={level} />
    </Section>
  );
}
