import { expect, it } from "vitest";
import { renderToStaticMarkup as render } from "react-dom/server";
import {
  resetCycles,
  rankChats,
  reportingGaps,
  diagnosticExport,
  compatibility,
  pageSlice,
} from "./analysis";
import {
  Forecast,
  Leaders,
  AlertCenter,
  AgentBudgetEditor,
  RelayBudgetGuide,
  DiagnosticsCard,
  RecentTotals,
} from "./Intelligence";
import { type Report, type Row } from "./stats";
import { type Activity } from "./insights";

const sample = {
  source: "Codex",
  window: "Weekly",
  observed: "2026-03-01T10:00:00Z",
  reset: "2026-03-07T10:00:00Z",
  used_percent: 12,
};
const rows: Row[] = [10, 10, 10, 10, 60, 10].map((n, i) => ({
  id: String(i),
  source: "Codex local",
  chat: "one",
  project: "app",
  agent: "worker",
  execution: String(i),
  model: i === 0 ? "codex-auto-review" : "model",
  background: i < 2,
  at: sample.observed,
  estimate: i === 0 ? null : 10,
  input: n,
  output: 0,
  cached: n / 2,
  reasoning: null,
  quality: "measured",
  effort: null,
  context_window: 100,
  version: null,
  duration_ms: null,
}));
const activity: Activity[] = rows.slice(0, 5).map((r) => ({
  id: r.id,
  execution: r.execution,
  chat: r.chat!,
  project: r.project,
  state: "Completed",
  at: r.at,
  background: !!r.background,
  duration_ms: null,
}));

it("consolidates jitter without drifting or merging distinct resets", () => {
  const b = { ...sample, reset: "2026-03-07T10:00:05Z", used_percent: 13 };
  const c = { ...b, reset: "2026-03-07T10:00:06Z" };
  expect(resetCycles([sample, b, c]).map((v) => v[1].length)).toEqual([1, 2]);
  for (const x of [
    { ...b, used_percent: 1 },
    { ...b, source: "Other" },
    { ...b, observed: b.reset },
  ])
    expect(resetCycles([b, x])).toHaveLength(2);
  expect(
    resetCycles([sample, b].map((x) => ({ ...x, window: "Session" }))),
  ).toHaveLength(2);
});
it("ranks partial prices separately and only uses completed measured turns for outliers", () => {
  const [a, b] = rankChats(
    [...rows, { ...rows[1], project: "other", estimate: null }],
    activity,
  );
  expect(a).toMatchObject({
    estimate: 50,
    unpriced: 1,
    turns: 5,
    perTurn: 20,
    total: 110,
    cache: 50,
    review: 10,
    agents: 10,
    spikes: 1,
  });
  expect(b).toMatchObject({
    estimate: null,
    turns: 0,
    perTurn: null,
    spikes: null,
  });
  expect(
    rankChats([{ ...rows[0], quality: "unavailable" }], activity)[0].total,
  ).toBeNull();
  expect(
    render(<Leaders rows={rows} activity={activity} open={() => {}} />),
  ).toContain("Most expensive conversations");
});
it("does not split turns across multiple usage events", () => {
  const r = rankChats([...rows, rows[0]], activity)[0];
  expect(r.turns).toBe(5);
  expect(r.perTurn).toBe(22);
});
it("clamps pagination when filters shrink", () => {
  const items = Array.from({ length: 51 }, (_, i) => i);
  expect(pageSlice(items, 4)).toEqual({ count: 3, page: 2, items: [50] });
  expect(pageSlice([], 1)).toEqual({ count: 1, page: 0, items: [] });
});
const peer: Report = {
  name: "private device",
  device: "secret-label",
  version: "0.7.1",
  updated: sample.observed,
  observed_days: ["2024-02-28", "2024-03-02"],
  received: 3,
  rows: [["event", "session", sample.observed, 400, 200, null]],
};
it("reports gaps from pre-merge days and exports only counts and versions", () => {
  expect(reportingGaps(peer)).toEqual([
    { start: "2024-02-29", end: "2024-03-01", days: 2 },
  ]);
  expect(compatibility()).toBe("Version unknown");
  expect(compatibility("0.5.1")).toBe("Supports Sync v1");
  expect(
    diagnosticExport("0.7.1", [{ ...peer, version: "private" }], 1, 2, 3),
  ).toEqual({
    schema: 1,
    version: "0.7.1",
    duplicates: 1,
    conflicts: 2,
    priceDisagreements: 3,
    peers: [{ version: null, received: 3, emptyDays: 2, hasReport: true }],
  });
  const s = render(
    <DiagnosticsCard
      peers={[peer]}
      version="0.7.1"
      duplicates={1}
      conflicts={0}
      prices={0}
      token="private token"
      sync
    />,
  );
  expect(s).toContain("Simulate second device");
  expect(s).not.toContain("private token");
});
it("renders missing, stale and expired readings without false projections", () => {
  const f = {
    ...sample,
    left: 88,
    pace: null,
    previous: null,
    recent: null,
    weeks: 0,
    daily_target: null,
    confidence: "Stale",
    exhaustion: null,
    samples: 1,
  };
  expect(render(<Forecast value={f} now={sample.observed} />)).toContain(
    "Refresh account",
  );
  expect(render(<Forecast value={f} now={sample.reset} />)).toBe("");
  expect(
    render(<RecentTotals buckets={{ daily: [], weekly: [] }} />),
  ).toContain("No records yet");
});
it("separates equivalent and billed budgets without exposing the bearer", () => {
  const html = render(
    <AlertCenter
      token="sensitive"
      reload={async () => {}}
      watch={{
        rules: {
          actual: [100, 0, 0],
          equivalent: [0, 0, 200],
          low: 0,
          notifications: true,
          spike: 0,
          cooldown: 60,
          acceleration: 0,
        },
        balances: [],
        active: [],
        history: [],
      }}
    />,
  );
  expect(html).toContain("Billed API charges");
  expect(html).toContain("API equivalent");
  expect(html).not.toContain("sensitive");
});

it("offers editable token limits and keeps AWS settings in the owner's console", () => {
  const props = { agents: ["Analyst"], save: () => {}, cancel: () => {} };
  const form = render(
    <AgentBudgetEditor
      {...props}
      budget={{ agent: "Analyst", period: "monthly", tokens: 9000, warn: 65 }}
    />,
  );
  expect(form).toContain('value="9000"');
  expect(form).toContain('value="65"');
  expect(form).toContain('selected="">monthly');
  expect(form).toContain("Save changes");
  expect(form).toContain("Cancel");
  expect(render(<AgentBudgetEditor {...props} />)).toContain(
    "Set a token budget",
  );
  const help = render(<RelayBudgetGuide />);
  expect(help).toContain("AWS Cost Control Panel");
  expect(help).toContain("docs/aws-cost-panel.md");
  expect(help).toContain("MonthlyBudgetUSD");
  expect(help).toContain("AWS Budgets");
  expect(help).not.toContain("<input");
});
