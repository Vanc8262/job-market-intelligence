import { useId, useState } from "react";
import { percent } from "../../charts/chartParts";
import { Limits } from "../../components/Limits";
import { NotAvailable } from "../../components/NotAvailable";
import { Section } from "../../components/Section";
import { count, DASH, interval, share, skillLabel, wholePercent } from "../../format";
import type { Skills } from "../../snapshot";
import { useSnapshot } from "../../snapshotContext";
import { categoryText, COLUMNS, nextSort, sortSkills, type Sort } from "./sort";

const LABEL = "Top skills";
const SHOWN = 20;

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

function SkillTable({ skills }: { skills: Skills }) {
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<Sort>({ key: "postings", descending: true });
  const [all, setAll] = useState(false);
  const searchId = useId();
  const tableId = useId();

  const wanted = search.trim().toLowerCase();
  const matches = skills.top.filter((row) => row.skill.toLowerCase().includes(wanted));
  const rows = sortSkills(matches, sort);
  const shown = all ? rows : rows.slice(0, SHOWN);
  // One scale for every search and sort, so bars stay comparable.
  const largest = Math.max(0, ...skills.top.map((row) => row.share)) || 1;
  const level = wholePercent(skills.credible_level);
  const sorted =
    sort.key === "interval"
      ? "the interval's lower end"
      : COLUMNS.find((column) => column.key === sort.key)!.label.toLowerCase();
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
      <div className="skill-search">
        <label htmlFor={searchId}>Search these skills</label>
        <input
          id={searchId}
          type="search"
          value={search}
          aria-controls={tableId}
          onChange={(event) => setSearch(event.target.value)}
        />
        <p role="status" className="note">
          Showing {count(shown.length)} of {count(rows.length)}{" "}
          {wanted ? "matching skills" : "skills"}, sorted by {sorted},{" "}
          {sort.descending ? "descending" : "ascending"}.
        </p>
      </div>
      <div className="table-scroll" role="region" aria-label="Top skills table" tabIndex={0}>
        <table className="values skill-table" id={tableId}>
          <caption className="visually-hidden">Skills in the most market postings</caption>
          <thead>
            <tr>
              {COLUMNS.map(({ key, label }) => (
                <th
                  key={key}
                  scope="col"
                  aria-sort={
                    sort.key === key ? (sort.descending ? "descending" : "ascending") : undefined
                  }
                >
                  <button type="button" onClick={() => setSort(nextSort(sort, key))}>
                    {key === "interval" ? `${level} interval` : label}
                    <span aria-hidden="true">
                      {sort.key === key ? (sort.descending ? " ▼" : " ▲") : ""}
                    </span>
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((row) => (
              <tr key={row.skill}>
                <th scope="row">{skillLabel(row.skill)}</th>
                <td>{count(row.postings)}</td>
                <td>
                  {share(row.share)}
                  <span className="skill-track" aria-hidden="true">
                    <span className="skill-bar" style={{ width: percent(row.share, largest) }} />
                  </span>
                </td>
                <td>{interval(row.interval)}</td>
                <td>{count(row.explicit)}</td>
                <td>{count(row.inferred)}</td>
                <td className="skill-categories">{categoryText(row) ?? DASH}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length === 0 && (
        <p>{wanted ? `No listed skill matches “${search.trim()}”.` : "No rows to show."}</p>
      )}
      {rows.length > SHOWN && (
        <div>
          <button type="button" className="btn" aria-controls={tableId} onClick={() => setAll(!all)}>
            {all ? `Show the first ${SHOWN}` : `Show all ${count(rows.length)}`}
          </button>
        </div>
      )}
    </>
  );
}
