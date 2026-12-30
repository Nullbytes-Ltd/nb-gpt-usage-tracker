import { group, sum, tokens, type Row, type Report } from "./stats";
import {
  category,
  pressure,
  type WindowSample,
  type Activity,
} from "./insights";

// Match the forecast's five-second anchored tolerance. Do not edit the evidence.
export function resetCycles(samples: WindowSample[]) {
  const cycles: [string, WindowSample[]][] = [];
  for (const s of samples) {
    const cur = cycles.at(-1)?.[1],
      prev = cur?.at(-1);
    if (
      !cur ||
      !prev ||
      prev.source !== s.source ||
      prev.window !== s.window ||
      Math.abs(Date.parse(s.reset) - Date.parse(cur[0].reset)) >
        (s.window === "Weekly" ? 5000 : 0) ||
      Date.parse(s.observed) >= Date.parse(prev.reset) ||
      s.used_percent < prev.used_percent
    ) {
      cycles.push([s.observed, [s]]);
    } else cur.push(s);
  }
  return cycles.reverse();
}
export function rankChats(rows: Row[], activity: Activity[]) {
  const key = (a: { project: string; chat: string | null }) =>
    JSON.stringify([a.project, a.chat]);
  const ends = new Set(
    activity
      .filter((a) => a.state === "Completed")
      .map((a) => JSON.stringify([key(a), a.execution])),
  );
  return group(
    rows.filter((x) => x.chat),
    key,
  )
    .map(([k, a]) => {
      const measured = a.filter(
        (r) => r.quality === "measured" && tokens([r]) !== null,
      );
      const known = measured.filter(
        (r) => r.input !== null && r.cached !== null,
      );
      const input = sum(known.map((r) => r.input)),
        cached = sum(known.map((r) => r.cached));
      const history = measured
        .filter((r) => pressure(r) !== null)
        .sort((a, b) => Date.parse(a.at) - Date.parse(b.at))
        .map((r) => pressure(r)!);
      const turns = group(measured, (r) =>
        JSON.stringify([r.source, r.execution]),
      )
        .filter(
          ([, t]) =>
            t[0].source === "Codex local" &&
            ends.has(JSON.stringify([k, t[0].execution])),
        )
        .map(([, t]) => tokens(t)!)
        .sort((a, b) => a - b);
      const half = Math.floor(turns.length / 2);
      const median = turns.length
        ? (turns[half] + turns[Math.floor((turns.length - 1) / 2)]) / 2
        : null;
      return {
        key: k,
        chat: a[0].chat!,
        project: a[0].project,
        rows: a,
        estimate: sum(a.map((r) => r.estimate)),
        unpriced: a.filter((r) => r.estimate === null).length,
        total: tokens(measured),
        turns: turns.length,
        perTurn: turns.length ? sum(turns)! / turns.length : null,
        cache: input && cached !== null ? (100 * cached) / input : null,
        history,
        spikes:
          turns.length >= 5 && median !== null
            ? turns.filter((n) => n > median * 3).length
            : null,
        review: tokens(
          measured.filter((r) => category(r) === "Automatic review"),
        ),
        agents: tokens(measured.filter((r) => category(r) === "Subagent")),
      };
    })
    .sort(
      (a, b) =>
        (b.estimate ?? -1) - (a.estimate ?? -1) ||
        (b.total ?? -1) - (a.total ?? -1),
    );
}

export function reportingGaps(p: Report) {
  const days =
    p.observed_days ??
    Array.from(new Set(p.rows.map((r) => r[2].slice(0, 10)))).sort();
  const gaps: { start: string; end: string; days: number }[] = [];
  for (let i = 1; i < days.length; i++) {
    const first = Date.parse(days[i - 1]),
      last = Date.parse(days[i]),
      n = (last - first) / 86400000 - 1;
    if (n >= 1)
      gaps.push({
        start: new Date(first + 86400000).toISOString().slice(0, 10),
        end: new Date(last - 86400000).toISOString().slice(0, 10),
        days: n,
      });
  }
  return gaps;
}
export function compatibility(version?: string | null) {
  if (!version || !/^\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(version))
    return "Version unknown";
  const [major, minor] = version.split(".").map(Number);
  return major !== 0
    ? "Check compatibility"
    : minor < 5
      ? "Folder only · update needed"
      : minor > 6
        ? "Newer version · check updates"
        : "Supports Sync v1";
}
export function diagnosticExport(
  version: string,
  peers: Report[],
  duplicates: number,
  conflicts: number,
  prices: number,
) {
  return {
    schema: 1,
    version: /^\d+\.\d+\.\d+$/.test(version) ? version : null,
    duplicates,
    conflicts,
    priceDisagreements: prices,
    peers: peers.map((p) => ({
      version:
        compatibility(p.version) === "Version unknown" ? null : p.version,
      received: p.received ?? p.rows.length,
      emptyDays: reportingGaps(p).reduce((n, g) => n + g.days, 0),
      hasReport: !!p.updated,
    })),
  };
}
export function pageSlice<T>(rows: T[], index: number, size = 25) {
  const count = Math.max(1, Math.ceil(rows.length / size)),
    page = Math.min(Math.max(0, index), count - 1);
  return { count, page, items: rows.slice(page * size, (page + 1) * size) };
}
