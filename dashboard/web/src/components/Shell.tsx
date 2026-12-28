import { useEffect, useRef, type ReactNode } from "react";
import { matchPath, NavLink, useLocation } from "react-router";
import { dateTime } from "../format";
import { ROUTES } from "../routes";
import { useSnapshot } from "../snapshotContext";
import { headerStatus } from "../status";
import { useNow } from "../useNow";
import { StatusLight } from "./StatusLight";

/**
 * Names the tab after the page. Moving to another page also starts it at the top with the
 * focus on its content; the first load and a change of query (?skill=) leave both alone.
 */
function usePageChange() {
  const { pathname } = useLocation();
  const main = useRef<HTMLElement>(null);
  const shown = useRef(pathname);

  useEffect(() => {
    const route = ROUTES.find(({ path }) => matchPath(path, pathname));
    document.title = `${route?.label ?? "Page not found"} · JMIP Market Report`;
    if (shown.current === pathname) return;
    shown.current = pathname;
    window.scrollTo(0, 0);
    main.current?.focus({ preventScroll: true });
  }, [pathname]);

  return main;
}

/** Header, export issues and the page itself. */
export function Shell({ children }: { children: ReactNode }) {
  const snapshot = useSnapshot();
  const status = headerStatus(snapshot, useNow());
  const main = usePageChange();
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
      <main className="wrap" ref={main} tabIndex={-1}>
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
