export type Row = {
  id: string;
  source: string;
  client?: string;
  at: string;
  project: string;
  chat: string | null;
  agent: string;
  execution: string;
  model: string | null;
  quality: string;
  input: number | null;
  output: number | null;
  cached: number | null;
  reasoning: number | null;
  duration_ms: number | null;
  effort: string | null;
  estimate: number | null;
  version: string | null;
};
export function sum(numbers: (number | null)[]) {
  const known = numbers.filter((n) => n !== null);
  return known.length ? known.reduce((a, b) => a + b, 0) : null;
}
export function tokens(rows: Row[], quality = "measured") {
  return sum(
    rows.map((r) =>
      r.quality === quality && r.input !== null && r.output !== null
        ? r.input + r.output
        : null,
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
