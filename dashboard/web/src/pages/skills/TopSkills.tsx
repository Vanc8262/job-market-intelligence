import { Limits } from "../../components/Limits";
import { NotAvailable } from "../../components/NotAvailable";
import { Section } from "../../components/Section";
import { ShareBar, SortTable, type Column } from "../../components/SortTable";
import { count, DASH, interval, share, skillLabel, wholePercent } from "../../format";
import type { Skills, SkillShare } from "../../snapshot";
import { useSnapshot } from "../../snapshotContext";
import { categoryText } from "./sort";

const LABEL = "Top skills";

/** Every listed skill with its counted share, interval and how it was found. */
export function TopSkills() {
  const { skills } = useSnapshot();
  if (!skills) {
    return (
      <Section label={LABEL} title="Which skills appear in the most postings?">
        <NotAvailable section="skills" />
      </Section>
    );
  }
  return (
    <Section
      label={LABEL}
      title={`The ${count(skills.top.length)} skills named in the most postings`}
      actions={<Limits place="skills.top" about="top skills" />}
    >
      <SkillTable skills={skills} />
    </Section>
  );
}

function columns(skills: Skills): Column<SkillShare>[] {
  // One scale for every search and sort, so bars stay comparable.
  const largest = Math.max(0, ...skills.top.map((row) => row.share)) || 1;
  return [
    {
      key: "skill",
      label: "Skill",
      text: true,
      value: (row) => row.skill,
      cell: (row) => skillLabel(row.skill),
    },
    {
      key: "postings",
      label: "Postings",
      value: (row) => row.postings,
      cell: (row) => count(row.postings),
    },
    {
      key: "share",
      label: "Share",
      value: (row) => row.share,
      cell: (row) => (
        <>
          {share(row.share)}
          <ShareBar share={row.share} largest={largest} />
        </>
      ),
    },
    {
      key: "interval",
      label: `${wholePercent(skills.credible_level)} interval`,
      sortedAs: "the interval's lower end",
      value: (row) => row.interval?.low ?? null,
      cell: (row) => interval(row.interval),
    },
    {
      key: "explicit",
      label: "Explicit",
      value: (row) => row.explicit,
      cell: (row) => count(row.explicit),
    },
    {
      key: "inferred",
      label: "Inferred",
      value: (row) => row.inferred,
      cell: (row) => count(row.inferred),
    },
    {
      key: "categories",
      label: "Categories",
      text: true,
      value: categoryText,
      cell: (row) => categoryText(row) ?? DASH,
    },
  ];
}

function SkillTable({ skills }: { skills: Skills }) {
  const level = wholePercent(skills.credible_level);
  // A row without an explicit count leaves the sum unknown, so nothing is claimed about it.
  const explicit = skills.top.reduce<number | null>(
    (sum, row) => (sum === null || row.explicit === null ? null : sum + row.explicit),
    0,
  );
  const named = skills.top.reduce((sum, row) => sum + row.postings, 0);

  return (
    <>
      <p className="note">
        Share is counted: postings naming the skill out of {count(skills.market_postings)} market
        postings. The {level} credible interval is the posterior's, so it surrounds the posterior
        mean, which can differ slightly from the share. Explicit: listed as a skill by the source.
        Inferred: matched in the posting's text.
      </p>
      <p className="note">
        {explicit !== null && explicit < named * 0.05
          ? "Nearly every count here comes from text matching, and a mention is not a requirement."
          : "A mention of a skill is not a requirement."}
      </p>
      <SortTable
        rows={skills.top}
        columns={columns(skills)}
        initial={{ key: "postings", descending: true }}
        noun="skills"
        caption="Skills in the most market postings"
        regionLabel="Top skills table"
      />
    </>
  );
}
