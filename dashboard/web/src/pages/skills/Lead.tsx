import { count, longDate, share } from "../../format";
import { ROUTES } from "../../routes";
import { useSnapshot } from "../../snapshotContext";
import { topSkillsTitle } from "./sentences";

const QUESTION = ROUTES[1].question;

/** The answer in one sentence and what it was counted over. */
export function Lead() {
  const { skills, gold_generated_at } = useSnapshot();
  return (
    <section className="lead">
      <p className="label">Skills · {longDate(gold_generated_at)}</p>
      <h1>{skills ? topSkillsTitle(skills.top) : QUESTION}</h1>
      {skills && (
        <p className="lead-basis">
          {count(skills.market_postings)} market postings. {share(skills.coverage_share)} of them
          have at least one skill listed or matched. {count(skills.distinct_skills)} distinct skill
          names were listed by a source or matched from a fixed list. One snapshot, so no trend
          verdict yet.
        </p>
      )}
    </section>
  );
}
