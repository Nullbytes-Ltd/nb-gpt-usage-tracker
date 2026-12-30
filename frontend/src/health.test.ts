import { it, expect } from "vitest";
import { backupStatus, relayStatus, syncTotals } from "./health";
import { pricingGaps } from "./insights";
import { type Row } from "./stats";
const ok = {
  state: "Linked",
  contact: new Date(1000).toISOString(),
  error: null,
  pending: 0,
};
it("separates overdue polls, backlog and relay errors from device approval", () => {
  expect(relayStatus(ok, 2000)).toBe("Relay reachable");
  expect(relayStatus({ ...ok, waiting: 10 }, 2000)).toBe("Syncing");
  expect(relayStatus(ok, 92000)).toBe("Check overdue");
  expect(relayStatus({ ...ok, error: "Offline" }, 2000)).toBe(
    "Check connection",
  );
  expect(
    syncTotals(
      [ok, { ...ok, pending: 3, error: "Offline" }, { ...ok, state: "Verify" }],
      2000,
    ),
  ).toEqual({ linked: 2, pending: 3, issues: 1 });
});
it("does not price missing records or count unknown tokens as measured", () => {
  const event = {
    model: "codex-auto-review",
    quality: "measured",
    input: 10,
    output: 1,
    estimate: null,
    pricing_gap: "Unpriced review",
  } as Row;
  const gaps = pricingGaps([
    event,
    { ...event, quality: "estimated" },
    { ...event, estimate: 0 },
  ]);
  expect(gaps).toHaveLength(1);
  expect(gaps[0].measured).toBe(11);
  expect(gaps[0].rows).toHaveLength(2);
  expect(gaps[0].reason).toBe("Unpriced review");
});

it("distinguishes planned pauses, outages and folder availability", () => {
  const paused = { ...ok, paused_until: 100 };
  const down = { ...ok, retry_at: 20, error: "Offline" };
  const folder = {
    checked: null,
    success: null,
    state: "Sharing on",
    reports: 1,
  };
  expect(relayStatus(paused, 1000)).toBe("Monthly budget reached");
  expect(relayStatus(paused, 100000)).toBe("Check overdue");
  expect(syncTotals([paused], 99000).issues).toBe(0);
  expect(relayStatus(down, 1000)).toBe("Relay unavailable");
  expect(backupStatus([ok], folder, 1000)).toBe("Encrypted backup on");
  expect(backupStatus([paused], folder, 1000)).toBe("Sharing through folder");
  expect(backupStatus([down], { ...folder, reports: 0 }, 1000)).toBe(
    "Waiting for a shared report",
  );
  expect(
    backupStatus([down], { ...folder, state: "Folder offline" }, 1000),
  ).toBe("Folder offline");
});
