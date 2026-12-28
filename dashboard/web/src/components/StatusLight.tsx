import type { Light } from "../status";

/** A dot and its words; the colour never carries the meaning alone. */
export function StatusLight({ light, text }: { light: Light; text: string }) {
  return (
    <span className="status">
      <span className={`status-dot status-dot--${light}`} aria-hidden="true" />
      {text}
    </span>
  );
}
