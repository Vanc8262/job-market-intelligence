import { RankBars, rankValues } from "../../charts/RankBars";
import { NotAvailable } from "../../components/NotAvailable";
import { Section } from "../../components/Section";
import { ShowValues } from "../../components/ShowValues";
import { categoryLabel, count } from "../../format";
import { useSnapshot } from "../../snapshotContext";
import { categoriesTitle } from "./sentences";

const LABEL = "Skill categories";

/** Postings that name at least one skill of each category. */
export function Categories() {
  const { skills } = useSnapshot();
  if (!skills) {
    return (
      <Section label={LABEL} title="Which kinds of skill are asked for?">
        <NotAvailable section="skills" />
      </Section>
    );
  }
  const rows = skills.categories.map((row) => ({ ...row, label: categoryLabel(row.label) }));
  return (
    <Section
      label={LABEL}
      title={categoriesTitle(skills.categories)}
      actions={<ShowValues {...rankValues(rows, "Postings by skill category", "Category")} />}
    >
      <p className="note">
        Counted shares of {count(skills.market_postings)} market postings. A posting can name skills
        of several categories, so the shares do not add to 100%.
      </p>
      <RankBars rows={rows} label="Skill categories by counted share of market postings" />
    </Section>
  );
}
