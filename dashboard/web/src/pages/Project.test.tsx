import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Snapshot } from "../snapshot";
import { emptySnapshot, fullSnapshot, renderWithSnapshot } from "../testing/render";
import { Project } from "./Project";
import { labelsTitle, projectTitle } from "./project/sentences";

const project = fullSnapshot.project!;
const withProject = (part: Partial<typeof project>): Snapshot => ({
  ...fullSnapshot,
  project: { ...project, ...part },
});
const items = (name: string) => within(screen.getByRole("list", { name }));

describe("Project with the full fixture", () => {
  it("groups the items by status with dates and what they wait on", () => {
    renderWithSnapshot(<Project />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "1 of 4 listed items is done",
    );
    expect(items("Done").getByRole("listitem")).toHaveTextContent(
      "Finished Dec 16, 2026 · Progress 100%",
    );
    expect(items("In progress").getByRole("listitem")).toHaveTextContent("Progress 24%");
    expect(items("Waiting").getByRole("listitem")).toHaveTextContent("Waiting for more labels");
    expect(items("Next").getByRole("listitem")).toHaveTextContent("Example trends");
    expect(
      screen.getByRole("heading", { name: "120 of 500 posting labels so far" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("dashes an unknown label count and leaves out empty groups", () => {
    renderWithSnapshot(<Project />, {
      snapshot: withProject({ labels_done: null, items: [project.items[0]!] }),
    });
    expect(screen.getByText("Labelled").parentElement).toHaveTextContent("—");
    expect(
      screen.getByRole("heading", { name: "The label count is not in this snapshot" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Waiting" })).not.toBeInTheDocument();
  });

  it.each([
    ["empty snapshot", emptySnapshot],
    ["null section", { ...fullSnapshot, project: null }],
  ])("asks its question with the %s", (_, snapshot) => {
    renderWithSnapshot(<Project />, { snapshot });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Where does the project stand?",
    );
    expect(screen.getAllByText("Not available")).toHaveLength(2);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("handles no items and no target", () => {
    expect(projectTitle([])).toBe("No project item is listed");
    expect(labelsTitle(1, null)).toBe("1 posting label so far");
  });
});
