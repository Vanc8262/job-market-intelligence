import { useId, type ReactNode } from "react";
import { Boundary } from "./Boundary";

/** A block of a page: small label, the answer as a sentence, then the evidence. */
export function Section({
  label,
  title,
  actions,
  children,
}: {
  label: string;
  title: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
}) {
  const headingId = useId();
  return (
    <section className="section" aria-labelledby={headingId}>
      <div className="section-head">
        <div>
          <p className="label">{label}</p>
          <h2 id={headingId}>{title}</h2>
        </div>
        {actions && (
          <div className="actions">
            <Boundary>{actions}</Boundary>
          </div>
        )}
      </div>
      <Boundary>{children}</Boundary>
    </section>
  );
}
