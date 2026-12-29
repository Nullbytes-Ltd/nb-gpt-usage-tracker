import { group, sum, tokens, type Row } from "./stats";
export type Activity = {
  id: string;
  chat: string;
  execution: string;
  project: string;
  state: "Started" | "Completed" | "Aborted" | "Compaction";
  at: string;
  duration_ms: number | null;
  background: boolean;
};
export type WindowSample = {
  source: string;
  window: string;
  observed: string;
  reset: string;
  used_percent: number;
};
export function mergeRows<T>(
  existing: T[],
  incoming: T[],
  key: (r: T) => string,
) {
  if (!incoming.length) return existing;
  const result = new Map(existing.map((v) => [key(v), v]));
  for (const r of incoming) result.set(key(r), r);
  return [...result.values()];
}
export function timeLeft(reset: string, now: number) {
  const n = Math.ceil((Date.parse(reset) - now) / 1000);
  if (!(n > 0)) return "Awaiting refresh";
  return [
    Math.floor(n / 86400),
    Math.floor(n / 3600) % 24,
    Math.floor(n / 60) % 60,
    n % 60,
  ]
    .map((x, i) => x + ["d", "h", "m", "s"][i])
    .slice(n >= 86400 ? 0 : n >= 3600 ? 1 : n >= 60 ? 2 : 3)
    .join(" ");
}
export function category(r: Row) {
  if (r.model === "codex-auto-review" || r.agent === "Codex review")
    return "Automatic review";
  if (r.background) return "Subagent";
  return r.source === "Codex local" && r.background === false
    ? "Main Codex"
    : "Other / unknown";
}
export function pressure(r: Row) {
  return r.input !== null && r.context_window && r.context_window > 0
    ? (100 * r.input) / r.context_window
    : null;
}
export function pricingGaps(rows: Row[]) {
  return group(
    rows.filter((r) => r.estimate === null),
    (r) =>
      JSON.stringify([
        r.model ?? "Unknown",
        r.pricing_gap || "No stored estimate",
      ]),
  )
    .map(([, items]) => ({
      model: items[0].model ?? "Unknown",
      reason: items[0].pricing_gap || "No stored estimate",
      rows: items,
      measured: tokens(items),
    }))
    .sort((a, b) => b.rows.length - a.rows.length);
}

export function coverage(rows: Row[]) {
  const complete = rows.filter(
    (r) =>
      r.quality === "measured" &&
      ((r.input !== null && r.output !== null) || r.reported_total != null),
  );
  const priced = complete.filter((r) => r.estimate !== null);
  return {
    measured: complete.length,
    priced: priced.length,
    total: tokens(complete),
    pricedTokens: tokens(priced) ?? 0,
    unpriced: tokens(complete.filter((r) => r.estimate === null)),
    contexts: complete.filter((r) => pressure(r) !== null).length,
  };
}
export function elapsed(ms: number | null) {
  if (ms === null) return "—";
  if (ms < 1000) return ms + " ms";
  const secs = Math.floor(ms / 1000);
  return [Math.floor(secs / 3600), Math.floor(secs / 60) % 60, secs % 60]
    .map((x, i) => x + ["h", "m", "s"][i])
    .filter((_, i) => secs >= 3600 || (i > 0 && secs >= 60) || i === 2)
    .join(" ");
}
export function sessionTimes(items: Activity[], from: number, to: number) {
  const starts = new Map(
    items
      .filter((a) => a.state === "Started")
      .map((a) => [a.execution, Date.parse(a.at)]),
  );
  const spans: [number, number][] = [];
  let estimated = false;
  const endTimes: number[] = [];
  const startTimes: number[] = [];
  for (const a of items) {
    if (a.state === "Compaction") continue;
    const end = Date.parse(a.at);
    if (a.state === "Started") {
      startTimes.push(end);
      continue;
    }
    endTimes.push(end);
    const start =
      a.duration_ms !== null ? end - a.duration_ms : starts.get(a.execution);
    if (start === undefined || start > end || start > to || end < from)
      continue;
    if (a.duration_ms === null) estimated = true;
    startTimes.push(start);
    spans.push([Math.max(start, from), Math.min(end, to)]);
  }
  let active = 0,
    until = -Infinity;
  for (const [a, b] of spans.sort((x, y) => x[0] - y[0])) {
    active += Math.max(0, b - Math.max(a, until));
    until = Math.max(b, until);
  }
  const first = Math.max(from, Math.min(...startTimes)),
    last = Math.min(to, Math.max(...endTimes));
  return {
    span: last >= first ? last - first : null,
    active: spans.length ? active : null,
    estimated,
    timed: spans.length,
  };
}
export function sessions(
  rows: Row[],
  activity: Activity[],
  from: number,
  to: number,
) {
  const key = (a: { project: string; chat: string | null }) =>
    JSON.stringify([a.project, a.chat]);
  const logs = new Map(group(activity, key));
  const byChat = new Map(
    group(
      rows.filter((r) => r.chat && r.source === "Codex local"),
      key,
    ),
  );
  for (const [k, items] of logs)
    if (
      !byChat.has(k) &&
      items.some((a) => Date.parse(a.at) >= from && Date.parse(a.at) <= to)
    )
      byChat.set(k, []);
  return [...byChat].map(([k, rs]) => {
    const all = logs.get(k) ?? [];
    const entries = all.filter(
      (a) => Date.parse(a.at) >= from && Date.parse(a.at) <= to,
    );
    const context = rs.map(pressure).filter((v): v is number => v !== null);
    return {
      id: k,
      chat: rs[0]?.chat ?? all[0].chat,
      project: (rs[0] ?? all[0]).project,
      ...sessionTimes(all, from, to),
      rows: rs,
      entries,
      peak: context.length ? Math.max(...context) : null,
      compactions: entries.filter((a) => a.state === "Compaction").length,
      amount: sum(rs.map((r) => r.estimate)),
      tokens: tokens(rs),
    };
  });
}
