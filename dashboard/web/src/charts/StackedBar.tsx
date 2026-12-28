import { count, share } from "../format";
import type { Cell } from "../components/ShowValues";
import { NoRows, percent } from "./chartParts";
import "./StackedBar.css";

export interface StackPart {
  label: string;
  share: number;
  postings: number;
}

interface DrawnPart {
  label: string;
  share: number;
  /** Null for the remainder, which no export counted. */
  postings: number | null;
  fill: string;
}

const FILLS = ["fill-1", "fill-2", "fill-3", "fill-4", "fill-5"];

/** The parts to draw: the given ones, and "Unknown" when they miss 1 by more than 0.005. */
export function stackedParts(parts: StackPart[]): DrawnPart[] {
  let next = 0;
  const drawn: DrawnPart[] = parts.map((part) => ({
    ...part,
    fill: part.label.toLowerCase() === "unknown" ? "fill-unknown" : FILLS[next++ % FILLS.length]!,
  }));
  const rest = 1 - parts.reduce((sum, part) => sum + part.share, 0);
  if (parts.length > 0 && rest > 0.005 + 1e-9) {
    const named = drawn.some((part) => part.fill === "fill-unknown");
    drawn.push({
      label: named ? "Unknown (remainder)" : "Unknown",
      share: rest,
      postings: null,
      fill: "fill-unknown",
    });
  }
  return drawn;
}

export function stackedValues(parts: StackPart[], caption = "Parts of the whole", name = "Part") {
  return {
    caption,
    columns: [name, "Share", "Postings"],
    rows: stackedParts(parts).map((part): Cell[] => [
      part.label,
      share(part.share),
      part.postings,
    ]),
  };
}

/** One bar split into parts, with a legend that says each share in words. */
export function StackedBar({
  parts,
  label = "Parts of the whole",
}: {
  parts: StackPart[];
  label?: string;
}) {
  if (parts.length === 0) return <NoRows />;
  const drawn = stackedParts(parts);
  // Rounded shares can add to a little over 1; the bar still ends at its own width.
  const whole = Math.max(1, drawn.reduce((sum, part) => sum + part.share, 0));
  return (
    <div className="chart">
      <div className="stack" aria-hidden="true">
        {drawn.map((part, index) => (
          <span
            key={index}
            className={`stack-part ${part.fill}`}
            style={{ width: percent(part.share, whole) }}
          />
        ))}
      </div>
      <ul className="chart-key" aria-label={label}>
        {drawn.map((part, index) => (
          <li key={index} className="chart-swatch-item">
            <span className={`chart-swatch ${part.fill}`} aria-hidden="true" />
            <span>
              {part.label} <span className="num">{share(part.share)}</span>
              {part.postings !== null &&
                ` · ${count(part.postings)} ${part.postings === 1 ? "posting" : "postings"}`}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
