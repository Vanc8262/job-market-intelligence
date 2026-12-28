import { count, longDate } from "../../format";
import { ROUTES } from "../../routes";
import { useSnapshot } from "../../snapshotContext";
import { wherePayTitle } from "../overview/sentences";
import { useMarketPostings } from "../useMarketPostings";

const QUESTION = ROUTES[4].question;

/** The answer in one sentence and what it was counted over. */
export function Lead() {
  const { locations_pay: data, gold_generated_at } = useSnapshot();
  const market = useMarketPostings();
  return (
    <section className="lead">
      <p className="label">Locations &amp; pay · {longDate(gold_generated_at)}</p>
      <h1>{data ? wherePayTitle(data.workplace, data.pay_disclosed_share) : QUESTION}</h1>
      {data && (
        <p className="lead-basis">
          {market !== null && `${count(market)} market postings: `}
          {count(data.postings_with_salary)} state pay and {count(data.postings_without_salary)} do
          not. One snapshot, so no trend verdict yet.
        </p>
      )}
    </section>
  );
}
