import { useId } from "react";
import { useSearchParams } from "react-router";
import { DotInterval, dotValues } from "../../charts/DotInterval";
import { Limits } from "../../components/Limits";
import { NotAvailable } from "../../components/NotAvailable";
import { Section } from "../../components/Section";
import { ShowValues } from "../../components/ShowValues";
import { familyLabel, skillLabel, wholePercent } from "../../format";
import { useSnapshot } from "../../snapshotContext";
import "../../components/fields.css";
import { oneSkillTitle } from "./sentences";

const LABEL = "One skill by role family";

/** The chosen skill (kept in the address as ?skill=) across the role families. */
export function ByFamily() {
  const { skills } = useSnapshot();
  const [params, setParams] = useSearchParams();
  const selectId = useId();
  const asked = params.get("skill");
  const named = (name: string | undefined) =>
    skills?.by_family.find((r) => r.skill.toLowerCase() === name?.toLowerCase());
  // A hand-typed "C++" arrives as "C  ": an unescaped plus in an address means a space.
  const found = named(asked ?? undefined) ?? named(asked?.replaceAll(" ", "+"));
  const row = found ?? skills?.by_family[0];

  if (!skills || !row) {
    return (
      <Section label={LABEL} title="How does one skill differ by role family?">
        {skills ? <p>No skill has a role family estimate.</p> : <NotAvailable section="skills" />}
      </Section>
    );
  }
  const name = skillLabel(row.skill);
  const points = skills.families.flatMap((family) =>
    row.cells
      .filter((cell) => cell.family === family)
      .map((cell) => ({
        label: familyLabel(family),
        n: cell.family_postings,
        naming: cell.skill_postings,
        ...cell.interval,
      })),
  );
  const missing = skills.families.filter((f) => !row.cells.some((cell) => cell.family === f));
  const level = skills.credible_level;
  return (
    <Section
      label={LABEL}
      title={oneSkillTitle(row, skills.families)}
      actions={
        <>
          {/* The key closes an open table when the skill changes. */}
          <ShowValues
            key={row.skill}
            {...dotValues(points, `${name} by role family`, "Role family", level)}
          />
          <Limits place="skills.by_family" about="one skill by family" />
        </>
      }
    >
      <div className="field-row">
        <label htmlFor={selectId}>Skill</label>
        <select
          id={selectId}
          value={row.skill}
          onChange={(event) => setParams({ skill: event.target.value }, { replace: true })}
        >
          {skills.by_family.map((option) => (
            <option key={option.skill} value={option.skill}>
              {skillLabel(option.skill)}
            </option>
          ))}
        </select>
      </div>
      <p className="note">
        {asked !== null && !found && `No family estimate for “${asked}”; showing ${name}. `}
        Posterior means with {wholePercent(level)} credible intervals; n is the family's postings.
        The list holds the {skills.by_family.length} skills with a family estimate.
        {missing.length > 0 && ` No estimate for: ${missing.map(familyLabel).join(", ")}.`}
      </p>
      <DotInterval
        rows={points}
        level={level}
        label={`${name}: share by role family, highest first`}
      />
    </Section>
  );
}
