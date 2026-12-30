import { useState, type FormEvent } from "react";
import {
  Activity as Pulse,
  ArrowUpRight,
  BellRing,
  Download,
  ShieldCheck,
  Gauge,
  RadioTower,
} from "lucide-react";
import { type Report, type Row, sum } from "./stats";
import { type Activity } from "./insights";
import {
  rankChats,
  compatibility,
  reportingGaps,
  diagnosticExport,
} from "./analysis";
import "./intelligence.css";

type N = number | null;
export type Projection = {
  left: number;
  observed: string;
  reset: string;
  pace: N;
  recent: N;
  previous: N;
  weeks: number;
  daily_target: N;
  confidence: string;
  exhaustion: string | null;
  samples: number;
};
export type Rollup = {
  day: string;
  records: number;
  measured: number;
  tokens: number;
  priced: number;
  estimate: number;
};
type Rules = {
  actual: number[];
  equivalent: number[];
  notifications: boolean;
  cooldown: number;
  spike: number;
  acceleration: number;
  low: number;
};
type Notice = { name: string; detail: string };
export type Watch = {
  rules: Rules;
  active: Notice[];
  balances: {
    name: string;
    value: N;
    limit: number;
    missing: number;
    reached: boolean;
  }[];
  history: (Notice & { at: string })[];
};
const number = (n: N, d = 0) =>
  n === null ? "—" : n.toLocaleString("en-US", { maximumFractionDigits: d });
const points = (n: N) => (n === null ? "—" : number(n, 2) + " pts/day");
const money = (n: N) =>
  n === null
    ? "—"
    : (n / 1e9).toLocaleString("en-US", {
        style: "currency",
        currency: "USD",
        maximumFractionDigits: n > 0 && n < 10000000 ? 9 : 2,
      });
const stamp = (s: string) =>
  new Date(s).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });

export function Forecast({
  value: f,
  now,
}: {
  value?: Projection | null;
  now: string;
}) {
  if (!f || Date.parse(f.reset) <= Date.parse(now)) return null;
  const delay = f.exhaustion
    ? Date.parse(f.exhaustion) - Date.parse(now)
    : null;
  const hours = delay ? Math.ceil(delay / 3600000) : 0;
  const timeLeft =
    hours > 24
      ? Math.floor(hours / 24) + "d " + (hours % 24) + "h"
      : hours + "h";
  const result =
    f.left === 0
      ? "Allowance used"
      : f.confidence === "Stale"
        ? "Refresh account"
        : f.pace === null
          ? "Collecting readings"
          : delay === null
            ? "On track for reset"
            : delay <= 0
              ? "Check latest reading"
              : stamp(f.exhaustion!);
  return (
    <section className="tc6 forecast">
      <div className="line">
        <h2>
          <Gauge /> Weekly allowance forecast
        </h2>
        <span className="pill">
          {f.confidence === "Stale"
            ? "Stale reading"
            : f.confidence === "Insufficient"
              ? "Collecting history"
              : f.confidence + " confidence"}
        </span>
      </div>
      <div className="forecastGrid">
        <div>
          <small>Account remaining</small>
          <strong>{number(f.left, 2)}%</strong>
          <progress max="100" value={f.left} />
        </div>
        <div>
          <small>Daily target until reset</small>
          <strong>{points(f.daily_target)}</strong>
          <small>Resets {stamp(f.reset)}</small>
        </div>
        <div>
          <small>Observed pace</small>
          <strong>{points(f.pace)}</strong>
          <small>
            {f.previous === null
              ? "No prior cycle baseline"
              : points(f.previous) + " median · " + f.weeks + " prior cycles"}
          </small>
        </div>
        <div>
          <small>Estimated exhaustion</small>
          <strong>{result}</strong>
          <small>
            {delay && delay > 0 ? "In about " + timeLeft + " · " : ""}
            {f.samples.toLocaleString()} readings · {stamp(f.observed)}
          </small>
        </div>
      </div>
      <p>
        Shared account · percentage points per day. Projection assumes the
        current pace continues. Local token counts stay separate.
      </p>
    </section>
  );
}

export function RecentTotals({
  buckets,
}: {
  buckets: { daily: Rollup[]; weekly: Rollup[] };
}) {
  const [weekly, setWeekly] = useState(false);
  const items = (weekly ? buckets.weekly : buckets.daily).slice(-7).reverse();
  return (
    <section className="tc6">
      <div className="line">
        <h2>
          <Pulse /> Recent totals
        </h2>
        <div className="tabs">
          {["Daily", "Weekly"].map((item, i) => (
            <button
              key={item}
              className={weekly === !!i ? "on" : ""}
              onClick={() => setWeekly(!!i)}
            >
              {item}
            </button>
          ))}
        </div>
      </div>
      <p>
        All projects on this tracker · latest periods with records · estimates
        cover priced records only.
      </p>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              {[
                "Period start",
                "Measured tokens",
                "Records priced",
                "API equivalent",
              ].map((h) => (
                <th key={h}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {items.map((x) => (
              <tr key={x.day}>
                <td>{x.day}</td>
                <td>{number(x.measured ? x.tokens : null)}</td>
                <td>
                  {x.priced} / {x.records}
                </td>
                <td>{money(x.priced ? x.estimate : null)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!items.length && <p>No records yet.</p>}
    </section>
  );
}

export function Leaders({
  rows,
  activity,
  open,
}: {
  rows: Row[];
  activity: Activity[];
  open: (x: Row[]) => void;
}) {
  const ranking = rankChats(rows, activity);
  const [chosen, setChosen] = useState("");
  const top = ranking.slice(0, 5),
    selected = top.find((c) => c.key === chosen) ?? top[0];
  if (!selected) return null;
  const total = sum(ranking.map((c) => c.estimate)),
    leading = sum(top.map((c) => c.estimate));
  const h = selected.history;
  const graph = h
    .map((x, i) =>
      [(100 * i) / Math.max(1, h.length - 1), 100 - Math.min(100, x)].join(","),
    )
    .join(" ");
  return (
    <section className="tc6">
      <div className="line">
        <h2>
          <Pulse /> Most expensive conversations
        </h2>
        {!!total && leading !== null && (
          <span className="pill">
            {number((100 * leading) / total, 1)}% of known estimates
          </span>
        )}
      </div>
      <p>
        Top five in this view by API equivalent. Unpriced activity counts toward
        tokens. A dash means unavailable.
      </p>
      <div className="leaders">
        <div className="rankList">
          {top.map((c, index) => (
            <button
              key={c.key}
              type="button"
              aria-pressed={selected.key === c.key}
              onClick={() => setChosen(c.key)}
            >
              <b>{index + 1}</b>
              <span title={c.project + " / " + c.chat}>
                {c.project} / {c.chat}
                <progress
                  value={total ? (c.estimate ?? 0) / total : 0}
                  max={1}
                />
              </span>
              <strong>{money(c.estimate)}</strong>
            </button>
          ))}
        </div>
        <div className="chatFocus">
          <div className="line">
            <strong>{number(selected.total)} tokens</strong>
            <button className="link" onClick={() => open(selected.rows)}>
              Inspect <ArrowUpRight size={14} />
            </button>
          </div>
          <div className="chatDetails">
            {[
              ["Tokens / completed turn", number(selected.perTurn)],
              [
                "Cached input",
                selected.cache === null ? "—" : number(selected.cache, 1) + "%",
              ],
              ["Review tokens", number(selected.review)],
              ["Subagent tokens", number(selected.agents)],
              ["Oversized turns", number(selected.spikes)],
              ["Unpriced records", number(selected.unpriced)],
            ].map(([label, v]) => (
              <div key={label}>
                <small>{label}</small>
                <strong>{v}</strong>
              </div>
            ))}
          </div>
          <div className="line">
            <small>Context proxy · request order</small>
            <b>
              {h.length
                ? number(h[0], 1) + "% → " + number(h[h.length - 1], 1) + "%"
                : "—"}
            </b>
          </div>
          {h.length > 1 && (
            <svg
              className="trace"
              role="img"
              aria-label="Input as a percentage of model context, capped visually at 100%"
              viewBox="0 0 100 100"
              preserveAspectRatio="none"
            >
              <polygon points={"0,100 " + graph + " 100,100"} fill="#e2deff" />
              <polyline
                fill="none"
                stroke="#6853da"
                vectorEffect="non-scaling-stroke"
                strokeWidth="2"
                points={graph}
              />
            </svg>
          )}
        </div>
      </div>
      <small>
        Based on {selected.turns} completed turns with measured usage in view.
        Oversized turns exceed three times the median of at least five turns.
        Reviews and subagents are counted once. Cache share uses known input
        splits.
      </small>
    </section>
  );
}

type AgentLimit = {
  agent: string;
  period: string;
  tokens: number;
  warn: number;
};

export function AgentBudgetEditor({
  budget,
  agents,
  save,
  cancel,
}: {
  budget?: AgentLimit;
  agents: string[];
  save: (value: AgentLimit) => void;
  cancel: () => void;
}) {
  return (
    <form
      key={budget?.agent ?? ""}
      onSubmit={(event) => {
        event.preventDefault();
        const fields = new FormData(event.currentTarget);
        save({
          agent: String(fields.get("agent")),
          period: String(fields.get("period")),
          tokens: Number(fields.get("tokens")),
          warn: Number(fields.get("warn")),
        });
      }}
    >
      <h2>{budget ? "Edit token budget" : "Set a token budget"}</h2>
      <label>
        Agent{" "}
        <input
          list="agents"
          name="agent"
          defaultValue={budget?.agent ?? ""}
          readOnly={!!budget}
          placeholder="Agent name"
          required
        />
      </label>
      <datalist id="agents">
        {[...new Set(agents)].map((a) => (
          <option key={a}>{a}</option>
        ))}
      </datalist>
      <label>
        Period{" "}
        <select name="period" defaultValue={budget?.period ?? "daily"}>
          {["daily", "weekly", "monthly"].map((p) => (
            <option key={p}>{p}</option>
          ))}
        </select>
      </label>
      <label>
        Token limit{" "}
        <input
          name="tokens"
          type="number"
          defaultValue={budget?.tokens}
          min="1"
          required
          autoFocus={!!budget}
        />
      </label>
      <label>
        Warn at %{" "}
        <input
          name="warn"
          type="number"
          defaultValue={budget?.warn ?? 80}
          min="1"
          max="100"
          required
        />
      </label>
      <button className="primary">
        {budget ? "Save changes" : "Save budget"}
      </button>
      {budget && (
        <button type="button" onClick={cancel}>
          Cancel
        </button>
      )}
    </form>
  );
}

export function RelayBudgetGuide() {
  return (
    <section className="tc6">
      <details>
        <summary>Adjust the AWS relay budget · relay owners</summary>
        <p>
          Personal spending alerts and agent budgets apply to this tracker. Only
          the relay owner can change the shared monthly pause. Google Drive
          alone needs no AWS budget.
        </p>
        <p>
          In the desktop app, open the cat menu and choose{" "}
          <b>AWS Cost Control Panel</b>. Follow the{" "}
          <a
            href="https://github.com/Nullbytes-Ltd/token-cat/blob/main/docs/aws-cost-panel.md"
            target="_blank"
            rel="noopener noreferrer"
          >
            administrator setup guide
          </a>{" "}
          to verify your role, review spend and adjust the monthly pause,
          recovery time or existing email thresholds.
        </p>
        <p>
          To use the AWS console, open the relay stack in{" "}
          <a
            href="https://console.aws.amazon.com/cloudformation/home"
            target="_blank"
            rel="noopener noreferrer"
          >
            CloudFormation
          </a>
          . Choose Update stack, keep the current template and change{" "}
          <b>MonthlyBudgetUSD</b> (default $2). Review the update before
          applying it. Automatic pausing needs both the cost warning and pause
          enabled.
        </p>
        <p>
          Check the relay budget and adjust its independent email threshold in{" "}
          <a
            href="https://console.aws.amazon.com/billing/home#/budgets"
            target="_blank"
            rel="noopener noreferrer"
          >
            AWS Budgets
          </a>
          . Costs can arrive late. A pause already in effect lasts until the
          scheduled recovery time next month in UTC.
        </p>
      </details>
    </section>
  );
}

export function AlertCenter({
  watch: w,
  token,
  reload,
  zone,
}: {
  watch: Watch;
  token: string;
  reload: () => Promise<void>;
  zone?: string;
}) {
  const [status, setStatus] = useState(""),
    [busy, setBusy] = useState(false);
  const rules = w.rules;
  const save = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const read = (k: string) => Number(form.get(k));
    const limits = (kind: string) =>
      [0, 1, 2].map((i) => Math.round(read(kind + i) * 100));
    const body: Rules = {
      actual: limits("actual"),
      equivalent: limits("equivalent"),
      spike: read("spike"),
      low: read("low"),
      acceleration: read("acceleration"),
      cooldown: read("cooldown"),
      notifications: form.has("notifications"),
    };
    setBusy(true);
    try {
      const res = await fetch("/api/alerts", {
        method: "PUT",
        redirect: "error",
        headers: {
          Authorization: "Bearer " + token,
          "Content-Type": "application/json",
        },
        body: JSON.stringify(body),
      });
      if (!res.ok) throw Error();
      await reload();
      setStatus("Alert preferences saved.");
    } catch {
      setStatus(
        "Could not save alerts. Check the limits and tracker connection.",
      );
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="tc6">
      <div className="line">
        <h2>
          <BellRing /> Personal spending & usage alerts
        </h2>
        <span className="pill">{w.active.length} active</span>
      </div>
      {w.active.map((a) => (
        <p className="activeWarning" key={a.name}>
          {a.name} · {a.detail}
        </p>
      ))}
      <p>
        All projects · Enter USD per period. Zero disables a rule. Actual
        charges use reported UTC project days and can arrive late. Estimates use{" "}
        {zone || "the tracker’s calendar"} and exclude unpriced records. Neither
        includes subscription allowances.
      </p>
      <form onSubmit={save} key={JSON.stringify(rules)}>
        <div className="ruleGrid">
          {(["actual", "equivalent"] as const).map((kind) => (
            <fieldset key={kind}>
              <legend>
                {kind === "actual"
                  ? "Billed API charges"
                  : "API equivalent · estimated"}
              </legend>
              {["Daily", "Weekly", "Monthly"].map((p, i) => (
                <label key={p}>
                  {p} · USD
                  <input
                    name={kind + i}
                    type="number"
                    step=".01"
                    min="0"
                    max="1000000"
                    defaultValue={rules[kind][i] / 100}
                  />
                </label>
              ))}
            </fieldset>
          ))}
          <fieldset>
            <legend>Early warnings</legend>
            {(
              [
                ["spike", "Measured tokens in 15 min", 0, 1e12],
                ["low", "Weekly remaining (%)", 0, 100],
                ["acceleration", "Pace increase (%)", 0, 1000],
                ["cooldown", "Cooldown (minutes)", 1, 1440],
              ] as const
            ).map(([k, label, min, max]) => (
              <label key={k}>
                {label}
                <input
                  name={k}
                  required
                  type="number"
                  min={min}
                  max={max}
                  defaultValue={rules[k]}
                />
              </label>
            ))}
          </fieldset>
        </div>
        <small>
          Acceleration compares the last six hours with prior cycles or the
          current cycle average. A new alert needs a fresh threshold crossing.
        </small>
        <label className="notify">
          <input
            type="checkbox"
            name="notifications"
            defaultChecked={rules.notifications}
          />{" "}
          Allow system notifications while the desktop app is running
        </label>
        <div className="line">
          <button className="primary" disabled={busy}>
            {busy ? "Saving…" : "Save alerts"}
          </button>
          <span role="status">{status}</span>
        </div>
      </form>
      {w.balances.length > 0 && (
        <div className="balanceList">
          {w.balances.map((b) => (
            <div key={b.name}>
              <small>{b.name}</small>
              <strong>
                {money(b.value)} / {money(b.limit * 1e7)}
              </strong>
              {b.missing > 0 && <small>{b.missing} records unpriced</small>}
            </div>
          ))}
        </div>
      )}
      <details>
        <summary>Alert history ({w.history.length})</summary>
        <p>
          Threshold crossings on this tracker. System notification delivery
          depends on your device settings.
        </p>
        {w.history.map((item, i) => (
          <div className="historyLine" key={i}>
            <small>{stamp(item.at)}</small>
            <b>{item.name}</b>
            <span>{item.detail}</span>
          </div>
        ))}
        {!w.history.length && <p>No alerts recorded yet.</p>}
      </details>
    </section>
  );
}

export function DiagnosticsCard({
  peers,
  version,
  duplicates,
  conflicts,
  prices,
  token,
  sync,
}: {
  peers: Report[];
  version: string;
  duplicates: number;
  conflicts: number;
  prices: number;
  token: string;
  sync: boolean;
}) {
  const [result, setResult] = useState(""),
    [busy, setBusy] = useState(false);
  const preview = async () => {
    setBusy(true);
    try {
      const res = await fetch("/api/desktop/sync", {
        method: "POST",
        redirect: "error",
        headers: {
          Authorization: "Bearer " + token,
          "Content-Type": "application/json",
        },
        body: '{"action":"simulate"}',
      });
      if (!res.ok) throw Error();
      const v = await res.json();
      const pass = v.tokens === 120 && v.conflicts === 1 && v.duplicates === 1;
      setResult(
        "Simulation " +
          (pass ? "passed" : "failed") +
          " · " +
          v.tokens +
          " synthetic tokens · " +
          v.duplicates +
          " duplicate ignored · " +
          v.conflicts +
          " conflict excluded. No relay traffic or saved records.",
      );
    } catch {
      setResult("Simulation unavailable. Check your desktop version.");
    } finally {
      setBusy(false);
    }
  };
  const download = () => {
    const body = diagnosticExport(
      version,
      peers,
      duplicates,
      conflicts,
      prices,
    );
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(body, null, 2)], { type: "application/json" }),
    );
    const a = document.createElement("a");
    a.href = url;
    a.download = "token-cat-diagnostics.json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  };
  return (
    <section className="tc6">
      <div className="line">
        <h2>
          <RadioTower /> Device diagnostics
        </h2>
        <span className="pill">This app · v{version}</span>
      </div>
      <p>
        Across all available reports · {duplicates} repeated events merged ·{" "}
        {conflicts} conflicting IDs excluded · {prices} price disagreements.
      </p>
      {peers.map((p) => {
        const gaps = reportingGaps(p);
        return (
          <div key={p.device} className="peerCheck">
            <div className="line">
              <b>{p.name}</b>
              <span>
                {p.version ? "v" + p.version + " · " : ""}
                {compatibility(p.version)}
              </span>
            </div>
            <p>
              {p.received ?? p.rows.length} received events · Latest report{" "}
              {p.updated ? stamp(p.updated) : "pending"} · {gaps.length} gaps
              between recorded days
            </p>
            {gaps.length > 0 && (
              <details>
                <summary>Days without measured activity</summary>
                {gaps.map((g) => (
                  <p key={g.start}>
                    {g.start} – {g.end} · {g.days} days
                  </p>
                ))}
              </details>
            )}
          </div>
        );
      })}
      <p>
        {sync
          ? "Version reflects pairing time."
          : "Version reflects the last folder report."}{" "}
        Older clients and long labels may omit it. Inactive days can also
        explain gaps.
      </p>
      <div className="actionRow">
        <button className="primary" onClick={preview} disabled={busy}>
          <ShieldCheck size={16} /> Simulate second device
        </button>
        <button className="link" onClick={download}>
          <Download size={15} />
          Export diagnostics
        </button>
      </div>
      <small>
        Export includes app versions and counts only. No labels, identifiers,
        usage totals, links or credentials.
      </small>
      <p role="status">{result}</p>
    </section>
  );
}
