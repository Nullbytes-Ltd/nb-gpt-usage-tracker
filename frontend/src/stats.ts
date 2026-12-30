export type Row = {
  id: string;
  source: string;
  client?: string;
  context_window?: number | null;
  background?: boolean;
  at: string;
  project: string;
  chat: string | null;
  agent: string;
  execution: string;
  model: string | null;
  quality: string;
  input: number | null;
  reported_total?: number | null;
  output: number | null;
  cached: number | null;
  reasoning: number | null;
  duration_ms: number | null;
  effort: string | null;
  estimate: number | null;
  version: string | null;
  pricing_gap?: string;
};
export type SharedEvent = [
  string,
  string,
  string,
  number,
  number,
  number | null,
];
export type Report = {
  transport?: "Folder" | "Sync";
  counted_elsewhere?: boolean;
  version?: string | null;
  received?: number;
  observed_days?: string[];
  name: string;
  device: string;
  updated: string | null;
  rows: SharedEvent[];
};
export function sessionStats(rows: SharedEvent[]) {
  return {
    input: sum(rows.map((r) => r[3])),
    output: sum(rows.map((r) => r[4])),
    total: sum(rows.map((r) => r[3] + r[4])),
    estimate: sum(rows.map((r) => r[5])),
    unpriced: rows.filter((r) => r[5] === null).length,
  };
}
export function sum(numbers: (number | null)[]) {
  const known = numbers.filter((n) => n !== null);
  return known.length ? known.reduce((a, b) => a + b, 0) : null;
}
export function tokens(rows: Row[], quality = "measured") {
  return sum(
    rows.map((r) =>
      r.quality !== quality
        ? null
        : r.input !== null && r.output !== null
          ? r.input + r.output
          : (r.reported_total ?? null),
    ),
  );
}
export function group<T>(items: T[], key: (item: T) => string) {
  const groups = new Map<string, T[]>();
  for (const item of items) {
    const k = key(item);
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k)!.push(item);
  }
  return [...groups];
}
// Resolve each instant separately so DST transitions use the offset at the event.
const dayFormatters = new Map<string, Intl.DateTimeFormat>();
export function localDay(iso: string, zone?: string) {
  if (zone) {
    if (!dayFormatters.has(zone))
      dayFormatters.set(
        zone,
        new Intl.DateTimeFormat("sv-SE", {
          timeZone: zone,
          year: "numeric",
          month: "2-digit",
          day: "2-digit",
        }),
      );
    return dayFormatters.get(zone)!.format(new Date(iso));
  }
  const d = new Date(iso);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 10);
}
export function bucket(iso: string, period: string, offset = 0) {
  const d = new Date(iso);
  if (period === "Monthly") d.setUTCMonth(d.getUTCMonth() - offset, 1);
  else
    d.setUTCDate(
      d.getUTCDate() -
        (period === "Weekly" ? ((d.getUTCDay() + 6) % 7) + 7 * offset : offset),
    );
  return d.toISOString().slice(0, 10);
}

export function dayStart(day: string, zone?: string) {
  if (!zone) return Date.parse(day + "T00:00:00");
  const center = Date.parse(day);
  let left = center - 86400000,
    right = center + 86400000;
  while (left < right) {
    const mid = Math.floor((left + right) / 2);
    if (localDay(new Date(mid).toISOString(), zone) < day) left = mid + 1;
    else right = mid;
  }
  return left;
}
