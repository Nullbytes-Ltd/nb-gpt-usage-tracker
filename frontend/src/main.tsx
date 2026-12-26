import { useState, useEffect, useRef, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import {
  Cat,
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
import { bucket, group, sum, tokens, type Row } from "./stats";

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
  account?: {
    state: string;
    method?: string;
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
];
const icons = [
  LayoutDashboard,
  MessagesSquare,
  Workflow,
  Boxes,
  Wallet,
  Bell,
  Database,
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
const clock = (s: string) => date(s) + " · " + s.slice(11, 16);
const headline = (n: number | null) =>
  n !== null && n >= 10000000
    ? (n / 1e9).toLocaleString("en-US", { style: "currency", currency: "USD" })
    : usd(n);
function Table({ heads, rows }: { heads: string[]; rows: ReactNode[][] }) {
  return (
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
          {rows.map((r, i) => (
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
  );
}
function Trend({
  days,
  rows,
  period,
}: {
  days: string[];
  rows: Row[];
  period: string;
}) {
  const series = days.map((day) => {
    const a = rows.filter(
      (r) =>
        bucket(r.at, period) === day &&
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
      <p>Measured tokens · {period.toLowerCase()}</p>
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
  const seq = useRef(0);
  const pending = useRef(false);
  const [data, set] = useState<Data | undefined>(sample),
    [page, go] = useState(0),
    [period, periodSet] = useState("Daily"),
    [project, filter] = useState(""),
    [q, search] = useState(""),
    [detail, show] = useState<Row[] | null>(null),
    [error, fail] = useState(""),
    [token, login] = useState(""),
    [agent, choose] = useState("");
  async function load(demo = false, body?: object, bearer = token) {
    const request = ++seq.current;
    pending.current = true;
    try {
      const headers = {
        Authorization: "Bearer " + bearer,
        "Content-Type": "application/json",
      };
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
      const res = await fetch("/api/dashboard" + query, { headers });
      if (!res.ok)
        throw Error(
          res.status === 401
            ? "Enter your tracker token."
            : "Tracker unavailable",
        );
      const result = await res.json();
      if (request !== seq.current) return;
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
    const next = window.setInterval(() => {
      if (!pending.current && !document.hidden) load(false);
    }, 5000);
    return () => window.clearInterval(next);
  }, [data?.demo, token]);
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
  const peak = Math.max(1, ...activity.map((d) => d.tokens));
  const days = Array.from(
    { length: period === "Daily" ? 14 : period === "Weekly" ? 8 : 6 },
    (_, j) => bucket(now, period, j),
  ).reverse();
  const inScope = (p: string, d: string) =>
    (!project || project === p) && d >= days[0] && d <= now.slice(0, 10);
  const rows = events.filter((r) => inScope(r.project, r.at.slice(0, 10)));
  const costs = charges.filter((c) => inScope(c.project, c.day));
  const active = budgets.filter((b) =>
    ["Exceeded", "Warning"].includes(b.status),
  ).length;
  const runs = group(rows, (r) =>
    JSON.stringify([r.project, r.agent, r.execution]),
  );
  const measured = rows.filter((r) => tokens([r]) !== null);
  const priced = rows.filter((r) => r.estimate !== null);
  const metrics = [
    [
      "Measured tokens",
      compact(tokens(rows)),
      measured.length + " of " + rows.length + " records",
      Layers,
    ],
    [
      "Executions",
      fmt(runs.length),
      new Set(rows.map((r) => r.agent)).size + " agents",
      Workflow,
    ],
    [
      "Actual API cost",
      headline(sum(costs.map((c) => c.usd_nanos))),
      costs.length + " reported project days",
      Coins,
    ],
    [
      "API equivalent",
      headline(sum(priced.map((r) => r.estimate))),
      "Estimated · " + priced.length + " records",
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
        "Time · UTC",
        "Agent",
        "Execution",
        "Project",
        "Source",
        "Client",
        "Chat",
        "Model",
        "Effort",
        "Duration",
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
          <small>Token Cat</small>v0.3.0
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
                {!demo && <small>5s refresh · {now.slice(11, 19)} UTC</small>}
                <button aria-label="Refresh" onClick={() => load(demo)}>
                  <RefreshCw size={16} />
                </button>
              </>
            )}
            <button aria-label="Alerts" onClick={() => navigate(5)}>
              <Bell size={17} />
              {active > 0 && <i />}
            </button>
          </div>
        </header>
        {error && <p role="alert">{error}</p>}
        <div className="line title">
          <h1>{pages[page]}</h1>
          {page < 5 && (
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
        {page < 5 && (
          <p className="range">
            <CalendarDays size={15} />
            {days[0]} — {now.slice(0, 10)} · UTC　　— unavailable · totals use
            known values only
          </p>
        )}
        {page === 0 && (
          <>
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
              <Trend {...{ rows, days, period }} />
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
              All projects · current UTC calendar period · complete measured
              records only. Alerts update on refresh.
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
                        <small>Lifetime tokens · reported</small>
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
              <h2>Subscription windows</h2>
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
                  l.observed,
                  l.reset,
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
