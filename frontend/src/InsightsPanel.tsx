import { useEffect, useState } from "react";
import { Activity as Pulse, Clock3, Layers, ScanLine } from "lucide-react";
import {
  type Activity,
  type WindowSample,
  coverage,
  sessions,
  timeLeft,
  elapsed,
  category,
  pressure,
} from "./insights";
import { dayStart, group, tokens, sum, type Row } from "./stats";
const num = (n: number | null) =>
  n === null ? "—" : n.toLocaleString("en-US");
const percent = (n: number | null) =>
  n === null
    ? "—"
    : n.toLocaleString("en-US", { maximumFractionDigits: 1 }) + "%";
const money = (n: number | null) =>
  n === null
    ? "—"
    : "$" +
      (n / 1e9).toLocaleString("en-US", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 9,
      });
const stamp = (s: string) =>
  new Date(s).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
export function Countdown({ reset, now }: { reset: string; now: string }) {
  const [clock, setClock] = useState(Date.parse(now));
  useEffect(() => {
    const start = Date.now();
    const tick = () => setClock(Date.parse(now) + Date.now() - start);
    tick();
    const timer = setInterval(tick, 1000);
    return () => clearInterval(timer);
  }, [now]);
  const left = timeLeft(reset, clock);
  return (
    <span title={stamp(reset)}>
      {left === "Awaiting refresh" ? left : "Resets in " + left}
    </span>
  );
}
function Limits({
  profile,
  history,
  limits,
  now,
}: {
  profile?: string;
  history: WindowSample[];
  limits: WindowSample[];
  now: string;
}) {
  const [selected, select] = useState("");
  const key = (a: WindowSample) => JSON.stringify([a.source, a.window]);
  const groups = group(
    [...history].sort(
      (a, b) => Date.parse(a.observed) - Date.parse(b.observed),
    ),
    key,
  );
  const samples =
    (groups.find(([k]) => k === selected) ??
      groups.find(
        ([, g]) =>
          g[0].window === "Weekly" &&
          g[0].source ===
            (profile ? "Codex account · " + profile : "Codex account"),
      ) ??
      groups.find(([, g]) => g[0].window === "Weekly") ??
      groups[0])?.[1] ?? [];
  const cycles = group(samples, (a) => String(Date.parse(a.reset))).reverse();
  const [chosen, setCycle] = useState("");
  const series = (cycles.find(([k]) => k === chosen) ?? cycles[0])?.[1] ?? [];
  const visible = series.filter(
    (s, i) =>
      i === 0 ||
      i === series.length - 1 ||
      s.used_percent !== series[i - 1].used_percent,
  );
  const first = Date.parse(series[0]?.observed),
    last = Date.parse(series[series.length - 1]?.observed);
  const points = visible.map((s) => [
    last === first
      ? 0
      : (1000 * (Date.parse(s.observed) - first)) / (last - first),
    100 - s.used_percent,
  ]);
  const current = limits.filter(
    (l) =>
      Date.parse(l.observed) <= Date.parse(now) &&
      Date.parse(l.reset) > Date.parse(now),
  );
  return (
    <section className="tc-insight">
      <h2>Allowance history</h2>
      <p>
        Account windows use the provider’s reset time across all projects. The
        chart shows observed usage percentages.
      </p>
      <div className="tc-windows">
        {current.map((l) => (
          <div key={key(l)}>
            <small>
              {l.source} · {l.window}
            </small>
            <strong>{percent(100 - l.used_percent)} left</strong>
            <progress max={100} value={100 - l.used_percent} />
            <Countdown reset={l.reset} now={now} />
          </div>
        ))}
      </div>
      {!current.length && (
        <p>
          No current allowance. Enable account usage or wait for a new limit
          observation.
        </p>
      )}
      {series.length > 0 ? (
        <>
          <div className="tc-options">
            <select
              aria-label="Allowance source"
              value={key(samples[0])}
              onChange={(e) => {
                select(e.target.value);
                setCycle("");
              }}
            >
              {groups.map(([k, a]) => (
                <option key={k} value={k}>
                  {a[0].source} · {a[0].window}
                </option>
              ))}
            </select>
            <select
              aria-label="Reset cycle"
              value={String(Date.parse(series[0].reset))}
              onChange={(e) => setCycle(e.target.value)}
            >
              {cycles.map(([k, a]) => (
                <option key={k} value={k}>
                  Reset · {new Date(a[0].reset).toLocaleString()}
                </option>
              ))}
            </select>
          </div>
          <div className="tc-plot">
            <svg
              viewBox="-4 -4 1008 108"
              preserveAspectRatio="none"
              role="img"
              aria-label="Observed percentage used from zero to one hundred"
            >
              {[0, 25, 50, 75, 100].map((y) => (
                <path
                  key={y}
                  d={"M0 " + y + " H1000"}
                  stroke="#dce1f0"
                  strokeDasharray="4 5"
                />
              ))}
              <path
                d={
                  "M" +
                  points
                    .map(([x, y]) => x + " " + y)
                    .map((v, i) => (i ? "H" + v.replace(" ", " V") : v))
                    .join(" ")
                }
                stroke="#6854e8"
                fill="none"
                strokeWidth="2.5"
                vectorEffect="non-scaling-stroke"
              />
              {points.map(([x, y], i) => (
                <circle key={i} cx={x} cy={y} r={2.2} fill="#6249dd">
                  <title>
                    {stamp(visible[i].observed)} ·{" "}
                    {percent(visible[i].used_percent)} used
                  </title>
                </circle>
              ))}
            </svg>
          </div>
          <div className="line">
            <small>
              {stamp(series[0].observed)} · {percent(series[0].used_percent)}
            </small>
            <small>
              {stamp(series[series.length - 1].observed)} ·{" "}
              {percent(series[series.length - 1].used_percent)}
            </small>
          </div>
          <details>
            <summary>{num(series.length)} observations · view readings</summary>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Observed · local</th>
                    <th>Used</th>
                    <th>Left</th>
                  </tr>
                </thead>
                <tbody>
                  {[...series].reverse().map((s) => (
                    <tr key={s.observed}>
                      <td>{stamp(s.observed)}</td>
                      <td>{percent(s.used_percent)}</td>
                      <td>{percent(100 - s.used_percent)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      ) : (
        <p>
          History starts with the first recorded observation. Earlier values are
          unavailable.
        </p>
      )}
    </section>
  );
}

type Props = {
  rows: Row[];
  activity: Activity[];
  profile?: string;
  history: WindowSample[];
  limits: WindowSample[];
  now: string;
  start: string;
  zone?: string;
  diagnostics?: { skipped: number; malformed: number };
};
export function InsightsPanel({
  rows,
  activity,
  history,
  limits,
  now,
  start,
  zone,
  profile,
  diagnostics,
}: Props) {
  const [focus, setFocus] = useState("");
  const from = dayStart(start, zone);
  const list = sessions(rows, activity, from, Date.parse(now)).sort(
    (a, b) => (b.tokens ?? 0) - (a.tokens ?? 0),
  );
  const chosen = list.find((s) => s.id === focus);
  const c = coverage(rows);
  const types = group(rows, category);
  const reviews = rows.filter(
    (r) => category(r) === "Automatic review" || category(r) === "Subagent",
  );
  const compactions = activity.filter(
    (a) =>
      a.state === "Compaction" &&
      Date.parse(a.at) >= from &&
      Date.parse(a.at) <= Date.parse(now),
  );
  return (
    <div className="tc-insight">
      <div className="metrics">
        <section>
          <div className="line">
            Measured records
            <ScanLine size={18} />
          </div>
          <strong>
            {num(c.measured)} / {num(rows.length)}
          </strong>
          <small>Complete totals, including reported totals</small>
        </section>
        <section>
          <div className="line">
            Priced tokens
            <Layers size={18} />
          </div>
          <strong>
            {percent(c.total ? (100 * c.pricedTokens) / c.total : null)}
          </strong>
          <small>
            {num(c.priced)} of {num(c.measured)} measured records priced
          </small>
        </section>
        <section>
          <div className="line">
            Review &amp; subagent
            <Pulse size={18} />
          </div>
          <strong>{num(tokens(reviews))}</strong>
          <small>Measured tokens · counted once</small>
        </section>
        <section>
          <div className="line">
            Compactions
            <Clock3 size={18} />
          </div>
          <strong>{compactions.length || "—"}</strong>
          <small>Explicit log events</small>
        </section>
      </div>
      <Limits profile={profile} history={history} limits={limits} now={now} />
      <section>
        <h2>Activity breakdown</h2>
        <p>
          Automatic reviews take priority over subagent labels. Unpriced
          activity stays in token totals. Estimates cover priced records only.
        </p>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {[
                  "Activity",
                  "Records",
                  "Measured tokens",
                  "Unpriced tokens",
                  "API equivalent (est.)",
                ].map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {types.map(([type, a]) => (
                <tr key={type}>
                  <td>{type}</td>
                  <td>{num(a.length)}</td>
                  <td>{num(tokens(a))}</td>
                  <td>
                    {num(
                      coverage(a).unpriced ?? (tokens(a) === null ? null : 0),
                    )}
                  </td>
                  <td>{money(sum(a.map((r) => r.estimate)))}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p>
          Context size available on {num(c.contexts)} of {num(c.measured)}{" "}
          measured records.{" "}
          {diagnostics && (
            <>
              Across all tracked logs, {num(diagnostics.skipped)} ambiguous
              token changes and {num(diagnostics.malformed)} invalid records
              were skipped.
            </>
          )}
        </p>
      </section>
      <section>
        <h2>Codex session timing and context</h2>
        <p>
          Select a session to inspect its turns. Span includes idle gaps. Active
          time merges overlapping turn intervals within the selected dates and
          can include tool waits. A tilde marks timing inferred from paired
          timestamps.
        </p>
        {!list.length ? (
          <p>No local Codex sessions in this range.</p>
        ) : (
          <>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    {[
                      "Session",
                      "Project",
                      "Span",
                      "Active",
                      "Timed turns",
                      "Peak context (est.)",
                      "Compactions",
                      "Tokens",
                      "API equiv. (est.)",
                    ].map((h) => (
                      <th key={h}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {list.map((s) => (
                    <tr key={s.id}>
                      <td>
                        <button
                          className="link"
                          aria-pressed={chosen === s}
                          onClick={() => setFocus(s.id)}
                        >
                          {s.chat}
                        </button>
                      </td>
                      <td>{s.project}</td>
                      <td>{elapsed(s.span)}</td>
                      <td>
                        {s.estimated ? "~" : ""}
                        {elapsed(s.active)}
                      </td>
                      <td>{s.timed || "—"}</td>
                      <td>{percent(s.peak)}</td>
                      <td>{s.compactions || "—"}</td>
                      <td>{num(s.tokens)}</td>
                      <td>{money(s.amount)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p>
              Context estimates divide a single request’s input by the reported
              window. Only explicit compactions are counted. A dash means no
              observation.
            </p>
          </>
        )}
        {chosen && (
          <>
            <h3>Timeline · {chosen.chat}</h3>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Local time</th>
                    <th>Event</th>
                    <th>Turn</th>
                    <th>Duration</th>
                    <th>Input / window</th>
                    <th>Context (est.)</th>
                  </tr>
                </thead>
                <tbody>
                  {[
                    ...chosen.entries.map((a) => ({
                      at: a.at,
                      state: a.state,
                      execution: a.execution,
                      duration: a.duration_ms,
                      context: null,
                      ratio: null,
                    })),
                    ...chosen.rows.map((r) => ({
                      at: r.at,
                      state: category(r),
                      execution: r.execution,
                      duration: r.duration_ms,
                      context:
                        num(r.input) + " / " + num(r.context_window ?? null),
                      ratio: pressure(r),
                    })),
                  ]
                    .sort((a, b) => Date.parse(b.at) - Date.parse(a.at))
                    .map((r, i) => (
                      <tr key={i}>
                        <td>{stamp(r.at)}</td>
                        <td>{r.state}</td>
                        <td>{r.execution || "—"}</td>
                        <td>{elapsed(r.duration)}</td>
                        <td>{r.context ?? "—"}</td>
                        <td>{percent(r.ratio)}</td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
