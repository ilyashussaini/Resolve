import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { AlertTriangle, ArrowUpRight, Check, CircleHelp, ClipboardCheck, Layers3, RotateCcw, Workflow } from "lucide-react";
import { AuditTrail, outcomeNames, SourceRecords, Timeline } from "./evidence";
import {
  type Case, type Decision, type Finding, type Proposal,
  day, money, request, sourceNames, statusClass,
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
        <div className="case-id"><Layers3 size={15} aria-hidden="true" /><span className="mono">{data.order_id}</span></div>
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
        {proposal && !reviewed && <Recommendation proposal={proposal} orderId={data.order_id}
          onReviewed={() => { onReviewed(); showAudit(); }} />}
      </div>;
    })}
    {data.audit.map((audit) => <div className="reviewed-note" key={audit.finding.proposal.id}>
      <ClipboardCheck size={20} aria-hidden="true" />
      <div><h3>{outcomeNames[audit.outcome]}</h3><p>{audit.finding.proposal.title}</p>
        <button className="text-button" onClick={showAudit}>View audit trail <ArrowUpRight size={13} aria-hidden="true" /></button>
      </div>
    </div>)}
    <div className="integration">
      <h3>Connected sources</h3>
      <ul>{Object.entries(sourceNames).map(([source, name]) => <li key={source}><span><i />{name}</span><small>Simulated</small></li>)}</ul>
    </div>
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

function Recommendation({ proposal, orderId, onReviewed }: {
  proposal: Proposal; orderId: string; onReviewed: () => void;
}) {
  const [decision, setDecision] = useState<Decision | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  const isRefund = proposal.mode === "refund";
  const Symbol = isRefund ? RotateCcw : Workflow;

  useEffect(() => {
    if (decision && dialog.current && !dialog.current.open) {
      dialog.current.showModal();
      dialog.current.querySelector("textarea")?.focus();
    }
  }, [decision]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!decision || pending) return;
    const form = new FormData(event.currentTarget);
    setPending(true);
    setError("");
    try {
      await request(`/api/cases/${orderId}/reviews/${proposal.id}`, {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision, actor: form.get("actor"), reason: form.get("reason") }),
      });
      dialog.current?.close();
      onReviewed();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "The review could not be saved.");
    } finally {
      setPending(false);
    }
  }

  return <section className="recommendation">
    <h4>Recommended action</h4>
    <div className="action-title"><span className="action-icon"><Symbol size={17} aria-hidden="true" /></span><h3>{proposal.title}</h3></div>
    {isRefund
      ? <dl className="action-data"><div><dt>Refund amount</dt><dd>{money(proposal.amount, proposal.currency)}</dd></div>
        <div><dt>Charge</dt><dd>{proposal.target}</dd></div></dl>
      : <p>Approval records a manual follow-up for this case.</p>}
    <div className="actions">
      <button className="button primary" onClick={() => setDecision("approve")}><Check size={16} aria-hidden="true" /> Approve</button>
      <button className="button" onClick={() => setDecision("reject")}>Reject</button>
    </div>
    <p className="action-context">{isRefund ? "Approval issues a simulated refund." : "The review decision is saved to the audit trail."}</p>
    <dialog ref={dialog} aria-labelledby={`review-${proposal.id}`} onClose={() => { setDecision(null); setError(""); }}
      onCancel={(event) => { if (pending) event.preventDefault(); }}>
      {decision && <form onSubmit={submit}>
        <h2 id={`review-${proposal.id}`}>{decision === "approve" ? "Approve resolution" : "Reject resolution"}</h2>
        <p>{proposal.title}{isRefund && ` · ${money(proposal.amount, proposal.currency)} · ${proposal.target}`}</p>
        <label>Reviewer<input name="actor" defaultValue="Demo reviewer" maxLength={80} required /></label>
        <label>Review reason<textarea name="reason" required maxLength={500} rows={3}
          placeholder="Summarize the evidence for your decision" /></label>
        {error && <p role="alert" className="form-error">{error}</p>}
        <div className="dialog-actions">
          <button className="button" type="button" disabled={pending} onClick={() => dialog.current?.close()}>Cancel</button>
          <button className="button primary" disabled={pending}>{pending ? "Saving…" : decision === "approve" ? "Confirm approval" : "Confirm rejection"}</button>
        </div>
      </form>}
    </dialog>
  </section>;
}
