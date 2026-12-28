import { NotAvailable } from "../../components/NotAvailable";
import { count, moneyCompact, share } from "../../format";
import { useSnapshot } from "../../snapshotContext";

/** The four figures of the day. */
export function Figures() {
  const { overview } = useSnapshot();
  if (!overview) return <NotAvailable section="overview" />;
  const median = overview.usd_median_midpoint;
  const figures = [
    {
      value: count(overview.market_postings),
      name: `market postings · ${count(overview.employers)} employers`,
    },
    {
      value: count(overview.distinct_skills),
      name: "distinct skill names, listed by a source or matched in text",
    },
    {
      value: share(overview.remote_or_hybrid_share),
      name: `remote or hybrid, of ${count(overview.market_postings)} postings`,
    },
    {
      value: moneyCompact(median),
      name:
        (median === null
          ? "median stated USD pay: Not available"
          : `median stated USD pay (n ${count(overview.usd_postings)})`) +
        ` · ${share(overview.pay_disclosed_share)} of postings state pay`,
    },
  ];
  return (
    <ul className="figures" aria-label="Today's figures">
      {figures.map((figure) => (
        <li key={figure.name}>
          <span className="figure-value num">{figure.value}</span>
          <span className="figure-name">{figure.name}</span>
        </li>
      ))}
    </ul>
  );
}
