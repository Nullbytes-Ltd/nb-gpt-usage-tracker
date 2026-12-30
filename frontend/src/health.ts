export type HealthLink = {
  state: string;
  contact: string | null;
  error: string | null;
  paused_until?: number | null;
  retry_at?: number | null;
  pending: number;
  waiting?: number | null;
};

export function relayStatus(link: HealthLink, now: number) {
  if (link.paused_until && link.paused_until * 1000 > now)
    return "Monthly budget reached";
  if (link.retry_at) return "Relay unavailable";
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

export type FolderHealth = {
  checked: string | null;
  success: string | null;
  state?: string;
  reports?: number;
  backup?: boolean;
};

export function backupStatus(
  links: HealthLink[],
  folder: FolderHealth,
  now: number,
) {
  const interruption = links.some(
    (l) => (l.paused_until ?? 0) * 1000 > now || l.retry_at,
  );
  if (folder.state !== "Sharing on") return folder.state || "Checking folder";
  if (!folder.reports) return "Waiting for a shared report";
  return interruption ? "Sharing through folder" : "Encrypted backup on";
}
