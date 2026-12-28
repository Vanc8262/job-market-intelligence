import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { fetchSnapshot, SnapshotError, type Snapshot } from "./snapshot";

const SnapshotContext = createContext<Snapshot | null>(null);

type State =
  | { kind: "loading" }
  | { kind: "ready"; snapshot: Snapshot }
  | { kind: "failed"; message: string };

/**
 * Loads ./snapshot.json and renders its children once it is there.
 * Dev tools and tests pass `snapshot` to skip the request.
 */
export function SnapshotProvider({
  snapshot,
  children,
}: {
  snapshot?: Snapshot;
  children: ReactNode;
}) {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    if (snapshot) return;
    const controller = new AbortController();
    fetchSnapshot(controller.signal).then(
      (loaded) => setState({ kind: "ready", snapshot: loaded }),
      (error: unknown) => {
        if (controller.signal.aborted) return;
        const message =
          error instanceof SnapshotError ? error.message : "snapshot.json could not be loaded.";
        setState({ kind: "failed", message });
      },
    );
    return () => controller.abort();
  }, [snapshot]);

  const value = snapshot ?? (state.kind === "ready" ? state.snapshot : null);
  if (value) return <SnapshotContext value={value}>{children}</SnapshotContext>;
  return (
    <main className="wrap">
      {state.kind === "failed" ? (
        <div role="alert">
          <h1>The market data is not available</h1>
          <p>{state.message}</p>
        </div>
      ) : (
        <p role="status">Loading the market data…</p>
      )}
    </main>
  );
}

export function useSnapshot(): Snapshot {
  const snapshot = useContext(SnapshotContext);
  if (!snapshot) throw new Error("useSnapshot() needs a SnapshotProvider above it.");
  return snapshot;
}
