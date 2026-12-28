import { count, DASH, familyLabel, interval, intervalFigures, share, skillLabel, wholePercent } from "../format";
import type { Cell } from "../components/ShowValues";
import type { SkillByFamily } from "../snapshot";
import { NoRows } from "./chartParts";
import "./HeatTable.css";

const STEPS = ["under 15%", "15–30%", "30–50%", "50–70%", "70% and up"];
const CAPTION = "Share of each role family's postings that name the skill";

/**
 * The step 1 to 5 of a posterior mean; each step includes its lower bound. It reads the printed
 * figure (the mean to three decimals), so a cell that shows "30.0%" is shaded as 30%.
 */
export function heatStep(mean: number): number {
  const printed = parseFloat(share(mean));
  return 1 + [15, 30, 50, 70].filter((bound) => printed >= bound).length;
}

const cellOf = (row: SkillByFamily, family: string) =>
  row.cells.find((cell) => cell.family === family);

export function heatValues(
  skills: SkillByFamily[],
  families: string[],
  caption = CAPTION,
  level = 0.9,
) {
  return {
    caption,
    columns: [
      "Skill and family",
      "Posterior mean share",
      `${wholePercent(level)} interval`,
      "Postings naming the skill",
      "Family postings",
    ],
    rows: skills.flatMap((row) =>
      families.map((family): Cell[] => {
        const cell = cellOf(row, family);
        return [
          `${skillLabel(row.skill)} · ${familyLabel(family)}`,
          share(cell?.interval.mean),
          interval(cell?.interval),
          cell?.skill_postings ?? null,
          cell?.family_postings ?? null,
        ];
      }),
    ),
  };
}

/** Skills by role family, shaded in five steps; every figure is also written out. */
export function HeatTable({
  skills,
  families,
  label = CAPTION,
  level = 0.9,
}: {
  skills: SkillByFamily[];
  families: string[];
  label?: string;
  level?: number;
}) {
  if (skills.length === 0 || families.length === 0) return <NoRows />;
  const familyPostings = (family: string) =>
    skills.map((row) => cellOf(row, family)).find(Boolean)?.family_postings;
  return (
    <div className="chart">
      <div className="table-scroll" role="region" aria-label={label} tabIndex={0}>
        <table className="heat">
          <caption className="visually-hidden">{label}</caption>
          <thead>
            <tr>
              <th scope="col">Skill</th>
              {families.map((family) => (
                <th key={family} scope="col">
                  {familyLabel(family)}
                  <span className="chart-n">n {count(familyPostings(family))}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {skills.map((row) => (
              <tr key={row.skill}>
                <th scope="row">{skillLabel(row.skill)}</th>
                {families.map((family) => {
                  const estimate = cellOf(row, family)?.interval;
                  return estimate ? (
                    <td key={family} className={`heat-${heatStep(estimate.mean)}`}>
                      <span className="chart-value">{share(estimate.mean)}</span>
                      <span className="chart-interval">{intervalFigures(estimate)}</span>
                    </td>
                  ) : (
                    <td key={family}>{DASH}</td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="chart-key">
        <span>Posterior mean share of the family's postings that name the skill:</span>
        {STEPS.map((step, index) => (
          <span key={step} className="chart-swatch-item">
            <span className={`chart-swatch heat-${index + 1}`} aria-hidden="true" />
            {step}
          </span>
        ))}
        <span>Small figures: {wholePercent(level)} credible interval.</span>
      </div>
    </div>
  );
}
