import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import empty from "../fixtures/empty.json";
import full from "../fixtures/full.json";
import { parseSnapshot, type Snapshot } from "../snapshot";
import { SnapshotProvider } from "../snapshotContext";

export const fullSnapshot: Snapshot = parseSnapshot(full);
export const emptySnapshot: Snapshot = parseSnapshot(empty);

export function renderWithSnapshot(
  element: ReactNode,
  { snapshot = fullSnapshot, path = "/" }: { snapshot?: Snapshot; path?: string } = {},
) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <SnapshotProvider snapshot={snapshot}>{element}</SnapshotProvider>
    </MemoryRouter>,
  );
}
