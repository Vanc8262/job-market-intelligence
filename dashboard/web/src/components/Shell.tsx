import type { ReactNode } from "react";
import { NavLink } from "react-router";
import { dateTime } from "../format";
import { ROUTES } from "../routes";
import { useSnapshot } from "../snapshotContext";
import { headerStatus } from "../status";
import { StatusLight } from "./StatusLight";

/** Header, export issues and the page itself. */
export function Shell({ children, now = new Date() }: { children: ReactNode; now?: Date }) {
  const snapshot = useSnapshot();
  const status = headerStatus(snapshot, now);
  return (
    <>
      <header className="masthead">
        <div className="masthead-row">
          <strong className="brand">
            JMIP <span>Market Report</span>
          </strong>
          <nav aria-label="Pages" className="pages">
            {ROUTES.map((route) => (
              // NavLink sets aria-current="page" on the current one.
              <NavLink key={route.path} to={route.path} end>
                {route.label}
              </NavLink>
            ))}
          </nav>
          <p className="as-of">
            <span>Data as of {dateTime(snapshot.gold_generated_at)}</span>
            <StatusLight light={status.light} text={status.text} />
          </p>
          <form method="post" action="/auth/sign-out">
            <button type="submit" className="btn">
              Sign out
            </button>
          </form>
        </div>
      </header>
      <main className="wrap">
        {snapshot.issues.length > 0 && (
          <section className="issues" aria-label="Data issues">
            <p className="label">Data issues</p>
            <ul>
              {snapshot.issues.map((issue) => (
                <li key={issue}>{issue}</li>
              ))}
            </ul>
          </section>
        )}
        {children}
      </main>
    </>
  );
}
