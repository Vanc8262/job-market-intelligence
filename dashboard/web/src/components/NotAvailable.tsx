import type { SectionName } from "../snapshot";
import { useSnapshot } from "../snapshotContext";

/** Says that a section is missing, with the reason the export recorded. */
export function NotAvailable({ section }: { section: SectionName }) {
  const { issues } = useSnapshot();
  const prefix = `Section ${section} could not be built: `;
  const reason = issues.find((issue) => issue.startsWith(prefix))?.slice(prefix.length);
  return (
    <div className="not-available">
      <p>
        <strong>Not available</strong>
      </p>
      <p>{reason ?? "The export recorded no reason."}</p>
    </div>
  );
}
