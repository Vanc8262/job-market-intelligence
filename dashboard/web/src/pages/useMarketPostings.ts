import { useSnapshot } from "../snapshotContext";

/** The stored market denominator, from whichever section has it; null when none does. */
export function useMarketPostings(): number | null {
  const { overview, skills } = useSnapshot();
  return overview?.market_postings ?? skills?.market_postings ?? null;
}
