export type HealthLink = {
  state: string;
  contact: string | null;
  error: string | null;
  pending: number;
  waiting?: number | null;
};

export function relayStatus(link: HealthLink, now: number) {
  if (link.error) return "Check connection";
  if (link.state !== "Linked") return link.state;
  if (!link.contact) return "Waiting for relay";
  const age = now - Date.parse(link.contact);
  if (!Number.isFinite(age) || age > 90000) return "Check overdue";
  return link.pending || link.waiting ? "Syncing" : "Relay reachable";
}
export function syncTotals(links: HealthLink[], now: number) {
  const linked = links.filter((l) => l.state === "Linked");
  return {
    linked: linked.length,
    pending: linked.reduce((n, l) => n + l.pending, 0),
    issues: links.filter(
      (l) => l.error || relayStatus(l, now) === "Check overdue",
    ).length,
  };
}
