import { fireEvent, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fullSnapshot, renderWithSnapshot } from "../testing/render";
import { Limits } from "./Limits";
import { Section } from "./Section";
import { ShowValues } from "./ShowValues";
import { StatusLight } from "./StatusLight";

afterEach(() => vi.restoreAllMocks());

describe("Limits", () => {
  const place = "skills.top";
  const note = fullSnapshot.limits[place]![0]!;

  it("opens and closes by keyboard", async () => {
    const user = userEvent.setup();
    renderWithSnapshot(<Limits place={place} />);
    const button = screen.getByRole("button", { name: "i Limits" });
    expect(button).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText(note)).not.toBeInTheDocument();

    await user.tab();
    expect(button).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(button).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(note)).toBeInTheDocument();

    await user.keyboard("{Escape}");
    expect(button).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText(note)).not.toBeInTheDocument();
    expect(button).toHaveFocus();

    await user.keyboard(" ");
    expect(screen.getByText(note)).toBeInTheDocument();
    await user.keyboard(" ");
    expect(screen.queryByText(note)).not.toBeInTheDocument();
  });

  it("says so when a place has no notes", async () => {
    renderWithSnapshot(<Limits place={"nowhere"} />);
    await userEvent.click(screen.getByRole("button", { name: "i Limits" }));
    expect(screen.getByText("No notes are recorded for this figure.")).toBeInTheDocument();
  });
});

describe("button names and focus", () => {
  it("starts each name with the visible words and then says what it is about", async () => {
    const user = userEvent.setup();
    renderWithSnapshot(
      <>
        <Limits place={"skills.top"} about="Top skills" />
        <ShowValues caption="Role families" columns={["Family"]} rows={[]} />
      </>,
    );
    expect(screen.getByRole("button", { name: "i Limits: Top skills" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Show values: Role families" }));
    expect(screen.getByRole("button", { name: "Hide values: Role families" })).toBeInTheDocument();
  });

  it("focuses the button on a click, so Escape works where a click does not focus", () => {
    renderWithSnapshot(<Limits place={"skills.top"} />);
    const button = screen.getByRole("button", { name: "i Limits" });
    // fireEvent does not move focus by itself, like a mouse click in Safari.
    fireEvent.click(button);
    expect(button).toHaveFocus();
  });
});

describe("ShowValues", () => {
  it("opens the exact table by keyboard and closes it again", async () => {
    const user = userEvent.setup();
    renderWithSnapshot(
      <ShowValues
        caption="Skills"
        columns={["Skill", "Postings", "Share"]}
        rows={[["Python", 25666, null]]}
      />,
    );
    await user.tab();
    await user.keyboard("{Enter}");
    expect(screen.getByRole("table", { name: "Skills" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Share" })).toHaveAttribute("scope", "col");
    expect(screen.getByRole("rowheader", { name: "Python" })).toHaveAttribute("scope", "row");
    expect(screen.getAllByRole("cell").map((cell) => cell.textContent)).toEqual(["25,666", "—"]);

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Show values: Skills" })).toHaveFocus();
  });
});

describe("Section and StatusLight", () => {
  function Broken(): never {
    throw new Error("synthetic failure");
  }

  it("keeps a failing section to its own panel", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    renderWithSnapshot(
      <>
        <Section label="One" title="This one breaks">
          <Broken />
        </Section>
        <Section label="Two" title="This one stands" actions={<button type="button">Act</button>}>
          <p>Still here</p>
        </Section>
      </>,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("could not be shown");
    expect(screen.getByRole("region", { name: "This one breaks" })).toBeInTheDocument();
    expect(screen.getByText("Still here")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Act" })).toBeInTheDocument();
  });

  it("keeps a failing action away from the rest of the section", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    renderWithSnapshot(
      <Section label="One" title="Actions break" actions={<Broken />}>
        <p>Still here</p>
      </Section>,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("could not be shown");
    expect(screen.getByText("Still here")).toBeInTheDocument();
  });

  it("puts words beside the light", () => {
    renderWithSnapshot(<StatusLight light="red" text="Failed" />);
    expect(screen.getByText("Failed")).toBeInTheDocument();
  });
});
