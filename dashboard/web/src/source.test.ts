import { describe, expect, it } from "vitest";
import {
  notesWithoutPlace,
  placesIn,
  placesWithoutNotes,
  usedLimitPlaces,
} from "./testing/limitPlaces";
import { fullSnapshot } from "./testing/render";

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
