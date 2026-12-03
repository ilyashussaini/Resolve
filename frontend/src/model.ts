import { demoRequest } from "./demo";

export const publicDemo = import.meta.env.MODE === "demo";

export const sourceNames = {
  orders: "Order system",
  payments: "Payments",
  inventory: "Inventory",
  shipping: "Carrier",
} as const;

export type Source = keyof typeof sourceNames;
export type Status = "Healthy" | "Needs review" | "Uncertain" | "Reviewed";
export type Decision = "approve" | "reject";
export type QueueEntry = {
  order_id: string;
  buyer: string;
  item: string;
  status: Status;
  summary: string;
};
export type Proposal = {
  id: string;
  title: string;
} & ({ mode: "manual" } | { mode: "refund"; target: string; amount: number; currency: string });
export type Finding = {
  code: string;
  certainty: "confirmed" | "uncertain";
  title: string;
  detail: string;
  evidence: string[];
  proposal: Proposal | null;
};
export type Review = {
  decision: Decision;
  reason: string;
  actor: string;
};
export type Audit = Review & {
  at: string;
  finding: Finding & { proposal: Proposal };
  outcome: "executed" | "recorded" | "rejected" | "pending" | "provider_failed" | "stripe_refunded" | "stale" | "operator_investigation";
  investigation_reason?: string;
  reconciliation_checks?: { at: string; actor: string; reason: string; outcome: Audit["outcome"] | "provider_unavailable" }[];
  receipt: string | null;
  evidence_snapshot: Record<string, Record<string, unknown>>;
};
export type SourceRecord = { ref: string; id: string; raw: Record<string, unknown> };
export type TimelineEntry = {
  source: Source;
  ref: string;
  at: string;
  title: string;
  detail: string;
  amount: number | null;
};
export type Case = Omit<QueueEntry, "summary"> & {
  payment_source: "simulated" | "stripe_test";
  demo_login: boolean;
  placed_at: string;
  totals: {
    currency: string;
    expected: number;
    captured: number | null;
    refunded: number | null;
    net: number | null;
    excess: number | null;
  };
  findings: Finding[];
  timeline: TimelineEntry[];
  sources: Record<Source, SourceRecord[]>;
  audit: Audit[];
};

export class RequestError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function request<T>(path: string, options?: RequestInit): Promise<T> {
  if (publicDemo) return demoRequest<T>(path, options);
  const response = await fetch(path, options);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new RequestError(response.status, typeof body?.detail === "string" ? body.detail : `Request failed (${response.status}).`);
  }
  return response.json();
}

export function money(amount: number | null, currency: string) {
  return amount === null ? "Unavailable" : new Intl.NumberFormat("en-US", {
    style: "currency", currency,
  }).format(amount / 100);
}

const date = new Intl.DateTimeFormat("en-US", { timeZone: "UTC", month: "short", day: "numeric", year: "numeric" });
const clock = new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
export const day = (at: string) => date.format(new Date(at));
export const time = (at: string) => clock.format(new Date(at));

export const statusClass: Record<Status, string> = {
  Healthy: "healthy", "Needs review": "attention", Uncertain: "uncertain", Reviewed: "reviewed",
};
