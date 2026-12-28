import { NotAvailable } from "../components/NotAvailable";
import { ROUTES, type RoutePath } from "../routes";
import type { SectionName } from "../snapshot";
import { useSnapshot } from "../snapshotContext";

/** The page's question until its content is built. */
export function Placeholder({ path, section }: { path: RoutePath; section: SectionName }) {
  const snapshot = useSnapshot();
  const question = ROUTES.find((route) => route.path === path)?.question;
  return (
    <>
      <h1>{question}</h1>
      {snapshot[section] === null ? (
        <NotAvailable section={section} />
      ) : (
        <p>This page is not built yet.</p>
      )}
    </>
  );
}
