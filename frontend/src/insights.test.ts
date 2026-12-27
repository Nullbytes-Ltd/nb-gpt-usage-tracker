import { it, expect } from "vitest";
import {
  coverage,
  pressure,
  category,
  elapsed,
  sessionTimes,
  timeLeft,
  mergeRows,
  sessions,
  type Activity,
} from "./insights";
import { type Row } from "./stats";
const at = (s: number) => new Date(s * 1000).toISOString();
const terminal = (
  s: number,
  duration_ms: number | null,
  execution = "t",
): Activity => ({
  at: at(s),
  id: String(s),
  duration_ms,
  execution,
  project: "p",
  chat: "c",
  background: false,
  state: "Completed",
});
const event = {
  source: "Codex local",
  input: 9,
  output: 1,
  context_window: 20,
  quality: "measured",
  estimate: 0,
  chat: "c",
  project: "p",
  background: true,
  at: at(10),
} as Row;
it("counts overlapping turn time once and clips the period", () => {
  const a = [
    terminal(20, 15000),
    terminal(25, 10000, "b"),
    terminal(38, 3000, "c"),
  ];
  expect(sessionTimes(a, 10000, 40000)).toEqual({
    span: 28000,
    active: 18000,
    estimated: false,
    timed: 3,
  });
  expect(elapsed(18000)).toBe("18s");
  expect(sessionTimes([terminal(10, null)], 0, 15000).active).toBeNull();
  expect(
    sessionTimes(
      [{ ...terminal(2, null), state: "Started" }, terminal(5, null)],
      0,
      15000,
    ),
  ).toMatchObject({ active: 3000, estimated: true });
});
it("separates reviews from subagents, compaction from context pressure and missing pricing from zero", () => {
  const review = { ...event, model: "codex-auto-review", estimate: null };
  expect(category(review)).toBe("Automatic review");
  expect(category(event)).toBe("Subagent");
  expect(pressure(event)).toBe(45);
  expect(pressure({ ...event, context_window: null })).toBeNull();
  expect(coverage([event, review])).toMatchObject({
    total: 20,
    pricedTokens: 10,
    unpriced: 10,
    priced: 1,
    measured: 2,
  });
  expect(
    sessions(
      [event],
      [{ ...terminal(12, null), state: "Compaction" }],
      0,
      20000,
    )[0],
  ).toMatchObject({ peak: 45, compactions: 1, timed: 0, amount: 0 });
});
it("merges corrections, leaves missing observations unknown, expires counts at reset", () => {
  const original = [terminal(4, null)];
  expect(mergeRows(original, [terminal(4, 20)], (a) => a.id)).toEqual([
    terminal(4, 20),
  ]);
  expect(mergeRows(original, [], (a) => a.id)).toBe(original);
  expect(timeLeft(at(90061), 0)).toBe("1d 1h 1m 1s");
  expect(timeLeft(at(5), 4999)).toBe("1s");
  expect(timeLeft(at(5), 5000)).toBe("Awaiting refresh");
  expect(coverage([]).total).toBeNull();
});
