import { useSnapshot } from "../snapshotContext";
import { Disclosure } from "./Disclosure";

/** "i Limits": what a figure does not say. The notes come from the snapshot. */
export function Limits({ place }: { place: string }) {
  const notes = useSnapshot().limits[place];
  return (
    <Disclosure
      label={
        <>
          <span aria-hidden="true">i </span>Limits
        </>
      }
    >
      {notes && notes.length > 0 ? (
        <ul className="notes">
          {notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      ) : (
        <p>No notes are recorded for this figure.</p>
      )}
    </Disclosure>
  );
}
