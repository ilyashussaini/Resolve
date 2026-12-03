import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { AlertTriangle, ArrowUpRight, Check, CircleHelp, ClipboardCheck, RotateCcw, Workflow } from "lucide-react";
import { AuditTrail, outcomeNames, SourceRecords, Timeline } from "./evidence";
import {
  type Case, type Decision, type Finding, type Proposal,
  day, money, publicDemo, request, RequestError, sourceNames, statusClass,
} from "./model";

const tabs = ["Timeline", "Source records", "Audit trail"] as const;
type Tab = typeof tabs[number];

export function CaseWorkspace({ data, onReviewed }: { data: Case; onReviewed: () => void }) {
  const [tab, setTab] = useState<Tab>("Timeline");
  const [selection, selectRecord] = useState<{ ref: string } | null>(null);
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const sourceCount = Object.values(data.sources).reduce((count, records) => count + records.length, 0);

  function openRecord(ref: string) {
    selectRecord({ ref });
    setTab("Source records");
  }

  function activateTab(label: Tab) {
    setTab(label);
    if (label !== "Source records") selectRecord(null);
  }

  function showAudit() {
    activateTab("Audit trail");
    tabRefs.current[2]?.focus();
  }

  function onTabKey(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const target = { ArrowRight: (index + 1) % tabs.length, ArrowLeft: (index + tabs.length - 1) % tabs.length,
      Home: 0, End: tabs.length - 1 }[event.key];
    if (target === undefined) return;
    event.preventDefault();
    activateTab(tabs[target]);
    tabRefs.current[target]?.focus();
  }

  return <>
    <header className="case-header">
      <div className="case-title">
        <div className="case-id">Case file / <span className="mono">{data.order_id}</span></div>
        <div className="title-line"><h1 id="case-heading" tabIndex={-1}>{data.buyer}</h1>
          <span className={`badge status-${statusClass[data.status]}`}>{data.status}</span></div>
        <p>{data.item}<span className="divider-dot">·</span>Placed {day(data.placed_at)}</p>
        {!!data.findings.length && <a className="review-shortcut" href="#review-heading">Jump to findings &amp; resolution</a>}
      </div>
      <dl className="money-strip">
        <div><dt>Order total</dt><dd>{money(data.totals.expected, data.totals.currency)}</dd></div>
        <div><dt>Net collected</dt><dd>{money(data.totals.net, data.totals.currency)}</dd></div>
        <div className={data.totals.excess ? "money-alert" : ""}><dt>Excess payment</dt><dd>{money(data.totals.excess, data.totals.currency)}</dd></div>
      </dl>
    </header>
    <div className="case-tabs" role="tablist" aria-label="Case evidence">
      {tabs.map((label, index) => <button key={label} id={`tab-${index}`} role="tab" type="button"
        aria-selected={tab === label} aria-controls="case-panel" tabIndex={tab === label ? 0 : -1}
        ref={(element) => { tabRefs.current[index] = element; }}
        onKeyDown={(event) => onTabKey(event, index)} onClick={() => activateTab(label)}>
        {label}{index === 1 && <span>{sourceCount}</span>}{index === 2 && data.audit.length > 0 && <span>{data.audit.length}</span>}
      </button>)}
    </div>
    <div className="case-grid">
      <div id="case-panel" role="tabpanel" aria-labelledby={`tab-${tabs.indexOf(tab)}`} tabIndex={0}>
        {tab === "Timeline" && <Timeline data={data} openRecord={openRecord} />}
        {tab === "Source records" && <SourceRecords data={data} selection={selection} />}
        {tab === "Audit trail" && <AuditTrail audit={data.audit} />}
      </div>
      <ReviewPanel data={data} onReviewed={onReviewed} openRecord={openRecord} showAudit={showAudit} />
    </div>
  </>;
}

function ReviewPanel({ data, onReviewed, openRecord, showAudit }: {
  data: Case; onReviewed: () => void; openRecord: (ref: string) => void; showAudit: () => void;
}) {
  const [review, setReview] = useState<{ action: Decision | "reconcile" | "inspect"; proposal: Proposal } | null>(null);
  const reserved = data.audit.some(entry => ["pending", "operator_investigation"].includes(entry.outcome));
  const stripe = data.payment_source === "stripe_test";
  return <aside className="review-panel" aria-labelledby="review-heading">
    <div className="section-head"><div><h2 id="review-heading" tabIndex={-1}>Findings &amp; resolution</h2></div></div>
    {!data.findings.length && !data.audit.length && <div className="clear-case">
      <Check size={18} aria-hidden="true" /><div><h3>No discrepancies</h3>
        <p>The available records reconcile across the checks for this order.</p></div>
    </div>}
    {data.findings.map((item) => {
      const proposal = item.proposal;
      const reviewed = data.audit.some((review) => review.finding.proposal.id === proposal?.id);
      return <div className="finding" key={item.code}>
        <FindingSummary item={item} openRecord={openRecord} />
        {proposal && !reviewed && !((publicDemo || stripe) && reserved && proposal.mode === "refund") && <Recommendation proposal={proposal} stripe={stripe}
          onDecision={(action) => setReview({ action, proposal })} />}
      </div>;
    })}
    {data.audit.map((audit) => <div className="reviewed-note" key={audit.finding.proposal.id}>
      <ClipboardCheck size={20} aria-hidden="true" />
      <div><h3>{outcomeNames[audit.outcome]}</h3><p>{audit.finding.proposal.title}</p>
        {audit.outcome === "operator_investigation" && <>
          <p>{audit.investigation_reason}</p>
          <p>{publicDemo ? "Replacement refunds are blocked while the receipt is unverified. Review the simulated approval evidence and record what is missing." : "Replacement refunds are blocked. Check the provider receipt against the approved charge and amount."}</p>
          <button className="button" onClick={() => setReview({ action: "inspect", proposal: audit.finding.proposal })}>{publicDemo ? "Record simulated evidence check" : "Check provider evidence"}</button>
        </>}
        {audit.outcome === "pending" && <button className="button" onClick={() => setReview({
          action: "reconcile", proposal: audit.finding.proposal,
        })}>Reconcile refund</button>}
        <button className="text-button" onClick={showAudit}>View audit trail <ArrowUpRight size={13} aria-hidden="true" /></button>
      </div>
    </div>)}
    <div className="integration">
      <h3>Connected sources</h3>
      <ul>{Object.entries(sourceNames).map(([source, name]) => <li key={source}><span><i />{name}</span>
        <small>{stripe && source === "payments" ? "Stripe test mode" : "Simulated"}</small></li>)}</ul>
    </div>
    {review && <ReviewDialog {...review} data={data} onClose={() => setReview(null)}
      onRefresh={onReviewed} onSaved={() => { onReviewed(); showAudit(); }} />}
  </aside>;
}

function FindingSummary({ item, openRecord }: { item: Finding; openRecord: (ref: string) => void }) {
  const Symbol = item.certainty === "confirmed" ? AlertTriangle : CircleHelp;
  return <>
    <div className={`finding-note finding-${item.certainty}`}>
      <Symbol size={18} aria-hidden="true" />
      <div><span className="finding-certainty">{item.certainty === "confirmed" ? "Confirmed finding" : "Uncertain evidence"}</span>
        <h3>{item.title}</h3><p>{item.detail}</p></div>
    </div>
    <details className="evidence-links">
      <summary>Supporting records <span>{item.evidence.length}</span></summary>
      <ul>{item.evidence.map((ref) => <li key={ref}>
        <button className="text-button mono" onClick={() => openRecord(ref)}>{ref.slice(ref.indexOf(":") + 1)}<ArrowUpRight size={13} aria-hidden="true" /></button>
      </li>)}</ul>
    </details>
  </>;
}

function Recommendation({ proposal, stripe, onDecision }: {
  proposal: Proposal; stripe: boolean; onDecision: (decision: Decision) => void;
}) {
  const isRefund = proposal.mode === "refund";
  const Symbol = isRefund ? RotateCcw : Workflow;
  return <section className="recommendation">
    <h4>Recommended action</h4>
    <div className="action-title"><span className="action-icon"><Symbol size={17} aria-hidden="true" /></span><h3>{proposal.title}</h3></div>
    {isRefund
      ? <dl className="action-data"><div><dt>Refund amount</dt><dd>{money(proposal.amount, proposal.currency)}</dd></div>
        <div><dt>Charge</dt><dd>{proposal.target}</dd></div></dl>
      : <p>Approval records a manual follow-up for this case.</p>}
    <div className="actions">
      <button className="button primary" onClick={() => onDecision("approve")}><Check size={16} aria-hidden="true" /> Approve</button>
      <button className="button" onClick={() => onDecision("reject")}>Reject</button>
    </div>
    {isRefund && <p className="action-context">{stripe ? "Approval submits a refund to Stripe test mode." : "Approval issues a simulated refund."}</p>}
  </section>;
}

function ReviewDialog({ action, proposal, data, onClose, onRefresh, onSaved }: {
  action: Decision | "reconcile" | "inspect"; proposal: Proposal; data: Case;
  onClose: () => void; onRefresh: () => void; onSaved: () => void;
}) {
  const [pending, setPending] = useState(false);
  const [stale, setStale] = useState(false);
  const [error, setError] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  const inspect = action === "inspect";
  const reconcile = action === "reconcile" || inspect;
  const demo = data.demo_login && data.payment_source === "simulated";
  const confirm = inspect ? "Record evidence check" : reconcile ? "Reconcile refund" : action === "approve" ? "Confirm approval" : "Confirm rejection";

  useEffect(() => {
    dialog.current?.showModal();
    dialog.current?.querySelector<HTMLElement>(publicDemo || demo ? "textarea" : "input")?.focus();
  }, [demo]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending || stale) return;
    const form = new FormData(event.currentTarget);
    setPending(true);
    setError("");
    try {
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (!publicDemo) headers.Authorization = `Basic ${btoa(`${form.get("username")}:${form.get("password")}`)}`;
      const path = `/api/cases/${data.order_id}/reviews/${proposal.id}`;
      await request(reconcile ? path + "/reconcile" : path, {
        method: reconcile ? "POST" : "PUT",
        headers,
        body: inspect ? JSON.stringify({ reason: form.get("reason") }) : reconcile ? undefined : JSON.stringify({ decision: action, reason: form.get("reason") }),
      });
      dialog.current?.close();
      onSaved();
    } catch (failure) {
      setStale(failure instanceof RequestError && failure.status === 409);
      setError(failure instanceof Error ? failure.message : "The request could not be confirmed.");
    } finally {
      setPending(false);
    }
  }

  return <dialog ref={dialog} aria-labelledby="review-title" aria-describedby="review-summary"
    onClose={onClose} onCancel={(event) => { if (pending) event.preventDefault(); }}>
    <form onSubmit={submit}>
      <h2 id="review-title">{inspect ? (publicDemo ? "Review simulated refund evidence" : "Check provider evidence") : reconcile ? "Reconcile Stripe test refund" : action === "approve" ? "Approve resolution" : "Reject resolution"}</h2>
      <p id="review-summary">{proposal.title}{proposal.mode === "refund" && ` · ${money(proposal.amount, proposal.currency)} ${proposal.currency} · ${proposal.target}`}</p>
      {publicDemo && <p>Your decision is saved in this browser. All payment records and actions are simulated.</p>}
      {!publicDemo && data.payment_source === "stripe_test" && <p>{inspect ? "This check reads the current Stripe evidence and records your observations in the audit trail." : reconcile
        ? "Check the approved request with Stripe and retry it if eligible."
        : action === "approve" && proposal.mode === "refund" ? "Confirming submits this refund to Stripe test mode." : "Stripe test-mode evidence."}</p>}
      {!publicDemo && <>
        {demo && <p>Local demo sign-in uses <code>demo</code> for both fields.</p>}
        <label>Reviewer username<input name="username" autoComplete="username" defaultValue={demo ? "demo" : ""} required /></label>
        <label>Reviewer password<input name="password" type="password" autoComplete="current-password" defaultValue={demo ? "demo" : ""} required /></label>
      </>}
      {(!reconcile || inspect) && <label>{inspect ? "Investigation notes" : "Review reason"}<textarea name="reason" required maxLength={500} rows={3}
        placeholder="Summarize the evidence for your decision" /></label>}
      {error && <p role="alert" className="form-error">{error}</p>}
      <div className="dialog-actions">
        <button className="button" type="button" disabled={pending} onClick={() => dialog.current?.close()}>Cancel</button>
        {stale
          ? <button className="button primary" type="button" onClick={() => { dialog.current?.close(); onRefresh(); }}>Refresh case evidence</button>
          : <button className="button primary" disabled={pending}>{pending ? "Checking…" : confirm}</button>}
      </div>
    </form>
  </dialog>;
}
