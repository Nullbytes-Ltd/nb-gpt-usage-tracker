import { it, expect } from "vitest";
import { tokens, bucket, sum, group, type Row } from "./stats";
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
it("uses UTC calendar boundaries", () => {
  expect(bucket("2026-03-31", "Monthly", 1)).toBe("2026-02-01");
  expect(bucket("2026-01-04", "Weekly")).toBe("2025-12-29");
});
