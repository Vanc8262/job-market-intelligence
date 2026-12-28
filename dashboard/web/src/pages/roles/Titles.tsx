import { NotAvailable } from "../../components/NotAvailable";
import { Section } from "../../components/Section";
import { ShareBar, SortTable, type Column } from "../../components/SortTable";
import { count, share } from "../../format";
import type { Roles, TitleRow } from "../../snapshot";
import { useSnapshot } from "../../snapshotContext";
import { titlesTitle } from "./sentences";

const LABEL = "Common titles";

function columns(titles: TitleRow[]): Column<TitleRow>[] {
  const largest = Math.max(0, ...titles.map((row) => row.share)) || 1;
  return [
    {
      key: "title",
      label: "Title",
      text: true,
      value: (row) => row.title,
      cell: (row) => row.title,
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
      key: "variants",
      label: "Raw titles",
      value: (row) => row.variants,
      cell: (row) => count(row.variants),
    },
  ];
}

function TitleTable({ roles }: { roles: Roles }) {
  return (
    <>
      <p className="note">
        The {count(roles.titles.length)} titles with the most postings, of{" "}
        {count(roles.distinct_titles)}. Raw titles: how many different wordings are grouped under
        the title.
      </p>
      <SortTable
        rows={roles.titles}
        columns={columns(roles.titles)}
        initial={{ key: "postings", descending: true }}
        noun="titles"
        caption="Titles with the most market postings"
        regionLabel="Common titles table"
      />
    </>
  );
}

export function Titles() {
  const { roles } = useSnapshot();
  return (
    <Section label={LABEL} title={roles ? titlesTitle(roles.titles) : "Which titles are common?"}>
      {roles ? <TitleTable roles={roles} /> : <NotAvailable section="roles" />}
    </Section>
  );
}
