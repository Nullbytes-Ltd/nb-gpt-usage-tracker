import { relayStatus, syncTotals } from "./health";
import { useState } from "react";
import { Link2, Copy, ShieldCheck, Database } from "lucide-react";
import type { Row } from "./stats";
import { tokens } from "./stats";

type Link = {
  link: string;
  relay: string;
  name: string;
  peer: string;
  words: string | null;
  state: string;
  expires: number | null;
  contact: string | null;
  checked?: string | null;
  last_received?: string | null;
  acknowledged?: number;
  waiting?: number | null;
  error: string | null;
  paused_until?: number | null;
  retry_at?: number | null;
  pending: number;
  history: boolean;
};
export type SyncStatus = { links: Link[]; error: string | null };
export type Conflict = {
  id: string;
  versions: { name: string; at: string; input: number; output: number }[];
};
type Common = { token: string; refresh: () => Promise<void> };

async function post(path: string, token: string, body: object) {
  const response = await fetch("/api/desktop/" + path, {
    method: "POST",
    redirect: "error",
    cache: "no-store",
    headers: {
      "Content-Type": "application/json",
      Authorization: "Bearer " + token,
    },
    body: JSON.stringify(body),
  });
  const value = await response.json();
  if (!response.ok)
    throw Error(
      typeof value.detail === "string"
        ? value.detail
        : "Could not complete the request.",
    );
  return value;
}
export function SyncPanel({
  status,
  token,
  refresh,
  folder,
}: { status: SyncStatus; folder: boolean } & Common) {
  const now = Date.now();
  const totals = syncTotals(status.links, now);
  const moment = (at?: string | null) =>
    at ? new Date(at).toLocaleString() : "—";
  const [mode, setMode] = useState(""),
    [invitation, setInvitation] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [copied, copy] = useState(false);
  const [paste, setPaste] = useState("");
  const [setupKey, setSetupKey] = useState(""),
    [hash, setHash] = useState("");
  async function generate() {
    const hex = (v: Uint8Array) =>
      Array.from(v, (x) => x.toString(16).padStart(2, "0")).join("");
    const raw = hex(crypto.getRandomValues(new Uint8Array(32)));
    const digest = await crypto.subtle.digest(
      "SHA-256",
      new TextEncoder().encode(raw),
    );
    setSetupKey(raw);
    setHash(hex(new Uint8Array(digest)));
  }
  async function act(body: Record<string, unknown>) {
    setBusy(true);
    setSetupKey("");
    setHash("");
    setError("");
    try {
      const reply = await post("sync", token, body);
      setInvitation(reply.invitation || "");
      copy(false);
      setMode("");
      setPaste("");
      await refresh();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="tc-sync">
      <div className="line">
        <h2>
          <Link2 size={20} />
          Token Cat Sync
        </h2>
        {!mode && (
          <div className="line">
            <button disabled={busy} onClick={() => setMode("join")}>
              Join with invitation
            </button>
            <button
              className="primary"
              disabled={busy}
              onClick={() => setMode("create")}
            >
              Link a device
            </button>
          </div>
        )}
      </div>
      <p>
        Share measured Codex sessions with a trusted profile. Your widget and
        budgets stay personal.
      </p>
      {status.links.length > 0 && (
        <div className="tc-health">
          <div className="tc-health-grid" aria-label="Sync health">
            <div>
              <small>Linked devices</small>
              <strong>{totals.linked}</strong>
            </div>
            <div>
              <small>Batches awaiting receipt</small>
              <strong>{totals.pending}</strong>
            </div>
            <div>
              <small>Need attention</small>
              <strong>{totals.issues}</strong>
            </div>
          </div>
          <small>
            Relay contact confirms your connection. The other computer may be
            offline. Each batch contains up to 128 records.
          </small>
        </div>
      )}
      {folder && (
        <p>
          The folder shares full Codex history independently of relay links.
          Matching events count once. Change backup sharing in the cat menu
          under Sharing &amp; sync.
        </p>
      )}
      {mode && (
        <form
          key={mode}
          className="tc-setup"
          autoComplete="off"
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            void act({
              action: mode,
              name: f.get("name"),
              history: f.has("history"),
              ...(mode === "create"
                ? { url: f.get("url"), key: f.get("key") }
                : { invitation: paste }),
            });
          }}
        >
          <h3>
            {mode === "create"
              ? "Create a private invitation"
              : "Join a trusted device"}
          </h3>
          <label>
            This device’s display name
            <input
              required
              maxLength={36}
              name="name"
              placeholder="Alex’s laptop"
            />
          </label>
          {mode === "create" ? (
            <>
              <details>
                <summary>Setting up a new AWS relay?</summary>
                <p>
                  Generate a creation key on this computer and save it
                  privately. Use only its hash as the CreationKeyHash parameter
                  in CloudFormation. Use the resulting RelayUrl below.
                </p>
                {!setupKey ? (
                  <button type="button" onClick={() => void generate()}>
                    Generate a creation key
                  </button>
                ) : (
                  <>
                    <label>
                      Private key for creating invitations · save now
                      <input
                        readOnly
                        value={setupKey}
                        onFocus={(e) => e.target.select()}
                      />
                    </label>
                    <label>
                      CreationKeyHash for AWS
                      <input
                        readOnly
                        value={hash}
                        onFocus={(e) => e.target.select()}
                      />
                    </label>
                  </>
                )}
              </details>
              <label>
                Relay address
                <input
                  name="url"
                  required
                  type="url"
                  placeholder="https://…execute-api.us-east-1.amazonaws.com"
                />
              </label>
              <label>
                Relay creation key
                <input
                  name="key"
                  key={setupKey}
                  defaultValue={setupKey}
                  type="password"
                  autoComplete="new-password"
                  minLength={32}
                  maxLength={256}
                  required
                />
              </label>
              <small>
                Only the host needs the relay settings. The creation key is used
                once for this invitation.
              </small>
            </>
          ) : (
            <>
              <label>
                Invitation from the other device
                <input
                  type="password"
                  autoComplete="new-password"
                  required
                  value={paste}
                  maxLength={500}
                  onChange={(e) => setPaste(e.target.value)}
                />
              </label>
              {paste && (
                <strong>
                  Only join if you trust this relay · {paste.split("/#tc1=")[0]}
                </strong>
              )}
            </>
          )}
          <p>
            Both devices must approve. Your device label, session references,
            times, tokens and available cost estimates are encrypted before
            transfer. The relay can see connection metadata. Prompts, replies
            and login credentials stay private.
          </p>
          <label className="tc-check">
            <input name="history" type="checkbox" />
            Include earlier sessions from this device
          </label>
          <small>
            By default only activity from this setup onward is shared. Received
            reports are stored on each device.
          </small>
          <div className="line">
            <button className="primary" disabled={busy}>
              {mode === "create" ? "Create invitation" : "Request pairing"}
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setMode("");
                setSetupKey("");
                setHash("");
                setPaste("");
                setError("");
              }}
            >
              Cancel
            </button>
          </div>
        </form>
      )}
      {invitation &&
        status.links.some(
          (l) => l.state === "Invited" && invitation.includes(l.link),
        ) && (
          <div className="tc-setup">
            <h3>Send this once in a private message</h3>
            <p>
              On the other laptop, open Global usage → Join with invitation.
              Paste the invitation there. It expires in 10 minutes.
            </p>
            <div className="line">
              <input
                readOnly
                aria-label="One-time invitation"
                value={invitation}
                onFocus={(e) => e.target.select()}
              />
              <button
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(invitation);
                    copy(true);
                  } catch {
                    setError("Select and copy the invitation manually.");
                  }
                }}
              >
                <Copy size={15} />
                {copied ? "Copied" : "Copy invitation"}
              </button>
            </div>
          </div>
        )}
      {status.links.map((l) => (
        <div key={l.link} className="tc-pair">
          <div className="line">
            <h3>
              {l.peer || l.name || "Device"} · {l.state}
            </h3>
            {l.state !== "Disconnecting" && (
              <button
                disabled={busy}
                onClick={() => {
                  if (
                    confirm(
                      "Stop this link and clear its local peer cache? The other person may still have copies. Any pending relay removal will retry online." +
                        (folder
                          ? " The shared folder will keep syncing until you turn it off in Sharing & sync."
                          : ""),
                    )
                  )
                    void act({ action: "remove", link: l.link });
                }}
              >
                {l.state === "Linked" ? "Disconnect" : "Cancel link"}
              </button>
            )}
          </div>
          <small>
            {l.relay} · {l.link.slice(0, 8)}
          </small>
          <div className="tc-health">
            <strong
              className={
                l.paused_until ||
                l.error ||
                relayStatus(l, now) === "Check overdue"
                  ? "tc-caution"
                  : "tc-ok"
              }
            >
              {relayStatus(l, now)}
            </strong>
            {l.paused_until && l.paused_until * 1000 > now && (
              <p role="status">
                Sync resumes automatically on{" "}
                {new Date(l.paused_until * 1000).toLocaleString()} local time.
                Usage stays on this device and will catch up when Sync resumes.
              </p>
            )}
            {l.retry_at && (
              <p>
                Next automatic retry around{" "}
                {new Date(l.retry_at * 1000).toLocaleTimeString()}. Usage stays
                on this device.
              </p>
            )}
            {!folder && (l.paused_until || l.retry_at) && (
              <p>
                For backup sharing, enable Google Drive on both devices in
                Sharing &amp; sync.
              </p>
            )}
            <div>
              Last attempt · {moment(l.checked)}
              <br />
              Last relay contact · {moment(l.contact)}
            </div>
            {l.state === "Linked" && (
              <>
                <div>Latest report received · {moment(l.last_received)}</div>
                <div>
                  {l.acknowledged ?? 0} acknowledged batches · {l.pending}{" "}
                  awaiting receipt
                  {l.waiting != null &&
                    " · " +
                      l.waiting.toLocaleString() +
                      " records waiting to send"}
                </div>
                <small>
                  {l.history ? "Including history" : "New activity only"}
                </small>
              </>
            )}
          </div>
          {l.words && (
            <>
              <p>
                Compare every word and digit with the other person by voice. If
                anything differs, cancel the link.
              </p>
              <strong className="tc-code">{l.words}</strong>
              <button
                className="primary"
                disabled={busy}
                onClick={() =>
                  act({ action: "approve", link: l.link, words: l.words })
                }
              >
                <ShieldCheck size={17} />
                Codes match · Approve
              </button>
            </>
          )}
          {l.state === "Approved" && (
            <p>Waiting for the other device to approve.</p>
          )}
          {l.expires && (
            <p>
              Complete pairing by{" "}
              {new Date(l.expires * 1000).toLocaleTimeString()} local time.
            </p>
          )}
          {l.error && <p role="alert">{l.error}</p>}
        </div>
      ))}
      {(error || status.error) && <p role="alert">{error || status.error}</p>}
    </section>
  );
}

export type Diagnostics = {
  skipped: number;
  malformed: number;
  files: number;
  repeats: number;
  resets: number;
  regressions: number;
  inconsistent: number;
  gaps: number;
  inherited: number;
  last_good: string | null;
  last_issue: string | null;
};
export function Quality({
  d,
  token,
  refresh,
  events,
  historyStatus,
  enabled,
}: {
  d: Diagnostics;
  events: Row[];
  historyStatus?: string;
  enabled: boolean;
} & Common) {
  const [archives, choose] = useState(false),
    [message, notify] = useState("");
  const totals = events.filter(
    (r) => r.reported_total != null && (r.input === null || r.output === null),
  );
  const sources = new Map<string, string>();
  const ids = new Map<string, Set<string>>();
  for (const r of events) {
    const key = r.client || r.source;
    if (!sources.has(key) || Date.parse(r.at) < Date.parse(sources.get(key)!))
      sources.set(key, r.at);
    if (!ids.has(r.id)) ids.set(r.id, new Set());
    ids.get(r.id)!.add(r.source);
  }
  const overlaps = [...ids.values()].filter((s) => s.size > 1).length;
  return (
    <section className="tc-sync">
      <h2>
        <Database size={18} />
        Data quality
      </h2>
      <p>
        All recorded sources · {d.files} saved log positions. Skipped readings
        can include inherited context. Their token amounts are unknown.
      </p>
      <div className="accountFacts">
        {Object.entries({
          "Repeated readings": d.repeats,
          "Confirmed resets": d.resets,
          "Unexpected drops": d.regressions,
          "Counter gaps": d.gaps,
          "Inconsistent splits": d.inconsistent,
          "Ambiguous starts": d.inherited,
          "Invalid records": d.malformed,
          "Skipped changes": d.skipped,
        }).map(([label, n]) => (
          <div key={label}>
            <small>{label}</small>
            <strong>{n ?? "—"}</strong>
          </div>
        ))}
      </div>
      <p>
        Last accepted Codex reading ·{" "}
        {d.last_good ? new Date(d.last_good).toLocaleString() : "—"}
        <br />
        Last counter issue ·{" "}
        {d.last_issue ? new Date(d.last_issue).toLocaleString() : "—"}
      </p>
      {!!overlaps && (
        <p role="alert">
          {overlaps} IDs appear in multiple sources. Check for duplicate
          reporting before combining independent integrations.
        </p>
      )}
      {!!totals.length && (
        <p>
          {tokens(totals)?.toLocaleString()} measured tokens have no complete
          breakdown. They are included in totals and excluded from split charts
          and pricing.
        </p>
      )}
      <details>
        <summary>Earliest recorded activity by source</summary>
        {[...sources].map(([name, at]) => (
          <p key={name}>
            {name} · {new Date(at).toLocaleString()}
          </p>
        ))}
      </details>
      {enabled && (
        <div className="tc-pair">
          <h3>Import older Codex sessions</h3>
          <p>
            Scan enabled sources once, including logs older than seven days.
            Existing event IDs count once. Folder sharing and links with history
            enabled can send imported events to peers.
          </p>
          <label className="tc-check">
            <input
              type="checkbox"
              checked={archives}
              onChange={(e) => choose(e.target.checked)}
            />
            Include archived sessions
          </label>
          <div className="line">
            <button
              disabled={historyStatus === "Running"}
              onClick={async () => {
                try {
                  await post("history?archives=" + archives, token, {});
                  notify("");
                  await refresh();
                } catch (e) {
                  notify(String(e));
                }
              }}
            >
              Import history
            </button>
            <span role="status">{message || historyStatus}</span>
          </div>
        </div>
      )}
    </section>
  );
}
