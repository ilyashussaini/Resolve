import fixtures from "./demo-cases.json";
import { RequestError, type Audit, type Case, type QueueEntry } from "./model";

const cases = fixtures as Case[];
const storageKey = "resolve.public-demo.v1";

// Keep the current tab usable when storage is unavailable or an old snapshot is corrupt.
let changes: Record<string, Case> | undefined;

function readChanges(): Record<string, Case> {
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey) ?? "{}");
    if (saved && typeof saved === "object" && !Array.isArray(saved)) return saved;
  } catch {
    // A fresh session still supports all demo actions.
  }
  return {};
}

export function resetDemo() {
  changes = {};
  try {
    sessionStorage.removeItem(storageKey);
  } catch {
    // There is no accessible session storage to clear.
  }
}

function queueEntry(item: Case): QueueEntry {
  const summary = item.audit.some(review => review.outcome === "operator_investigation")
    ? "Refund needs operator investigation"
    : item.findings[0]?.title ?? item.audit[0]?.finding.title ?? "No discrepancies";
  return { order_id: item.order_id, buyer: item.buyer, item: item.item, status: item.status, summary };
}

function recordReview(item: Case, id: string, decision: unknown, reason: string): Audit {
  const previous = item.audit.find(review => review.finding.proposal.id === id);
  if (previous) {
    if (previous.decision === decision) return previous;
    throw new RequestError(409, "This proposal already has a different decision.");
  }
  const finding = item.findings.find(entry => entry.proposal?.id === id);
  const proposal = finding?.proposal;
  if (!finding || !proposal) throw new RequestError(409, "Refresh this case to review its current evidence.");
  if (decision !== "approve" && decision !== "reject") throw new RequestError(400, "Choose a review decision.");
  if (proposal.mode === "refund" && item.audit.some(entry => entry.outcome === "operator_investigation")) {
    throw new RequestError(409, "This refund is reserved for investigation.");
  }

  const at = new Date().toISOString();
  const audit: Audit = {
    actor: "Demo visitor", decision, reason, at, finding: { ...finding, proposal }, receipt: null,
    outcome: decision === "reject" ? "rejected" : "recorded",
    evidence_snapshot: Object.fromEntries(Object.values(item.sources).flat()
      .filter(row => finding.evidence.includes(row.ref)).map(row => [row.ref, row.raw])),
  };
  if (decision === "approve" && proposal.mode === "refund") {
    const receipt = "REF-" + proposal.id;
    const ref = "payments:" + receipt;
    item.sources.payments.push({ id: receipt, ref, raw: {
      payment_id: receipt, order_id: item.order_id, kind: "refund", state: "succeeded", charge_id: proposal.target,
      value_minor: proposal.amount, currency_code: proposal.currency.toLowerCase(), updated_at: at,
    } });
    item.timeline.push({ source: "payments", ref, at, title: "Refund completed",
      detail: "Original charge " + proposal.target, amount: proposal.amount });
    const totals = item.totals;
    totals.refunded = (totals.refunded ?? 0) + proposal.amount;
    totals.net = (totals.captured ?? 0) - totals.refunded;
    totals.excess = Math.max(0, totals.net - totals.expected);
    item.findings = item.findings.filter(entry => entry !== finding);
    audit.receipt = receipt;
    audit.outcome = "executed";
  }
  item.audit.unshift(audit);
  item.status = "Reviewed";
  return audit;
}

export async function demoRequest<T>(path: string, options?: RequestInit): Promise<T> {
  options?.signal?.throwIfAborted();
  const state = changes ??= readChanges();
  if (path === "/api/cases" && !options?.method) {
    return cases.map(item => queueEntry(state[item.order_id] ?? item)) as T;
  }
  const match = /^\/api\/cases\/(ORD-\d+)(?:\/reviews\/([a-f0-9]{24})(\/reconcile)?)?$/.exec(path);
  const initial = cases.find(item => item.order_id === match?.[1]);
  if (!match || !initial) throw new RequestError(404, "Order was not found in the public simulation.");
  const item = structuredClone(state[initial.order_id] ?? initial);
  const [, , proposalId, reconcile] = match;
  if (!proposalId && !options?.method) return item as T;
  const body = JSON.parse(String(options?.body ?? "{}"));
  const reason = typeof body.reason === "string" ? body.reason.trim() : "";
  if (!reason || reason.length > 500) throw new RequestError(400, "Enter a reason of 1 to 500 characters.");
  let audit;
  if (reconcile && options?.method === "POST") {
    audit = item.audit.find(entry => entry.finding.proposal.id === proposalId);
    if (audit?.outcome !== "operator_investigation") throw new RequestError(409, "No refund needs investigation.");
    (audit.reconciliation_checks ??= []).push({
      actor: "Demo visitor", reason, at: new Date().toISOString(), outcome: audit.outcome,
    });
  } else if (proposalId && !reconcile && options?.method === "PUT") {
    audit = recordReview(item, proposalId, body.decision, reason);
  } else {
    throw new RequestError(405, "This action is unavailable in the simulation.");
  }
  state[item.order_id] = item;
  try {
    sessionStorage.setItem(storageKey, JSON.stringify(state));
  } catch {
    // Keep the update for this page when persistence is unavailable.
  }
  return audit as T;
}
