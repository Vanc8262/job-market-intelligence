import { StackedBar, stackedValues } from "../../charts/StackedBar";
import { Limits } from "../../components/Limits";
import { NotAvailable } from "../../components/NotAvailable";
import { Section } from "../../components/Section";
import { ShowValues } from "../../components/ShowValues";
import { count, money } from "../../format";
import { useSnapshot } from "../../snapshotContext";
import { statesNoPay, wherePayTitle } from "./sentences";

const LABEL = "Where and pay";

/** Workplace types, and the median of the postings that state USD pay. */
export function WherePay() {
  const { locations_pay: data } = useSnapshot();
  if (!data) {
    return (
      <Section label={LABEL} title="Where are the roles, and what do they pay?">
        <NotAvailable section="locations_pay" />
      </Section>
    );
  }
  const parts = data.workplace.map((row) => ({
    ...row,
    label: row.label.charAt(0).toUpperCase() + row.label.slice(1),
  }));
  const usd = data.currencies.find((row) => row.currency === "USD");
  return (
    <Section
      label={LABEL}
      title={wherePayTitle(data.workplace, data.pay_disclosed_share)}
      actions={
        <>
          <ShowValues {...stackedValues(parts, "Postings by workplace type", "Workplace")} />
          <Limits place="overview.where_pay" about="where and pay" />
        </>
      }
    >
      <StackedBar parts={parts} label="Workplace types" />
      <div className="pay">
        <p className="pay-value num">{money(usd?.median)}</p>
        <p className="note">
          {usd
            ? `Median annual midpoint of ${count(usd.postings)} postings that state USD pay.`
            : "Not available: no posting states USD pay."}{" "}
          {statesNoPay(data.pay_disclosed_share)} of postings state no pay, so this is not the
          market's median.
        </p>
      </div>
    </Section>
  );
}
