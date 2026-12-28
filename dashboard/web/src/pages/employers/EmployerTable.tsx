import { Limits } from "../../components/Limits";
import { NotAvailable } from "../../components/NotAvailable";
import { Section } from "../../components/Section";
import { ShareBar, SortTable, type Column } from "../../components/SortTable";
import { count, share } from "../../format";
import type { EmployerRow } from "../../snapshot";
import { useSnapshot } from "../../snapshotContext";
import { marketEmployers, tableTitle } from "./sentences";

const LABEL = "Employers";

function columns(rows: EmployerRow[]): Column<EmployerRow>[] {
  const largest = Math.max(0, ...rows.map((row) => row.share)) || 1;
  return [
    {
      key: "employer",
      label: "Employer",
      text: true,
      value: (row) => row.employer,
      cell: (row) => row.employer,
    },
    {
      key: "postings",
      label: "Postings",
      value: (row) => row.postings,
      cell: (row) => count(row.postings),
    },
    {
      key: "share",
      label: "Share",
      value: (row) => row.share,
      cell: (row) => (
        <>
          {share(row.share)}
          <ShareBar share={row.share} largest={largest} />
        </>
      ),
    },
    {
      key: "remote",
      label: "Marked remote",
      value: (row) => row.remote,
      cell: (row) => count(row.remote),
    },
    {
      key: "salary_listed",
      label: "State pay",
      value: (row) => row.salary_listed,
      cell: (row) => count(row.salary_listed),
    },
  ];
}

export function EmployerTable() {
  const { employers: data } = useSnapshot();
  if (!data) {
    return (
      <Section label={LABEL} title="Which employers have the most postings?">
        <NotAvailable section="employers" />
      </Section>
    );
  }
  const rows = marketEmployers(data.employers);
  return (
    <Section
      label={LABEL}
      title={tableTitle(data, rows.length)}
      actions={<Limits place="employers.list" about="employers" />}
    >
      <p className="note">
        Share is of all market postings. Marked remote and State pay count an employer's postings:
        those marked remote (hybrid is not included), and those that state pay in any currency. A
        zero under State pay means no pay figure was read from its collected postings.
      </p>
      <SortTable
        rows={rows}
        columns={columns(rows)}
        initial={{ key: "postings", descending: true }}
        noun="employers"
        caption="Employers with the most market postings"
        regionLabel="Employers table"
      />
    </Section>
  );
}
