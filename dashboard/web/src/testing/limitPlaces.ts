/**
 * The limits places the site's source uses, for the tests that hold them against the
 * snapshot's notes. A place must be written as a literal: place="skills.top".
 */
const SOURCES = import.meta.glob<string>(["../**/*.tsx", "!../**/*.test.tsx"], {
  query: "?raw",
  import: "default",
  eager: true,
});

export function placesIn(source: string): string[] {
  return Array.from(source.matchAll(/\bplace="([^"]+)"/g), (match) => match[1]!);
}

export function usedLimitPlaces(): string[] {
  return [...new Set(Object.values(SOURCES).flatMap(placesIn))].sort();
}

/** Places used on a page that have no note. */
export function placesWithoutNotes(used: string[], limits: Record<string, string[]>): string[] {
  return used.filter((place) => !limits[place]?.length);
}

/** Notes that no page shows; the last page task asserts this is empty. */
export function notesWithoutPlace(used: string[], limits: Record<string, string[]>): string[] {
  return Object.keys(limits).filter((place) => !used.includes(place));
}
