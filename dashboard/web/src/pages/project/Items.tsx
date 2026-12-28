import { NotAvailable } from "../../components/NotAvailable";
import { Section } from "../../components/Section";
import { date, wholePercent } from "../../format";
import type { ProjectItem } from "../../snapshot";
import { useSnapshot } from "../../snapshotContext";
import { GROUPS, groupTitle } from "./sentences";

function Item({ item }: { item: ProjectItem }) {
  return (
    <li>
      <strong>{item.name}</strong>
      {item.note && <span>{item.note}</span>}
      {(item.date !== null || item.progress !== null) && (
        <span className="note num">
          {[
            item.date && `${item.status === "done" ? "Finished" : "Due"} ${date(item.date)}`,
            item.progress !== null && `Progress ${wholePercent(item.progress)}`,
          ]
            .filter(Boolean)
            .join(" · ")}
        </span>
      )}
    </li>
  );
}

/** One block for each status the items have, in reading order. */
export function Items() {
  const { project } = useSnapshot();
  if (!project) {
    return (
      <Section label="Roadmap" title="What is built, and what is next?">
        <NotAvailable section="project" />
      </Section>
    );
  }
  return (
    <>
      {GROUPS.map(({ status, label, words }) => {
        const items = project.items.filter((item) => item.status === status);
        if (items.length === 0) return null;
        return (
          <Section key={status} label={label} title={groupTitle(items.length, words)}>
            <ul className="project-items" aria-label={label}>
              {items.map((item) => (
                <Item key={item.name} item={item} />
              ))}
            </ul>
          </Section>
        );
      })}
    </>
  );
}
