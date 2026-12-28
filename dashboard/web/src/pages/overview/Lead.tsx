import { Limits } from "../../components/Limits";
import { count, longDate, wholePercent } from "../../format";
import { ROUTES } from "../../routes";
import { useSnapshot } from "../../snapshotContext";

/** The date, the headline and what it is based on. */
export function Lead() {
  const { overview, skills, gold_generated_at } = useSnapshot();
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
            {skills
              ? `Shares are posterior means with ${wholePercent(skills.credible_level)} credible intervals; one`
              : "One"}{" "}
            snapshot, so no trend verdict yet.
          </p>
          <div className="actions">
            <Limits place="overview.lead" about="headline" />
          </div>
        </>
      )}
    </section>
  );
}
