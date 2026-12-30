import {
  Forecast,
  Leaders,
  AlertCenter,
  DiagnosticsCard,
  RecentTotals,
  type Projection,
  type Watch,
  type Rollup,
} from "./Intelligence";
import { pageSlice } from "./analysis";
import { useState, useEffect, useRef, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import {
  Cat,
  Globe,
  ChartNoAxesCombined,
  LayoutDashboard,
  MessagesSquare,
  Workflow,
  Boxes,
  Wallet,
  Bell,
  Database,
  ArrowRight,
  RefreshCw,
  Coins,
  Layers,
  Timer,
  CalendarDays,
  ChevronRight,
  X,
  FlaskConical,
  Search,
} from "lucide-react";
import "@fontsource-variable/inter/index.css";
import "./style.css";
import { localDay, bucket, group, sum, tokens, type Row } from "./stats";

import { backupStatus, type FolderHealth } from "./health";
import { sessionStats, type Report, type SharedEvent } from "./stats";

import {
  SyncPanel,
  Quality,
  type SyncStatus,
  type Conflict,
  type Diagnostics,
} from "./SyncPanel";
import { InsightsPanel, Countdown } from "./InsightsPanel";
import {
  mergeRows,
  type WindowSample,
  type Activity,
  coverage,
  pricingGaps,
} from "./insights";

type Budget = {
  agent: string;
  period: string;
  tokens: number;
  warn: number;
  used: number | null;
  excluded: number;
  status: string;
};
type Data = {
  forecast?: Projection | null;
  watch?: Watch;
  rollups?: { daily: Rollup[]; weekly: Rollup[] };
  requestScope?: string;
  refresh?: {
    running: boolean;
    completed: string | null;
    success: string | null;
    issues: string[];
  } | null;
  activity?: Activity[];
  history?: WindowSample[];
  diagnostics?: Diagnostics;
  timezone?: string;
  cursor?: string;
  incremental?: boolean;
  scope?: "device" | "tracker" | "demo";
  reports?: {
    state: string;
    sync?: SyncStatus;
    folder_health?: FolderHealth | null;
    conflicts?: Conflict[];
    price_conflicts?: number;
    duplicates?: number;
    version?: string;
    name: string;
    local: SharedEvent[];
    peers: Report[];
  } | null;
  account?: {
    state: string;
    method?: string;
    profile?: string;
    plan?: string;
    observed?: string;
    lifetime?: number | null;
    daily?: { day: string; tokens: number }[];
  } | null;
  collectors?: Record<string, string>;
  now: string;
  demo: boolean;
  events: Row[];
  budgets: Budget[];
  charges: {
    day: string;
    project: string;
    reference: string;
    usd_nanos: number;
  }[];
  limits: {
    source: string;
    window: string;
    observed: string;
    reset: string;
    used_percent: number;
  }[];
  prices: {
    threshold?: number;
    long?: { input: number; cached: number; output: number };
    version: string;
    models: string[];
    input: number;
    cached: number;
    output: number;
    source: string;
  }[];
};
const sample: Data | undefined = (window as any).sample;
const pages = [
  "Usage overview",
  "Conversations",
  "Agent executions",
  "Model consumption",
  "Cost breakdown",
  "Budgets & alerts",
  "Data sources",
  "Global usage",
  "Usage insights",
];
const icons = [
  LayoutDashboard,
  MessagesSquare,
  Workflow,
  Boxes,
  Wallet,
  Bell,
  Database,
  Globe,
  ChartNoAxesCombined,
];
const colors = ["#6954ed", "#16b8ae", "#ffae52", "#548fed", "#ee79ae"];
const fmt = (n: number | null) => (n == null ? "—" : n.toLocaleString("en-US"));
const compact = (n: number | null) =>
  n == null
    ? "—"
    : n.toLocaleString("en-US", {
        notation: "compact",
        maximumFractionDigits: 2,
      });
const usd = (n: number | null) =>
  n == null
    ? "—"
    : "$" +
      (n / 1e9).toLocaleString("en-US", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 9,
      });
const date = (s: string) =>
  new Date(s).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
const clock = (s: string) =>
  new Date(s).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
const headline = (n: number | null) =>
  n !== null && n >= 10000000
    ? (n / 1e9).toLocaleString("en-US", { style: "currency", currency: "USD" })
    : usd(n);
function GlobalUsage({
  token,
  refresh,
  data,
  weekly,
}: {
  token: string;
  refresh: () => Promise<void>;
  data: Data;
  weekly: Data["limits"][number] | undefined;
}) {
  const [selected, select] = useState("");
  const [period, range] = useState("Today");
  const { reports, account, now } = data;
  const today = localDay(now, data.timezone);
  const devices: Report[] = reports
    ? [
        {
          name: reports.name,
          device: "local",
          updated: now,
          rows: reports.local,
        },
        ...reports.peers,
      ]
    : [];
  const label = (d: Report) =>
    d.device === "local"
      ? d.name + " (local)"
      : [d.name, d.transport, d.device.slice(0, 6)].filter(Boolean).join(" · ");
  const active = devices
    .filter((d) => !selected || d.device === selected)
    .map((d) => ({
      ...d,
      rows: d.rows.filter(
        (r) =>
          Date.parse(r[2]) <= Date.parse(now) &&
          (period === "All recorded" ||
            localDay(r[2], data.timezone) >= bucket(today, period)),
      ),
    }));
  const stats = sessionStats(active.flatMap((d) => d.rows));
  const sessions = active
    .flatMap((d) =>
      group(d.rows, (r) => r[1]).map(([id, rows]) => ({
        name: label(d),
        id,
        last: rows.reduce(
          (last, r) => (Date.parse(last) > Date.parse(r[2]) ? last : r[2]),
          rows[0][2],
        ),
        ...sessionStats(rows),
      })),
    )
    .sort((a, b) => Date.parse(b.last) - Date.parse(a.last));
  return (
    <>
      <section className="account">
        <h2>Account totals</h2>
        <div className="accountFacts">
          <div>
            <small>
              Lifetime tokens · reported{" "}
              {account?.profile && " · " + account.profile}
            </small>
            <strong>{fmt(account?.lifetime ?? null)}</strong>
          </div>
          <div>
            <small>Weekly allowance left</small>
            <strong>
              {weekly ? fmt(100 - weekly.used_percent) + "%" : "—"}
            </strong>
            <small>
              {weekly
                ? "Resets " + clock(weekly.reset) + " local"
                : "No active snapshot"}
            </small>
          </div>
          <div>
            <small>Last account check</small>
            <strong>{account?.observed ? clock(account.observed) : "—"}</strong>
          </div>
        </div>
        <p>
          These totals can include activity outside the linked devices. Codex
          does not report a remaining token count for the weekly allowance.
        </p>
        {!!account?.daily?.length && (
          <details>
            <summary>Account activity by reported date</summary>
            <Table
              heads={["Reported date", "Tokens"]}
              rows={[...account.daily]
                .reverse()
                .map((d) => [d.day, fmt(d.tokens)])}
            />
          </details>
        )}
      </section>
      {reports?.version && data.scope === "device" && (
        <DiagnosticsCard
          version={reports.version}
          peers={reports.peers}
          duplicates={reports.duplicates ?? 0}
          conflicts={reports.conflicts?.length ?? 0}
          prices={reports.price_conflicts ?? 0}
          token={token}
          sync={!!reports.sync}
        />
      )}
      {reports?.folder_health && (
        <section className="tc-health">
          <div className="line">
            <h2>
              {reports.folder_health.backup
                ? "Google Drive or folder backup"
                : "Shared folder"}
            </h2>
            <strong role="status">
              {reports.folder_health.backup
                ? backupStatus(
                    reports.sync?.links ?? [],
                    reports.folder_health,
                    Date.now(),
                  )
                : reports.state}
            </strong>
          </div>
          <p>
            {reports.folder_health.reports ?? reports.peers.length} folder
            reports · Last check{" "}
            {reports.folder_health.checked
              ? new Date(reports.folder_health.checked).toLocaleString()
              : "pending"}
          </p>
          <small>
            Last successful folder read ·{" "}
            {reports.folder_health.success
              ? new Date(reports.folder_health.success).toLocaleString()
              : "None this run"}
            . Folder reads cannot confirm delivery to another computer.
          </small>
        </section>
      )}
      {reports?.sync && (
        <SyncPanel
          status={reports.sync}
          token={token}
          refresh={refresh}
          folder={!!reports.folder_health}
        />
      )}
      {!!reports?.conflicts?.length && (
        <section>
          <h2>Conflicting measurements</h2>
          <p>
            {reports.conflicts.length} event IDs excluded from combined totals
            across all dates. Personal ledgers are unchanged.
          </p>
          <Table
            heads={["Event", "Device", "Local time", "Input", "Output"]}
            rows={reports.conflicts.flatMap((c) =>
              c.versions.map((v) => [
                c.id.slice(0, 12),
                v.name,
                clock(v.at),
                fmt(v.input),
                fmt(v.output),
              ]),
            )}
          />
        </section>
      )}
      {!!reports?.price_conflicts && (
        <p role="alert">
          {reports.price_conflicts} pricing disagreements across all dates.
          Tokens count once and the conflicting estimates are omitted.
        </p>
      )}
      {!reports ? (
        <section>
          Open the built-in desktop tracker to compare linked devices.
        </section>
      ) : (
        <>
          <section>
            <div className="line">
              <h2>Linked Codex sessions</h2>
              <span className="tag">{reports.state}</span>
            </div>
            {reports.state === "Off" ? (
              <p>
                {reports.sync
                  ? "Create an invitation above or join a device."
                  : "Choose Sharing & sync in the cat menu to connect via Google Drive or Token Cat Sync."}
              </p>
            ) : (
              <p>
                {reports.peers.length === 1
                  ? "1 remote report"
                  : reports.peers.length + " remote reports"}{" "}
                · Check the update times for each device before comparing
                totals.
                {reports.folder_health?.backup &&
                  " Folder and Sync reports appear separately. When both include the same remote event, only the folder row adds it to the total."}
              </p>
            )}
            <div className="line deviceFilters">
              <select
                aria-label="Device or profile"
                value={selected}
                onChange={(e) => select(e.target.value)}
              >
                <option value="">All linked devices</option>
                {devices.map((d) => (
                  <option key={d.device} value={d.device}>
                    {label(d)}
                    {d.counted_elsewhere ? " (already counted)" : ""}
                  </option>
                ))}
              </select>
              <select
                aria-label="Calendar range"
                value={period}
                onChange={(e) => range(e.target.value)}
              >
                <option>Today</option>
                <option value="Weekly">This week · Monday</option>
                <option value="Monthly">This month</option>
                <option>All recorded</option>
              </select>
            </div>
            <div className="accountFacts">
              <div>
                <small>Measured tokens</small>
                <strong>{fmt(stats.total)}</strong>
              </div>
              <div>
                <small>API equivalent · estimated</small>
                <strong>{usd(stats.estimate)}</strong>
              </div>
              <div>
                <small>Unpriced records</small>
                <strong>{stats.unpriced}</strong>
              </div>
            </div>
            <Table
              heads={[
                "Device or profile",
                "Report updated",
                "Tokens",
                "Est. API equivalent",
              ]}
              rows={active.map((d) => {
                const s = sessionStats(d.rows);
                return [
                  label(d),
                  d.updated
                    ? new Date(d.updated).toLocaleString()
                    : "No report yet",
                  d.counted_elsewhere ? "Already counted" : fmt(s.total),
                  d.counted_elsewhere ? "—" : usd(s.estimate),
                ];
              })}
            />
            <p>
              Dates use {data.timezone || "this device’s timezone"}. Timestamps
              display locally. Identical event IDs count once, preferring local
              records. Reports show measured Codex events only. Labels identify
              profiles, not verified people.
            </p>
          </section>
          <section>
            <h2>Sessions by device</h2>
            <Table
              heads={[
                "Profile",
                "Session reference",
                "Last activity",
                "Input",
                "Output",
                "Measured",
                "API equivalent (est.)",
                "Unpriced",
              ]}
              rows={sessions.map((s) => [
                s.name,
                <span title={s.id}>{s.id.slice(0, 12)}</span>,
                clock(s.last),
                fmt(s.input),
                fmt(s.output),
                fmt(s.total),
                usd(s.estimate),
                s.unpriced,
              ])}
            />
            <p>
              Session references are pseudonymous. Estimated costs include
              priced records only. Subscription charges are not allocated to
              sessions.
            </p>
          </section>
        </>
      )}
    </>
  );
}

function Table({ heads, rows }: { heads: string[]; rows: ReactNode[][] }) {
  const [index, setIndex] = useState(0);
  const { count, page, items } = pageSlice(rows, index);
  return (
    <>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              {heads.map((h) => (
                <th key={h}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {items.map((r, i) => (
              <tr key={i}>
                {r.map((v, j) => (
                  <td key={j}>{v ?? "—"}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        {!rows.length && <p>No records in this view.</p>}
      </div>
      {count > 1 && (
        <div className="tcPager">
          <span>
            {fmt(rows.length)} records · Page {page + 1} of {count}
          </span>
          <button disabled={page === 0} onClick={() => setIndex(page - 1)}>
            Previous
          </button>
          <button
            disabled={page + 1 === count}
            onClick={() => setIndex(page + 1)}
          >
            Next
          </button>
        </div>
      )}
    </>
  );
}
function Trend({
  days,
  rows,
  period,
  zone,
}: {
  days: string[];
  zone?: string;
  rows: Row[];
  period: string;
}) {
  const series = days.map((day) => {
    const a = rows.filter(
      (r) =>
        bucket(localDay(r.at, zone), period) === day &&
        r.quality === "measured" &&
        r.input !== null &&
        r.output !== null,
    );
    return {
      day,
      i: sum(a.map((r) => r.input)),
      o: sum(a.map((r) => r.output)),
    };
  });
  const peak = Math.max(1, ...series.map((v) => (v.i || 0) + (v.o || 0)));
  const unit = 10 ** Math.floor(Math.log10(peak));
  const max = (Math.ceil((peak * 4) / unit) * unit) / 4;
  return (
    <section>
      <div className="line">
        <h2>Token activity</h2>
        <small>
          <i />
          Input　
          <i style={{ background: colors[1] }} />
          Output
        </small>
      </div>
      <p>Measured input and output · {period.toLowerCase()}</p>
      <div className="plot">
        {[0, 1, 2, 3, 4].map((j) => (
          <div className="grid" key={j} style={{ bottom: j * 25 + "%" }}>
            <span>{compact((max * j) / 4)}</span>
          </div>
        ))}
        {series.map(({ day, i, o }, j) => (
          <div className="column" tabIndex={0} key={day}>
            <div className="tooltip">
              {day}
              <br />
              Input {fmt(i)}
              <br />
              Output {fmt(o)}
            </div>
            <b style={{ height: ((o || 0) * 100) / max + "%" }} />
            <b style={{ height: ((i || 0) * 100) / max + "%" }} />
            <em>
              {period === "Monthly"
                ? day.slice(0, 7)
                : days.length < 10 || j % 2 === 0
                  ? date(day)
                  : ""}
            </em>
          </div>
        ))}
      </div>
    </section>
  );
}
function Mix({ rows }: { rows: Row[] }) {
  const all = tokens(rows);
  const parts = group(rows, (r) => r.model ?? "Unknown")
    .map(([name, a]) => ({ name, n: tokens(a) || 0 }))
    .filter((x) => x.n)
    .sort((a, b) => b.n - a.n);
  if (parts.length > 5)
    parts.push({
      name: "Other",
      n: parts.splice(4).reduce((s, x) => s + x.n, 0),
    });
  let edge = 0;
  const segments = parts.map(
    ({ n }, j) =>
      colors[j] + " " + edge + "% " + (edge += (100 * n) / (all || 1)) + "%",
  );
  return (
    <section>
      <h2>Model share</h2>
      <p>Measured tokens</p>
      <div
        className="ring"
        style={{
          background: all
            ? "conic-gradient(" + segments.join(",") + ")"
            : "#eee",
        }}
      >
        <div>
          <strong>{compact(all)}</strong>
          <small>Tokens</small>
        </div>
      </div>
      {parts.map(({ name, n }, j) => (
        <div className="line share" key={j}>
          <span>
            <i style={{ background: colors[j] }} />
            {name}
          </span>
          <b>{((100 * n) / all!).toFixed(1)}%</b>
        </div>
      ))}
    </section>
  );
}
function App() {
  const latest = useRef<Data | null>(null);
  const seq = useRef(0);
  const pending = useRef(false);
  const [manual, setManual] = useState(false);
  const [data, set] = useState<Data | undefined>(sample),
    [page, go] = useState(
      new URLSearchParams(location.search).get("global") === "1" ? 7 : 0,
    ),
    [period, periodSet] = useState("Daily"),
    [project, filter] = useState(""),
    [q, search] = useState(""),
    [detail, show] = useState<Row[] | null>(null),
    [error, fail] = useState(""),
    [token, login] = useState(""),
    [agent, choose] = useState("");
  async function load(
    demo = false,
    body?: object,
    bearer = token,
    force = false,
  ) {
    const request = ++seq.current;
    pending.current = true;
    try {
      const headers = {
        Authorization: "Bearer " + bearer,
        "Content-Type": "application/json",
      };
      if (force && !demo && latest.current?.refresh) {
        const started = await fetch("/api/refresh", {
          method: "POST",
          headers,
          redirect: "error",
          body: "{}",
        });
        if (!started.ok) throw Error("Could not start refresh. Try again.");
      }
      const query = "?demo_mode=" + demo;
      if (
        body &&
        !(
          await fetch("/api/budgets" + query, {
            method: "PUT",
            body: JSON.stringify(body),
            headers,
          })
        ).ok
      )
        throw Error("Budget could not be saved. Check agent and threshold.");
      const details = page === 8 || page === 1;
      const daysBack =
        page === 8
          ? 0
          : period === "Monthly"
            ? 188
            : period === "Weekly"
              ? 58
              : 16;
      const scope = String(daysBack) + ":" + String(details);
      const previous =
        latest.current?.requestScope === scope ? latest.current : null;
      const cursor =
        !demo && !previous?.demo && previous?.cursor
          ? "&since=" + encodeURIComponent(previous.cursor)
          : "";
      const res = await fetch(
        "/api/dashboard" +
          query +
          cursor +
          "&include_reports=" +
          (page === 7) +
          "&details=" +
          details +
          "&history=" +
          (page === 8) +
          "&days=" +
          daysBack,
        { headers },
      );
      if (!res.ok)
        throw Error(
          res.status === 401
            ? "Enter your tracker token."
            : "Tracker unavailable",
        );
      const result = await res.json();
      if (request !== seq.current) return;
      if (result.incremental && previous) {
        result.events = mergeRows<Row>(previous.events, result.events, (r) =>
          JSON.stringify([r.source, r.id]),
        );
        if (result.events !== previous.events)
          result.events.sort(
            (a: Row, b: Row) => Date.parse(b.at) - Date.parse(a.at),
          );
        result.activity = mergeRows<Activity>(
          previous.activity ?? [],
          result.activity ?? [],
          (a) => a.id,
        );
        result.history = mergeRows<WindowSample>(
          previous.history ?? [],
          result.history ?? [],
          (l) => JSON.stringify([l.source, l.window, l.observed]),
        );
      }
      result.requestScope = scope;
      latest.current = result;
      set(result);
      fail("");
    } catch (e) {
      if (request !== seq.current) return;
      fail(String(e));
    } finally {
      if (request === seq.current) pending.current = false;
    }
  }
  useEffect(() => {
    if (sample) return;
    const ticket = location.hash.match(/^#desktop=([\w-]{43})$/);
    if (location.hostname !== "127.0.0.1" || !ticket) {
      load();
      return;
    }
    history.replaceState(null, "", "/");
    fetch("/api/desktop/session", {
      method: "POST",
      headers: { "X-Desktop-Ticket": ticket[1] },
      redirect: "error",
    })
      .then(async (res) => {
        if (!res.ok) throw Error();
        const { key, demo } = await res.json();
        login(key);
        await load(demo, undefined, key);
      })
      .catch(() => fail("Open the dashboard again from Token Cat to sign in."));
  }, []);
  useEffect(() => {
    if (!data || sample || data.demo) return;
    load(false);
    const next = window.setInterval(
      () => {
        if (!pending.current && !document.hidden) load(false);
      },
      data.refresh?.running ? 800 : 5000,
    );
    return () => window.clearInterval(next);
  }, [data?.demo, token, page, period, data?.refresh?.running]);
  if (!data)
    return (
      <main>
        <h1>Token Cat · Usage tracker</h1>
        {error && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              load();
            }}
          >
            {error}
            <input
              type="password"
              placeholder="Tracker token"
              onChange={(e) => login(e.target.value)}
            />
            <button>Connect</button>
          </form>
        )}
      </main>
    );
  const { events, budgets, charges, limits, now, demo, account } = data;
  const activity = account?.daily ?? [];
  const refreshing = manual || !!data.refresh?.running;
  const refreshNow = async () => {
    if (refreshing) return;
    setManual(true);
    try {
      await load(demo, undefined, token, true);
    } finally {
      setManual(false);
    }
  };
  const peak = Math.max(1, ...activity.map((d) => d.tokens));
  const today = localDay(now, data.timezone);
  const endDay = page === 4 ? now.slice(0, 10) : today;
  const device = data.scope === "device";
  const weekly = limits.find(
    (l) =>
      ["Codex", "Codex account"].includes(l.source) &&
      l.window === "Weekly" &&
      Date.parse(l.observed) <= Date.parse(now) &&
      Date.parse(now) < Date.parse(l.reset),
  );
  const days = Array.from(
    { length: period === "Daily" ? 14 : period === "Weekly" ? 8 : 6 },
    (_, j) => bucket(endDay, period, j),
  ).reverse();
  const inScope = (p: string, d: string) =>
    (!project || project === p) && d >= days[0] && d <= endDay;
  const rows = events.filter(
    (r) =>
      Date.parse(r.at) <= Date.parse(now) &&
      inScope(
        r.project,
        page === 4 ? r.at.slice(0, 10) : localDay(r.at, data.timezone),
      ),
  );
  const todayRows = rows.filter((r) => localDay(r.at, data.timezone) === today);
  const costs = charges.filter(
    (c) =>
      (!project || c.project === project) &&
      c.day >= bucket(now, period, days.length - 1) &&
      c.day <= now.slice(0, 10),
  );
  const active =
    data.watch?.active.length ??
    budgets.filter((b) => ["Exceeded", "Warning"].includes(b.status)).length;
  const runs = group(rows, (r) =>
    JSON.stringify([r.project, r.agent, r.execution]),
  );
  const measured = rows.filter((r) => tokens([r]) !== null);
  const priced = rows.filter((r) => r.estimate !== null);
  const agents = new Set(rows.map((r) => r.agent)).size;
  const metrics = [
    [
      "Measured · date range",
      compact(tokens(rows)),
      measured.length +
        " of " +
        rows.length +
        (rows.length === 1 ? " record" : " records"),
      Layers,
    ],
    [
      "Executions",
      fmt(runs.length),
      agents === 1 ? "1 agent" : agents + " agents",
      Workflow,
    ],
    [
      "Actual API cost · UTC",
      headline(sum(costs.map((c) => c.usd_nanos))),
      costs.length + " reported project days",
      Coins,
    ],
    [
      "API equivalent",
      headline(sum(priced.map((r) => r.estimate))),
      "Estimated · " +
        priced.length +
        (priced.length === 1 ? " record" : " records"),
      Timer,
    ],
  ] as const;
  const open = (name: string, a: Row[]) => (
    <button className="link" onClick={() => show(a)}>
      {name}
      <ChevronRight size={14} />
    </button>
  );
  const summary = (name: string, groups: [string, Row[]][]) => (
    <Table
      heads={[
        name,
        "Records",
        "Measured tokens",
        "Est. tokens",
        "Unpriced",
        "API equiv. (est.)",
      ]}
      rows={groups.map(([k, a]) => [
        open(k, a),
        a.length,
        fmt(tokens(a)),
        fmt(tokens(a, "estimated")),
        a.filter((r) => r.estimate === null).length,
        usd(sum(a.map((r) => r.estimate))),
      ])}
    />
  );
  const matches = rows.filter((r) =>
    [r.chat, r.execution, r.agent, r.project, r.model, r.source, r.client]
      .join(" ")
      .toLowerCase()
      .includes(q.toLowerCase()),
  );
  const details = (a: Row[]) => (
    <Table
      heads={[
        "Time · local",
        "Agent",
        "Execution",
        "Project",
        "Source",
        "Client",
        "Chat",
        "Model",
        "Effort",
        "Duration",
        "Quality",
        "Tokens",
        "Input",
        "Cached",
        "Output",
        "Reasoning",
        "Est. USD",
        "Registry",
        "ID",
      ]}
      rows={a.map((r) => [
        clock(r.at),
        r.agent,
        r.execution,
        r.project,
        r.source,
        r.client ?? "—",
        r.chat,
        r.model,
        r.effort,
        r.duration_ms === null ? null : fmt(r.duration_ms) + " ms",
        r.quality,
        fmt(tokens([r], r.quality)),
        fmt(r.input),
        fmt(r.cached),
        fmt(r.output),
        fmt(r.reasoning),
        usd(r.estimate),
        r.version,
        r.id,
      ])}
    />
  );
  function navigate(j: number) {
    go(j);
    search("");
    show(null);
  }
  return (
    <>
      <aside>
        <div className="brand">
          <Cat size={34} />
          <div>
            Token Cat<small>Usage tracker</small>
          </div>
        </div>
        <label>WORKSPACE</label>
        {pages.map((p, j) => {
          const Icon = icons[j];
          return (
            <button
              key={p}
              className={j === page ? "selected" : ""}
              onClick={() => navigate(j)}
            >
              <Icon size={18} />
              {p}
              {j === 5 && !!active && <b>{active}</b>}
            </button>
          );
        })}
        <footer>
          <small>Token Cat</small>v0.7.0
        </footer>
      </aside>
      <main>
        <header>
          <span>
            Workspace　/　<b>{pages[page]}</b>
          </span>
          <div className="line">
            {demo && (
              <span className="tag">
                <FlaskConical size={15} /> Synthetic demo
              </span>
            )}
            {!sample && (
              <>
                <button
                  onClick={() => {
                    filter("");
                    navigate(0);
                    load(!demo);
                  }}
                >
                  {demo ? "Exit demo" : "View demo"}
                </button>
                {!demo && (
                  <small className="tc-last" role="status">
                    {refreshing
                      ? "Refreshing…"
                      : "Dashboard · " + new Date(now).toLocaleTimeString()}
                    {data.refresh?.success && (
                      <span>
                        Last successful refresh ·{" "}
                        {new Date(data.refresh.success).toLocaleString()}
                      </span>
                    )}
                  </small>
                )}
                <button
                  aria-label="Refresh"
                  aria-busy={refreshing}
                  disabled={refreshing}
                  title={
                    demo
                      ? "Reload demo"
                      : "Refresh configured sessions, Codex account and sharing"
                  }
                  onClick={refreshNow}
                >
                  <RefreshCw
                    className={refreshing ? "tc-spin" : ""}
                    size={16}
                  />
                </button>
              </>
            )}
            <button aria-label="Alerts" onClick={() => navigate(5)}>
              <Bell size={17} />
              {(data.watch?.active.length ?? active) > 0 && <i />}
            </button>
          </div>
        </header>
        {error && <p role="alert">{error}</p>}
        {!!data.refresh?.issues.length && (
          <p role="alert">
            Last manual refresh incomplete · {data.refresh.issues.join(", ")}.
            Some values may be from an earlier check.
          </p>
        )}
        <div className="line title">
          <h1>{pages[page]}</h1>
          {(page < 5 || page === 8) && (
            <div className="line">
              <select
                aria-label="Project"
                value={project}
                onChange={(e) => filter(e.target.value)}
              >
                <option value="">All projects</option>
                {[
                  ...new Set([...events, ...charges].map((r) => r.project)),
                ].map((p) => (
                  <option key={p}>{p}</option>
                ))}
              </select>
              <div className="tabs">
                {["Daily", "Weekly", "Monthly"].map((p) => (
                  <button
                    key={p}
                    className={period === p ? "on" : ""}
                    onClick={() => periodSet(p)}
                  >
                    {p}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
        {(page < 5 || page === 8) && (
          <p className="range">
            <CalendarDays size={15} />
            {days[0]} — {endDay} ·{" "}
            {page === 4 ? "UTC" : data.timezone || "local time"} ·{" "}
            {device ? "This device" : demo ? "Demo" : "This tracker"} · —
            unavailable · totals use known values only
          </p>
        )}
        {(page === 0 || page === 8) && (
          <Forecast value={data.forecast} now={now} />
        )}
        {page === 1 && (
          <Leaders
            rows={matches}
            activity={(data.activity ?? []).filter(
              (a) =>
                Date.parse(a.at) <= Date.parse(now) &&
                localDay(a.at, data.timezone) >= days[0],
            )}
            open={show}
          />
        )}
        {page === 5 && data.watch && !demo && (
          <AlertCenter
            watch={data.watch}
            token={token}
            reload={() => load(false)}
            zone={data.timezone}
          />
        )}
        {page === 8 && (
          <>
            {data.diagnostics && (
              <Quality
                d={data.diagnostics}
                events={events}
                enabled={device && !demo}
                token={token}
                refresh={() => load(false)}
                historyStatus={data.collectors?.History}
              />
            )}
            {data.rollups && !project && (
              <RecentTotals buckets={data.rollups} />
            )}
            <InsightsPanel
              zone={data.timezone}
              profile={account?.profile}
              rows={rows}
              activity={(data.activity ?? []).filter(
                (a) => !project || a.project === project,
              )}
              history={data.history ?? []}
              limits={limits}
              now={now}
              start={days[0]}
              diagnostics={data.diagnostics}
            />
          </>
        )}
        {page === 7 && (
          <GlobalUsage
            token={token}
            refresh={() => load(false)}
            data={data}
            weekly={weekly}
          />
        )}
        {page === 0 && (
          <>
            <section className="account">
              <div className="accountFacts">
                <div>
                  <small>
                    Measured today · {device ? "this device" : "this tracker"}
                  </small>
                  <strong>{fmt(tokens(todayRows))}</strong>
                  <small>
                    Since {data.timezone || "local"} midnight
                    {project ? " · selected project" : ""}
                  </small>
                </div>
                <div>
                  <small>Codex weekly allowance · account</small>
                  <strong>
                    {weekly
                      ? fmt(100 - weekly.used_percent) + "% left"
                      : "Unavailable"}
                  </strong>
                  <small>
                    {weekly ? (
                      <Countdown reset={weekly.reset} now={now} />
                    ) : (
                      "No active weekly snapshot"
                    )}
                  </small>
                </div>
              </div>
              <button className="link" onClick={() => navigate(8)}>
                Usage insights · {coverage(rows).priced} of{" "}
                {coverage(rows).measured} measured records priced{" "}
                <ArrowRight size={14} />
              </button>
              {device && (
                <p>
                  <button className="link" onClick={() => navigate(7)}>
                    Global usage <ArrowRight size={14} />
                  </button>{" "}
                  Sessions come from sources on this device. The account
                  allowance can include other computers. Its reset does not
                  clear recorded tokens.
                </p>
              )}
            </section>
            {!events.length && (
              <section>
                <h2>Ready for your first event</h2>
                <p>
                  Send telemetry from an agent or explore the synthetic demo.
                </p>
                <button onClick={() => navigate(6)}>
                  Integration guide <ArrowRight size={16} />
                </button>
              </section>
            )}
            <div className="metrics">
              {metrics.map(([title, n, hint, Icon], j) => (
                <section key={title}>
                  <div className="line">
                    {title}
                    <Icon size={19} color={colors[j]} />
                  </div>
                  <strong>{n}</strong>
                  <small>{hint}</small>
                </section>
              ))}
            </div>
            <div className="charts">
              <Trend zone={data.timezone} {...{ rows, days, period }} />
              <Mix rows={rows} />
            </div>
            <section>
              <div className="line">
                <h2>Agent usage</h2>
                <button className="link" onClick={() => navigate(2)}>
                  All executions <ArrowRight size={15} />
                </button>
              </div>
              {summary(
                "Agent",
                group(rows, (r) => r.agent),
              )}
            </section>
          </>
        )}
        {[1, 2, 3].includes(page) && (
          <section>
            <div className="line">
              <h2>
                {
                  ["", "Chats by project", "Runs by agent", "Usage by model"][
                    page
                  ]
                }
              </h2>
              <div className="line">
                <Search size={16} />
                <input
                  aria-label="Search"
                  placeholder="Search records"
                  value={q}
                  onChange={(e) => search(e.target.value)}
                />
              </div>
            </div>
            {page === 1 && (
              <>
                <p>
                  {matches.filter((r) => !r.chat).length} records without a chat
                  ID excluded.
                </p>
                {summary(
                  "Conversation",
                  group(
                    matches.filter((r) => r.chat),
                    (r) => JSON.stringify([r.project, r.chat]),
                  ).map(([, a]) => [a[0].project + " / " + a[0].chat, a]),
                )}
              </>
            )}
            {page === 2 &&
              summary(
                "Execution",
                group(matches, (r) =>
                  JSON.stringify([r.project, r.agent, r.execution]),
                ).map(([, a]) => [
                  a[0].agent + " / " + a[0].execution + " · " + a[0].project,
                  a,
                ]),
              )}
            {page === 3 &&
              summary(
                "Model",
                group(matches, (r) => r.model ?? "Unknown"),
              )}
          </section>
        )}
        {page === 4 && (
          <>
            <section className="tc-pricing">
              <h2>Estimate coverage</h2>
              <p>
                {fmt(priced.length)} of {fmt(rows.length)} records priced ·{" "}
                {fmt(coverage(rows).pricedTokens)} of{" "}
                {fmt(coverage(rows).total)} measured tokens covered
              </p>
              <progress
                aria-label="Records with estimates"
                value={priced.length}
                max={Math.max(1, rows.length)}
              />
              {rows.length > priced.length && (
                <>
                  <p>
                    Unpriced usage still counts toward tokens. Its cost is
                    unknown and excluded from estimated totals. Reported API
                    charges stay separate.
                  </p>
                  <Table
                    heads={["Model", "Reason", "Records", "Measured tokens"]}
                    rows={pricingGaps(rows).map((g) => [
                      open(g.model, g.rows),
                      g.reason,
                      fmt(g.rows.length),
                      fmt(g.measured),
                    ])}
                  />
                </>
              )}
            </section>
            <section>
              <h2>{period} costs · UTC period start</h2>
              <Table
                heads={[
                  "Period",
                  "Reported API",
                  "Estimated equivalent",
                  "Unpriced records",
                ]}
                rows={days.map((day) => {
                  const a = rows.filter((r) => bucket(r.at, period) === day);
                  return [
                    day,
                    usd(
                      sum(
                        costs
                          .filter((c) => bucket(c.day, period) === day)
                          .map((c) => c.usd_nanos),
                      ),
                    ),
                    usd(sum(a.map((r) => r.estimate))),
                    a.filter((r) => r.estimate === null).length,
                  ];
                })}
              />
            </section>
            <section>
              <h2>
                Actual API charges · {usd(sum(costs.map((c) => c.usd_nanos)))}
              </h2>
              <p>
                Reported USD totals by project day. Coverage depends on imports.
              </p>
              <Table
                heads={["Day", "Project", "Reference", "USD"]}
                rows={costs.map((c) => [
                  c.day,
                  c.project,
                  c.reference,
                  usd(c.usd_nanos),
                ])}
              />
            </section>
            <section>
              <h2>Estimated API equivalent</h2>
              <p>
                Standard text rates only. Excludes tools and subscription fees.
                Never added to actual charges.
              </p>
              {summary(
                "Project",
                group(rows, (r) => r.project),
              )}
              {data.prices.map((p) => (
                <p key={p.version}>
                  <a href={p.source}>
                    {p.models[0]} · {p.version}
                  </a>
                  　Input / cached / output per million USD　
                  {[p.input, p.cached, p.output]
                    .map((n) => n / 1000)
                    .join(" / ")}
                  {p.long && (
                    <>
                      {" "}
                      · Above {p.threshold?.toLocaleString()} input tokens　
                      {[p.long.input, p.long.cached, p.long.output]
                        .map((n) => n / 1000)
                        .join(" / ")}
                    </>
                  )}
                </p>
              ))}
            </section>
          </>
        )}
        {page === 5 && (
          <section>
            <h2>Agent budgets</h2>
            <p>
              All projects · current {data.timezone || "UTC"} calendar period ·
              measured records only. Alerts update on refresh.
            </p>
            <Table
              heads={[
                "Agent",
                "Period",
                "Used",
                "Token limit",
                "Warn at",
                "Excluded",
                "Status",
              ]}
              rows={budgets.map((b) => [
                <button className="link" onClick={() => choose(b.agent)}>
                  {b.agent}
                </button>,
                b.period,
                fmt(b.used),
                fmt(b.tokens),
                b.warn + "%",
                b.excluded,
                <span className="tag">{b.status}</span>,
              ])}
            />
            {!sample ? (
              <form
                key={agent}
                onSubmit={(e) => {
                  e.preventDefault();
                  const f = new FormData(e.currentTarget);
                  load(demo, {
                    agent: f.get("agent"),
                    period: f.get("period"),
                    tokens: Number(f.get("tokens")),
                    warn: Number(f.get("warn")),
                  });
                }}
              >
                <h2>Set or replace a budget</h2>
                <input
                  list="agents"
                  name="agent"
                  defaultValue={agent}
                  placeholder="Agent name"
                  required
                />
                <datalist id="agents">
                  {[...new Set(events.map((r) => r.agent))].map((a) => (
                    <option key={a}>{a}</option>
                  ))}
                </datalist>
                <select
                  name="period"
                  defaultValue={budgets.find((b) => b.agent === agent)?.period}
                >
                  {["daily", "weekly", "monthly"].map((p) => (
                    <option key={p}>{p}</option>
                  ))}
                </select>
                <input
                  name="tokens"
                  type="number"
                  placeholder="Token limit"
                  defaultValue={budgets.find((b) => b.agent === agent)?.tokens}
                  min="1"
                  required
                />
                <label>
                  Warn at %{" "}
                  <input
                    name="warn"
                    type="number"
                    defaultValue={
                      budgets.find((b) => b.agent === agent)?.warn ?? 80
                    }
                    min="1"
                    max="100"
                    required
                  />
                </label>
                <button className="primary">Save budget</button>
              </form>
            ) : (
              <p>Run the server to edit budgets.</p>
            )}
          </section>
        )}
        {page === 6 && (
          <>
            {!demo && (
              <section className="account">
                <div className="line">
                  <Cat size={22} />
                  <h2>Codex account</h2>
                  <span>{account?.state ?? "Off"}</span>
                </div>
                {account?.state === "Connected" ? (
                  <>
                    <div className="accountFacts">
                      <div>
                        <small>Sign-in</small>
                        <strong>{account.method}</strong>
                      </div>
                      <div>
                        <small>Plan</small>
                        <strong>{account.plan ?? "Unavailable"}</strong>
                      </div>
                      <div>
                        <small>
                          Lifetime tokens · reported{" "}
                          {account?.profile && " · " + account.profile}
                        </small>
                        <strong>{fmt(account.lifetime ?? null)}</strong>
                      </div>
                    </div>
                    {activity.length > 0 && (
                      <>
                        <p>
                          Daily account activity · {activity[0].day} to{" "}
                          {activity[activity.length - 1].day}
                        </p>
                        <div className="accountBars">
                          {activity.map((d) => (
                            <div
                              key={d.day}
                              title={d.day + " · " + fmt(d.tokens) + " tokens"}
                              style={{
                                height:
                                  Math.max(2, (100 * d.tokens) / peak) + "%",
                              }}
                            />
                          ))}
                        </div>
                        <details>
                          <summary>View daily token counts</summary>
                          <Table
                            heads={["Reported date", "Tokens"]}
                            rows={activity.map((d) => [d.day, fmt(d.tokens)])}
                          />
                        </details>
                      </>
                    )}
                    <p>
                      Account totals are separate from local events and budgets.
                      Updated{" "}
                      {account.observed &&
                        new Date(account.observed).toLocaleString()}
                      .
                    </p>
                  </>
                ) : (
                  <p>
                    Sign in through Codex, then open the Token Cat menu → Codex
                    account &amp; sources. Enable account usage or select your
                    Codex executable there.
                  </p>
                )}
              </section>
            )}
            <section>
              <h2>Data sources & integrations</h2>
              {Object.entries(data.collectors ?? {}).map(([name, value]) => (
                <p key={name}>
                  <b>{name}</b> · {value}
                </p>
              ))}
              <p>All projects and dates. Counts reflect received events.</p>
              {summary(
                "Source",
                group(events, (r) => r.source),
              )}
              {events.some((r) => r.source === "Codex local") && (
                <>
                  <h3>Codex clients</h3>
                  <p>
                    Grouped by session metadata across monitored folders. A
                    session copied between folders counts once. Earlier records
                    may have no client label.
                  </p>
                  {summary(
                    "Client",
                    group(
                      events.filter((r) => r.source === "Codex local"),
                      (r) => r.client ?? "Unspecified",
                    ),
                  )}
                </>
              )}
            </section>
            <section>
              <h2>Subscription windows · local time</h2>
              <Table
                heads={[
                  "Source",
                  "Window",
                  "Used",
                  "Observed",
                  "Reset",
                  "State",
                ]}
                rows={limits.map((l) => [
                  l.source,
                  l.window,
                  l.used_percent + "%",
                  new Date(l.observed).toLocaleString(),
                  new Date(l.reset).toLocaleString(),
                  new Date(l.reset) <= new Date(now) ? "Expired" : "Snapshot",
                ])}
              />
            </section>
            <section>
              <h2>Connect an agent</h2>
              <p>
                POST /api/openai for response usage or /api/events for
                normalized records. PUT /api/limits for observed windows and
                /api/charges for billing totals. Codex local logs and OpenAI
                billing sync are opt-in. Native ChatGPT requires explicit input.
              </p>
              {!sample && <a href="/docs">Explore API schemas ↗</a>}
            </section>
          </>
        )}
        {detail && (
          <div className="shade" onClick={() => show(null)}>
            <section
              role="dialog"
              aria-label="Telemetry"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="line">
                <h2>Telemetry · {detail.length} records</h2>
                <button aria-label="Close" onClick={() => show(null)}>
                  <X size={18} />
                </button>
              </div>
              <p>
                Cached and reasoning are subsets of input and output. Scroll for
                more fields.
              </p>
              {details(detail)}
            </section>
          </div>
        )}
      </main>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
