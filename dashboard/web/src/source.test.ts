import { describe, expect, it } from "vitest";
import {
  notesWithoutPlace,
  placesIn,
  placesWithoutNotes,
  usedLimitPlaces,
} from "./testing/limitPlaces";
import { fullSnapshot } from "./testing/render";

const COMPONENTS = import.meta.glob<string>("./**/*.tsx", {
  query: "?raw",
  import: "default",
  eager: true,
});

describe("limits places", () => {
  it("every place used in the source has notes in the full fixture", () => {
    expect(placesWithoutNotes(usedLimitPlaces(), fullSnapshot.limits)).toEqual([]);
  });

  it("every note in the snapshot is shown by some page", () => {
    expect(notesWithoutPlace(usedLimitPlaces(), fullSnapshot.limits)).toEqual([]);
  });

  it("finds literal places and compares them both ways", () => {
    const used = placesIn('<Limits place="a.b" /> <Block place="c" /> <Limits place={place} />');
    expect(used).toEqual(["a.b", "c"]);
    expect(placesWithoutNotes(used, { "a.b": ["note"] })).toEqual(["c"]);
    expect(notesWithoutPlace(used, { "a.b": ["note"], d: ["note"] })).toEqual(["d"]);
  });
});

describe("source rules", () => {
  it("keeps colours in theme.css", () => {
    const offenders = Object.entries(COMPONENTS)
      .filter(([, source]) => /#[0-9a-fA-F]{3,8}\b|\b(rgb|hsl)a?\(/.test(source))
      .map(([file]) => file);
    expect(offenders).toEqual([]);
  });

});
