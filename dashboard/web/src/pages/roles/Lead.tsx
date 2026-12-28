import { count, longDate } from "../../format";
import { ROUTES } from "../../routes";
import { useSnapshot } from "../../snapshotContext";
import { largestFamilyTitle } from "../overview/sentences";
import { useMarketPostings } from "../useMarketPostings";

const QUESTION = ROUTES[2].question;

/** The answer in one sentence and what it was counted over. */
export function Lead() {
  const { roles, gold_generated_at } = useSnapshot();
  const market = useMarketPostings();
  return (
    <section className="lead">
      <p className="label">Roles · {longDate(gold_generated_at)}</p>
      <h1>{roles ? largestFamilyTitle(roles.families) : QUESTION}</h1>
      {roles && (
        <p className="lead-basis">
          {market !== null && `${count(market)} market postings. `}
          {count(roles.distinct_titles)} distinct titles after tidying their wording. One snapshot,
          so no trend verdict yet.
        </p>
      )}
    </section>
  );
}
