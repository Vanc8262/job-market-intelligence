import { useSnapshot } from "../snapshotContext";
import { Disclosure } from "./Disclosure";

/** "i Limits": what a figure does not say. The notes come from the snapshot. */
export function Limits({ place, about }: { place: string; about?: string }) {
  const notes = useSnapshot().limits[place];
  return (
    <Disclosure
      label={
        <>
          i Limits
          {about && <span className="visually-hidden">: {about}</span>}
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
