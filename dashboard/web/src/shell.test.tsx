import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import type { Snapshot } from "./snapshot";
import { SnapshotProvider } from "./snapshotContext";
import { fullSnapshot, renderWithSnapshot } from "./testing/render";

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const nav = () => within(screen.getByRole("navigation", { name: "Pages" }));

describe("moving between pages", () => {
  it("names the tab on the first load and leaves scroll and focus alone", () => {
    const scroll = vi.spyOn(window, "scrollTo");
    renderWithSnapshot(<App />, { path: "/locations-pay" });
    expect(document.title).toBe("Locations & pay · JMIP Market Report");
    expect(scroll).not.toHaveBeenCalled();
    expect(screen.getByRole("main")).not.toHaveFocus();
  });

  it("starts the new page at the top, named, with the focus on its content", async () => {
    const scroll = vi.spyOn(window, "scrollTo");
    renderWithSnapshot(<App />);
    await userEvent.click(nav().getByRole("link", { name: "Roles" }));
    expect(document.title).toBe("Roles · JMIP Market Report");
    expect(scroll).toHaveBeenCalledExactlyOnceWith(0, 0);
    expect(screen.getByRole("main")).toHaveFocus();
    expect(screen.getByRole("main")).toHaveAttribute("tabindex", "-1");
  });

  it("does nothing when only the chosen skill changes", async () => {
    const scroll = vi.spyOn(window, "scrollTo");
    renderWithSnapshot(<App />, { path: "/skills" });
    const choice = screen.getByRole("combobox", { name: "Skill" });
    await userEvent.selectOptions(choice, "SQL");
    expect(choice).toHaveValue("SQL");
    expect(choice).toHaveFocus();
    expect(scroll).not.toHaveBeenCalled();
  });

  it("names an unknown address", () => {
    renderWithSnapshot(<App />, { path: "/labels" });
    expect(document.title).toBe("Page not found · JMIP Market Report");
  });
});

describe("an open tab", () => {
  const green: Snapshot = {
    ...fullSnapshot,
    pipeline: { ...fullSnapshot.pipeline!, status: "green", reasons: [] },
  };
  const hours = (count: number) => new Date(Date.parse(green.built_at) + count * 3_600_000);
  const open = () =>
    render(
      <MemoryRouter>
        <SnapshotProvider snapshot={green}>
          <App />
        </SnapshotProvider>
      </MemoryRouter>,
    );
  const header = () => within(screen.getByRole("banner"));
  const reasons = () => screen.getByRole("list", { name: "Status reasons" });

  it("turns amber when an hourly reading finds the snapshot old", () => {
    vi.useFakeTimers({ now: hours(25.5) });
    open();
    expect(header().getByText("Healthy")).toBeInTheDocument();
    act(() => vi.advanceTimersByTime(3_600_000));
    expect(header().getByText("Needs attention")).toBeInTheDocument();
    expect(reasons()).toHaveTextContent("more than 26 hours old");
  });

  it("turns amber as soon as it is shown again", () => {
    vi.useFakeTimers({ now: hours(1) });
    open();
    vi.setSystemTime(hours(30));
    expect(header().getByText("Healthy")).toBeInTheDocument();
    act(() => void document.dispatchEvent(new Event("visibilitychange")));
    expect(header().getByText("Needs attention")).toBeInTheDocument();
  });

  it("stops reading the clock when closed", () => {
    vi.useFakeTimers({ now: hours(1) });
    open().unmount();
    expect(vi.getTimerCount()).toBe(0);
  });
});
