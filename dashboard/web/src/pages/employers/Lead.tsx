import { count, longDate } from "../../format";
import { ROUTES } from "../../routes";
import { useSnapshot } from "../../snapshotContext";
import { useMarketPostings } from "../useMarketPostings";
import { concentrationTitle, marketEmployers } from "./sentences";

const QUESTION = ROUTES[3].question;

/** The answer in one sentence and what it was counted over. */
export function Lead() {
  const { employers, gold_generated_at } = useSnapshot();
  const market = useMarketPostings();
  return (
    <section className="lead">
      <p className="label">Employers · {longDate(gold_generated_at)}</p>
      <h1>{employers ? concentrationTitle(marketEmployers(employers.employers)) : QUESTION}</h1>
      {employers && (
        <p className="lead-basis">
          {count(employers.distinct_employers)} employers have market postings
          {market !== null && `, ${count(market)} postings in all`}. These are open postings on the
          boards JMIP collects, not hires. One snapshot, so no trend verdict yet.
        </p>
      )}
    </section>
  );
}
