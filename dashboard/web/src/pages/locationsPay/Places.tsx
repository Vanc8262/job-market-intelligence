import { RankBars, rankValues } from "../../charts/RankBars";
import { Limits } from "../../components/Limits";
import { NotAvailable } from "../../components/NotAvailable";
import { Section } from "../../components/Section";
import { ShowValues } from "../../components/ShowValues";
import { count } from "../../format";
import type { CountShare } from "../../snapshot";
import { useSnapshot } from "../../snapshotContext";
import { missingPlace, placeTitle } from "./sentences";

const KINDS = {
  region: { label: "Regions", question: "Which regions?", values: "Region" },
  city: { label: "Cities", question: "Which cities?", values: "City" },
} as const;

const DRAWN = 12;

/** The names the chart warns about only when both are listed. */
function splitNames(rows: CountShare[]): boolean {
  return ["California", "CA"].every((name) => rows.some((row) => row.label === name));
}

/**
 * The listed names, then the postings with none, marked. The chart draws the largest names;
 * "Show values" has every listed one.
 */
function PlaceList({ kind, rows }: { kind: "region" | "city"; rows: CountShare[] }) {
  const { label, values } = KINDS[kind];
  const missing = missingPlace(kind);
  const named = rows
    .filter((row) => row.label !== "Unknown")
    .sort((a, b) => b.postings - a.postings);
  const none = rows
    .filter((row) => row.label === "Unknown")
    .map((row) => ({ ...row, label: missing }));
  const listed = [...named, ...none];
  const drawn = [...named.slice(0, DRAWN), ...none];
  return (
    <Section
      label={label}
      title={placeTitle(rows, kind)}
      actions={
        <>
          <ShowValues {...rankValues(listed, `Market postings by ${kind}`, values)} />
          {kind === "region" && <Limits place="locations_pay.places" about="regions and cities" />}
        </>
      }
    >
      <p className="note">
        {named.length > DRAWN
          ? `The chart draws the ${DRAWN} largest of the ${count(named.length)} names listed; ` +
            "Show values has them all. "
          : `${count(named.length)} names listed, by postings. `}
        Names are as read from each posting.
        {splitNames(rows) && " California and CA are counted apart."}
      </p>
      <RankBars rows={drawn} highlight={missing} label={`${label} by share of market postings`} />
    </Section>
  );
}

/** Regions and cities side by side. */
export function Places() {
  const { locations_pay: data } = useSnapshot();
  if (!data) {
    return (
      <div className="cols places">
        {(["region", "city"] as const).map((kind) => (
          <Section key={kind} label={KINDS[kind].label} title={KINDS[kind].question}>
            <NotAvailable section="locations_pay" />
          </Section>
        ))}
      </div>
    );
  }
  return (
    <div className="cols places">
      <PlaceList kind="region" rows={data.regions} />
      <PlaceList kind="city" rows={data.cities} />
    </div>
  );
}
