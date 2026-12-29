import { sessionStats } from "./stats";
import { it, expect } from "vitest";
import {
  dayStart,
  localDay,
  tokens,
  bucket,
  sum,
  group,
  type Row,
} from "./stats";
it("sums shared session usage while preserving missing costs", () => {
  const a = sessionStats([
    ["1", "s", "2026", 4, 2, null],
    ["2", "s", "2026", 5, 0, 9],
  ]);
  expect(a).toEqual({
    input: 9,
    output: 2,
    total: 11,
    estimate: 9,
    unpriced: 1,
  });
  expect(sessionStats([]).total).toBeNull();
  expect(sessionStats([["1", "s", "2026", 4, 2, null]]).estimate).toBeNull();
});
it("preserves unknowns and subsets", () => {
  const rows = [
    { input: 3, output: 2, cached: 1, reasoning: 1, quality: "measured" },
    { input: 2, output: 1, quality: "estimated" },
  ] as Row[];
  expect(tokens(rows)).toBe(5);
  expect(tokens(rows, "estimated")).toBe(3);
  expect(sum([null])).toBeNull();
  expect(sum([0, null])).toBe(0);
  expect(group(rows, (r) => r.quality)).toHaveLength(2);
});
it("rolls activity over at local midnight without changing billing dates", () => {
  const midnight = new Date(2026, 11, 27);
  expect(localDay(midnight.toISOString())).toBe("2026-12-27");
  expect(localDay(new Date(midnight.getTime() - 1).toISOString())).toBe(
    "2026-12-26",
  );
  expect(bucket(localDay(new Date(2027, 0, 1).toISOString()), "Weekly")).toBe(
    "2026-12-28",
  );
});
it("uses UTC calendar boundaries", () => {
  expect(bucket("2026-03-31", "Monthly", 1)).toBe("2026-02-01");
  expect(bucket("2026-01-04", "Weekly")).toBe("2025-12-29");
});

it("uses the chosen reporting timezone through DST", () => {
  expect(localDay("2026-01-01T01:00Z", "America/New_York")).toBe("2025-12-31");
  const start = dayStart("2026-03-08", "America/New_York");
  expect(dayStart("2026-03-09", "America/New_York") - start).toBe(23 * 3600000);
  expect(
    tokens([
      {
        input: null,
        output: null,
        reported_total: 77,
        quality: "measured",
      } as Row,
    ]),
  ).toBe(77);
});
