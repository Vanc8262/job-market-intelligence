/** Formatting only: every function takes a stored value and accepts null. */

export const DASH = "—";
const MINUS = "−";
const TIME_ZONE = "America/New_York";

type Maybe<T> = T | null | undefined;

function isNumber(value: Maybe<number>): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

/** en-US digits with a true minus sign (U+2212). */
function digits(value: number, fractionDigits?: number): string {
  const options =
    fractionDigits === undefined
      ? undefined
      : { minimumFractionDigits: fractionDigits, maximumFractionDigits: fractionDigits };
  return value.toLocaleString("en-US", options).replace("-", MINUS);
}

export function count(value: Maybe<number>): string {
  return isNumber(value) ? digits(value) : DASH;
}

/** A 0..1 share with one decimal: 0.212 -> "21.2%". */
export function share(value: Maybe<number>): string {
  return isNumber(value) ? `${digits(value * 100, 1)}%` : DASH;
}

/** A share with a second decimal where one would round a partial share to 0.0% or 100.0%. */
export function fineShare(value: Maybe<number>): string {
  if (!isNumber(value)) return DASH;
  const edge = (value > 0 && value < 0.001) || (value > 0.999 && value < 1);
  return edge ? `${digits(value * 100, 2)}%` : share(value);
}

export function wholePercent(value: Maybe<number>): string {
  return isNumber(value) ? `${digits(value * 100, 0)}%` : DASH;
}

/** The bounds of a credible interval of shares, without the unit: "20.8–21.6". */
export function intervalFigures(value: Maybe<{ low: number; high: number }>): string {
  if (!value || !isNumber(value.low) || !isNumber(value.high)) return DASH;
  return `${digits(value.low * 100, 1)}–${digits(value.high * 100, 1)}`;
}

/** A credible interval of shares: "20.8–21.6%". */
export function interval(value: Maybe<{ low: number; high: number }>): string {
  const figures = intervalFigures(value);
  return figures === DASH ? DASH : `${figures}%`;
}

function withCurrency(value: number, text: string, currency: string): string {
  const sign = value < 0 ? MINUS : "";
  return currency === "USD" ? `${sign}$${text}` : `${sign}${currency} ${text}`;
}

/** "$226,800"; a currency other than USD is named by its code and never converted. */
export function money(value: Maybe<number>, currency = "USD"): string {
  if (!isNumber(value)) return DASH;
  return withCurrency(value, digits(Math.round(Math.abs(value))), currency);
}

/** "$226.8K" or "$1.2M". */
export function moneyCompact(value: Maybe<number>, currency = "USD"): string {
  if (!isNumber(value)) return DASH;
  const size = Math.abs(value);
  if (size < 1000) return money(value, currency);
  // From 999,950 the thousands would round to "1,000.0K".
  const text = size < 999_950 ? `${digits(size / 1000, 1)}K` : `${digits(size / 1_000_000, 1)}M`;
  return withCurrency(value, text, currency);
}

function parse(value: Maybe<string>): Date | null {
  if (!value) return null;
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

const DATE_TIME = new Intl.DateTimeFormat("en-US", {
  timeZone: TIME_ZONE,
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
  hour12: true,
});

/** A moment in New York time with the zone named: "Dec 27, 6:26 AM ET". */
export function dateTime(value: Maybe<string>): string {
  const parsed = parse(value);
  if (!parsed) return DASH;
  const parts = Object.fromEntries(
    DATE_TIME.formatToParts(parsed).map((part) => [part.type, part.value]),
  );
  return `${parts.month} ${parts.day}, ${parts.hour}:${parts.minute} ${parts.dayPeriod} ET`;
}

/** "Dec 27, 2026". A plain date stays that day; a moment is dated in New York. */
export function date(value: Maybe<string>): string {
  const parsed = parse(value);
  if (!parsed) return DASH;
  return parsed.toLocaleDateString("en-US", {
    timeZone: value?.length === 10 ? "UTC" : TIME_ZONE,
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

/** "Sunday, December 27, 2026": the New York day of a moment. */
export function longDate(value: Maybe<string>): string {
  const parsed = parse(value);
  if (!parsed) return DASH;
  return parsed.toLocaleDateString("en-US", {
    timeZone: TIME_ZONE,
    weekday: "long",
    month: "long",
    day: "numeric",
    year: "numeric",
  });
}

/** "Dec 27": the New York day of a moment, or null when unknown. */
export function shortDate(value: Maybe<string>): string | null {
  const parsed = parse(value);
  return parsed
    ? parsed.toLocaleDateString("en-US", { timeZone: TIME_ZONE, month: "short", day: "numeric" })
    : null;
}

/** Minutes from one moment to a later one, or null when either is unknown or they disagree. */
export function minutesBetween(start: Maybe<string>, end: Maybe<string>): number | null {
  const from = parse(start);
  const to = parse(end);
  if (!from || !to || to < from) return null;
  return (to.getTime() - from.getTime()) / 60_000;
}

/** "63 min". */
export function duration(start: Maybe<string>, end: Maybe<string>): string {
  const minutes = minutesBetween(start, end);
  return minutes === null ? DASH : `${digits(Math.round(minutes))} min`;
}

/** Hours from a moment until `now`, or null when the moment is unknown. */
export function ageHours(value: Maybe<string>, now: Date): number | null {
  const parsed = parse(value);
  return parsed ? (now.getTime() - parsed.getTime()) / 3_600_000 : null;
}

/** Whole hours since a moment: "26 hours". */
export function age(value: Maybe<string>, now: Date): string {
  const hours = ageHours(value, now);
  if (hours === null) return DASH;
  const whole = Math.floor(hours);
  return `${digits(whole)} ${whole === 1 ? "hour" : "hours"}`;
}

/**
 * A skill name for a chart row or table. Only a lower-case word of 4+ letters or a lower-case
 * phrase gets a capital: "dbt", "iOS" and "SQL" keep their own spelling.
 */
export function skillLabel(skill: string): string {
  const plain = /^[a-z]{4,}$/.test(skill) || (skill.includes(" ") && skill === skill.toLowerCase());
  return plain ? skill.charAt(0).toUpperCase() + skill.slice(1) : skill;
}

/** A skill category: "programming_languages" -> "Programming languages", "ai" -> "AI". */
export function categoryLabel(category: string): string {
  const words = category.replaceAll("_", " ").replace(/^ai\b/, "AI");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** "data_science" -> "Data science"; the unmatched family is "Not classified". */
export function familyLabel(family: Maybe<string>): string {
  if (!family) return DASH;
  if (family === "other") return "Not classified";
  const words = family.replaceAll("_", " ").replace(/^it\b/, "IT");
  return words.charAt(0).toUpperCase() + words.slice(1);
}
