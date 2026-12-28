import { share } from "../format";
import "./charts.css";

/** A position on an axis from 0 to `top`, as a CSS percentage. */
export function percent(value: number, top: number): string {
  return `${Math.round((value / top) * 10_000) / 100}%`;
}

export function NoRows({ text = "No rows to show." }: { text?: string }) {
  return <p className="chart-empty">{text}</p>;
}

/** The tick labels under a chart's tracks. Each row's figures are text, so this is drawn only. */
export function Axis({ ticks }: { ticks: number[] }) {
  const top = ticks[ticks.length - 1]!;
  return (
    <div className="chart-row chart-axis" aria-hidden="true">
      <span className="chart-track">
        {ticks.map((tick) => (
          <span key={tick} className="chart-tick" style={{ left: percent(tick, top) }}>
            {share(tick).replace(".0%", "%")}
          </span>
        ))}
      </span>
    </div>
  );
}

/** The hairlines behind one row's track, one per tick. */
export function Grid({ ticks }: { ticks: number[] }) {
  const top = ticks[ticks.length - 1]!;
  return ticks.map((tick) => (
    <span key={tick} className="chart-gridline" style={{ left: percent(tick, top) }} />
  ));
}
