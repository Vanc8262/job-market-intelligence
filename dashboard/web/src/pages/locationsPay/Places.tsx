import { RankBars, rankValues } from "../../charts/RankBars";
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

/** The listed names in order, then the postings with none, marked. */
function PlaceList({ kind, rows }: { kind: "region" | "city"; rows: CountShare[] }) {
  const { label, values } = KINDS[kind];
  const missing = missingPlace(kind);
  const listed = [
    ...rows.filter((row) => row.label !== "Unknown"),
    ...rows.filter((row) => row.label === "Unknown").map((row) => ({ ...row, label: missing })),
  ];
  return (
    <Section
      label={label}
      title={placeTitle(rows, kind)}
      actions={<ShowValues {...rankValues(listed, `Market postings by ${kind}`, values)} />}
    >
      <p className="note">
        The {count(rows.length)} largest groups by postings. Names are as read from each posting, so
        one place can appear under more than one name.
      </p>
      <RankBars rows={listed} highlight={missing} label={`${label} by share of market postings`} />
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
