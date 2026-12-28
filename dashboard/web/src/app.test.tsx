import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { App } from "./App";
import { ROUTES } from "./routes";
import { emptySnapshot, fullSnapshot, renderWithSnapshot } from "./testing/render";

describe("shell", () => {
  it("shows the brand, the pages, the data date, the status and sign out", () => {
    renderWithSnapshot(<App />);
    const header = within(screen.getByRole("banner"));
    expect(header.getByText("Market Report")).toBeInTheDocument();
    expect(header.getAllByRole("link").map((link) => link.textContent)).toEqual(
      ROUTES.map((route) => route.label),
    );
    expect(header.getByText("Data as of Dec 27, 6:25 AM ET")).toBeInTheDocument();
    // The fixture is amber, and stays so however old it gets.
    expect(header.getByText("Needs attention")).toBeInTheDocument();
    const signOut = header.getByRole("button", { name: "Sign out" });
    expect(signOut.closest("form")).toHaveAttribute("action", "/auth/sign-out");
    expect(signOut.closest("form")).toHaveAttribute("method", "post");
    expect(screen.queryByRole("region", { name: "Data issues" })).not.toBeInTheDocument();
  });

  it("marks the current page and follows a link", async () => {
    renderWithSnapshot(<App />, { path: "/skills" });
    const nav = within(screen.getByRole("navigation", { name: "Pages" }));
    expect(nav.getByRole("link", { name: "Skills" })).toHaveAttribute("aria-current", "page");
    expect(nav.getByRole("link", { name: "Overview" })).not.toHaveAttribute("aria-current");
    await userEvent.click(nav.getByRole("link", { name: "Roles" }));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "is the largest named family",
    );
  });

  it("lists the issues of the empty fixture and dates nothing", () => {
    renderWithSnapshot(<App />, { snapshot: emptySnapshot });
    const issues = screen.getByRole("region", { name: "Data issues" });
    expect(within(issues).getAllByRole("listitem")).toHaveLength(7);
    expect(screen.getByRole("banner")).toHaveTextContent("Data as of —");
    expect(screen.getByRole("banner")).toHaveTextContent("Failed");
  });
});

describe("routes", () => {
  it.each(ROUTES)("renders $path with the full and the empty fixture", (route) => {
    const filled = renderWithSnapshot(<App />, { path: route.path, snapshot: fullSnapshot });
    // A built page is headed by its finding; a page still to come by its question.
    const findings: Partial<Record<string, string>> = {
      "/": fullSnapshot.overview!.lead,
      "/skills": "appear in the most market postings",
      "/roles": "is the largest named family",
      "/employers": "has the most postings",
      "/locations-pay": "marked remote or hybrid",
      "/pipeline": "Needs attention",
    };
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      findings[route.path] ?? route.question,
    );
    expect(screen.queryByText("Not available")).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    filled.unmount();

    renderWithSnapshot(<App />, { path: route.path, snapshot: emptySnapshot });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(route.question);
    // A page with several blocks says it once for each.
    expect(screen.getAllByText("Not available").length).toBeGreaterThan(0);
    expect(screen.getAllByText("no data in this fixture.").length).toBeGreaterThan(0);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows a not-found page for an unknown address", () => {
    renderWithSnapshot(<App />, { path: "/labels" });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Page not found");
  });
});
