import { NotAvailable } from "../../components/NotAvailable";
import { Section } from "../../components/Section";
import { SortTable, type Column } from "../../components/SortTable";
import { count, money } from "../../format";
import type { EmployerPay as Row } from "../../snapshot";
import { useSnapshot } from "../../snapshotContext";
import { marketEmployers } from "../employers/sentences";

const LABEL = "Pay by employer";
/** How the export's issue begins when it leaves this table out. */
const WITHHELD = "Pay by employer is not shown";

const amount = (key: "median" | "minimum" | "maximum", label: string): Column<Row> => ({
  key,
  label,
  value: (row) => row[key],
  cell: (row) => money(row[key], row.currency),
});

const COLUMNS: Column<Row>[] = [
  {
    key: "employer",
    label: "Employer",
    text: true,
    value: (row) => row.employer,
    cell: (row) => row.employer,
  },
  {
    key: "postings",
    label: "Postings stating pay",
    value: (row) => row.postings,
    cell: (row) => count(row.postings),
  },
  amount("median", "Median"),
  amount("minimum", "Lowest minimum"),
  amount("maximum", "Highest maximum"),
];

export function EmployerPay() {
  const { locations_pay: data, issues } = useSnapshot();
  if (!data) {
    return (
      <Section label={LABEL} title="What do employers that state pay list?">
        <NotAvailable section="locations_pay" />
      </Section>
    );
  }
  const rows = marketEmployers(data.employer_pay);
  if (rows.length === 0) {
    const withheld = issues.some((issue) => issue.startsWith(WITHHELD));
    return (
      <Section label={LABEL} title={withheld ? WITHHELD : "No employer's pay is listed"}>
        <p>
          {withheld
            ? "Some postings state pay in currencies other than US dollars, and the stored " +
              "figures for each employer mix all its currencies, so they cannot be shown as " +
              "US dollars."
            : "This snapshot holds no pay figure for any employer."}
        </p>
      </Section>
    );
  }
  return (
    <Section label={LABEL} title="Stated USD pay by employer">
      <p className="note">
        Employers listed: {count(rows.length)}, chosen by how many of their postings state pay.
      </p>
      <SortTable
        rows={rows}
        columns={COLUMNS}
        initial={{ key: "postings", descending: true }}
        noun="employers"
        caption="Stated USD pay by employer"
        regionLabel="Pay by employer table"
      />
    </Section>
  );
}
