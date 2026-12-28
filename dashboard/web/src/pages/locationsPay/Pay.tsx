import { Limits } from "../../components/Limits";
import { NotAvailable } from "../../components/NotAvailable";
import { Section } from "../../components/Section";
import { count, DASH, money, share } from "../../format";
import type { LocationsPay } from "../../snapshot";
import { useSnapshot } from "../../snapshotContext";
import { payTitle } from "./sentences";

const LABEL = "Pay";

/** The USD figures, the share of postings that state pay, and other currencies unconverted. */
function Figures({ data }: { data: LocationsPay }) {
  const usd = data.currencies.find((row) => row.currency === "USD");
  const others = data.currencies.filter((row) => row.currency !== "USD");
  return (
    <>
      <p className="note">
        {share(data.pay_disclosed_share)} of market postings state pay (
        {count(data.postings_with_salary)}); {count(data.postings_without_salary)} state none. A
        posting's figure is the middle of its stated range, or the one amount it gives, treated as
        yearly; some may be hourly or misread.
      </p>
      {usd && (
        <>
          <dl className="pay-figures">
            <div>
              <dt>Median</dt>
              <dd className="num">{money(usd.median)}</dd>
            </div>
            <div>
              <dt>Average</dt>
              <dd className="num">{money(usd.average)}</dd>
            </div>
          </dl>
          <p className="note">
            US dollars only, from {count(usd.postings)} postings. Amounts are as read from the
            postings, not checked.
          </p>
        </>
      )}
      {others.length > 0 && (
        <div
          className="table-scroll"
          role="region"
          aria-label="Pay in other currencies"
          tabIndex={0}
        >
          <table className="values">
            <caption>Other currencies, not converted or checked</caption>
            <thead>
              <tr>
                {["Currency", "Postings", "Median"].map((name) => (
                  <th key={name} scope="col">
                    {name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {others.map((row) => (
                <tr key={row.currency}>
                  <th scope="row">{row.currency}</th>
                  <td>{count(row.postings)}</td>
                  {/* One amount is not a median. */}
                  <td>
                    {row.postings === 1 ? `${DASH} one posting` : money(row.median, row.currency)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

export function Pay() {
  const { locations_pay: data } = useSnapshot();
  if (!data) {
    return (
      <Section label={LABEL} title="What do the postings that state pay say?">
        <NotAvailable section="locations_pay" />
      </Section>
    );
  }
  return (
    <Section
      label={LABEL}
      title={payTitle(data.currencies.find((row) => row.currency === "USD"))}
      actions={<Limits place="locations_pay.salary" about="pay" />}
    >
      <Figures data={data} />
    </Section>
  );
}
