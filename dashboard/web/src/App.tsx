import type { ComponentType } from "react";
import { Route, Routes, useLocation } from "react-router";
import { Boundary } from "./components/Boundary";
import { Shell } from "./components/Shell";
import { Employers } from "./pages/Employers";
import { LocationsPay } from "./pages/LocationsPay";
import { NotFound } from "./pages/NotFound";
import { Overview } from "./pages/Overview";
import { Pipeline } from "./pages/Pipeline";
import { Project } from "./pages/Project";
import { Roles } from "./pages/Roles";
import { Skills } from "./pages/Skills";
import { ROUTES, type RoutePath } from "./routes";

const PAGES: Record<RoutePath, ComponentType> = {
  "/": Overview,
  "/skills": Skills,
  "/roles": Roles,
  "/employers": Employers,
  "/locations-pay": LocationsPay,
  "/pipeline": Pipeline,
  "/project": Project,
};

/** The router and the snapshot are provided by the caller (main.tsx, or a test). */
export function App() {
  const { pathname } = useLocation();
  return (
    <Boundary>
      <Shell>
        {/* The key clears a failed page when the reader moves to another one. */}
        <Boundary key={pathname}>
          <Routes>
            {ROUTES.map(({ path }) => {
              const Page = PAGES[path];
              return <Route key={path} path={path} element={<Page />} />;
            })}
            <Route path="*" element={<NotFound />} />
          </Routes>
        </Boundary>
      </Shell>
    </Boundary>
  );
}
