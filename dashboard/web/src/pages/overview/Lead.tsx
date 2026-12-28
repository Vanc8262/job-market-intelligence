import { Limits } from "../../components/Limits";
import { count, interval, longDate, share, skillLabel, wholePercent } from "../../format";
import { ROUTES } from "../../routes";
import type { Skills } from "../../snapshot";
import { useSnapshot } from "../../snapshotContext";

/** The counted figures of the skill the headline names, or null when no row is that skill. */
function evidence(lead: string, skills: Skills | null): string | null {
  // The longest name wins, so "C" never stands in for a longer skill that starts the same way.
  const row = skills?.top
    .filter((item) => lead.startsWith(`${item.skill} `))
    .sort((a, b) => b.skill.length - a.skill.length)[0];
  if (!skills || !row) return null;
  return (
    `${skillLabel(row.skill)}: ${count(row.postings)} of ${count(skills.market_postings)} ` +
    `market postings, ${share(row.share)} ` +
    `(${wholePercent(skills.credible_level)} credible interval ${interval(row.interval)}).`
  );
}

/** The date, the headline and what it is based on. */
export function Lead() {
  const { overview, skills, gold_generated_at } = useSnapshot();
  const headline = overview && evidence(overview.lead, skills);
  return (
    <section className="lead">
      <p className="label">Snapshot · {longDate(gold_generated_at)}</p>
      {/* Without a headline the page still asks its question; Figures says why. */}
      <h1>{overview?.lead ?? ROUTES[0].question}</h1>
      {overview && (
        <>
          <p className="lead-basis">
            Based on {count(overview.market_postings)} market postings from{" "}
            {count(overview.employers)} employers' hiring boards.{" "}
            {skills &&
              `Skill shares by role family are posterior means with ${wholePercent(skills.credible_level)} credible intervals; other shares are counted. `}
            One snapshot, so no trend verdict yet.
          </p>
          {headline && <p className="note num">{headline}</p>}
          <div className="actions">
            <Limits place="overview.lead" about="headline" />
          </div>
        </>
      )}
    </section>
  );
}
