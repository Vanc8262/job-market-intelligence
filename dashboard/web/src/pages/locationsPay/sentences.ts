/** The answers above each Locations & pay block: plain wording of stored values. */
import { count, money, share } from "../../format";
import type { CountShare, CurrencyPay } from "../../snapshot";

export const ONSITE = "Onsite or not stated";

export function workplaceLabel(label: string): string {
  return label.charAt(0).toUpperCase() + label.slice(1);
}

/** "onsite" is never claimed alone: it includes every posting that names no workplace. */
export function workplaceTitle(rows: CountShare[]): string {
  const onsite = rows.find((row) => row.label === ONSITE);
  if (onsite) {
    return `${share(onsite.share)} of market postings are onsite or do not state a workplace`;
  }
  return rows.length === 0 ? "No workplace type is listed" : "Workplace types of market postings";
}

export function missingPlace(kind: "region" | "city"): string {
  return `No ${kind} recorded`;
}

/** The most common name, passing over postings with no name. */
export function placeTitle(rows: CountShare[], kind: "region" | "city"): string {
  const named = rows.filter((row) => row.label !== "Unknown");
  const first = named[0];
  if (!first) return `No ${kind} is listed`;
  const rank = named[1]?.postings === first.postings ? "among the most common" : "the most common";
  return `${first.label} is ${rank} ${kind} name, on ${share(first.share)} of market postings`;
}

export function payTitle(usd: CurrencyPay | undefined): string {
  if (!usd) return "No posting states pay in US dollars";
  const noun = usd.postings === 1 ? "posting that states" : "postings that state";
  return `The median of ${count(usd.postings)} ${noun} USD pay is ${money(usd.median)} a year`;
}
