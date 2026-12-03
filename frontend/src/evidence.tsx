import { Archive, ArrowUpRight, CreditCard, Package, Truck } from "lucide-react";
import { useEffect, useRef } from "react";
import { type Audit, type Case, type Source, type TimelineEntry, day, money, publicDemo, sourceNames, time } from "./model";

const sourceIcons = { orders: Package, payments: CreditCard, inventory: Archive, shipping: Truck };

export function SourceIcon({ source }: { source: Source }) {
  const Icon = sourceIcons[source];
  return <span className={`source-icon source-${source}`}><Icon size={15} aria-hidden="true" /></span>;
}

const lanes: Source[] = ["orders", "payments", "inventory", "shipping"];
const laneX = (source: Source) => 10 + lanes.indexOf(source) * 20;

export function Timeline({ data, openRecord }: { data: Case; openRecord: (ref: string) => void }) {
  const flagged = data.findings.find((finding) => finding.proposal?.mode === "refund")?.proposal;
  const groups = new Map<string, TimelineEntry[]>();
  for (const entry of data.timeline) {
    const date = day(entry.at);
    const events = groups.get(date) ?? [];
    events.push(entry);
    groups.set(date, events);
  }
  return <section aria-labelledby="timeline-heading" className="evidence">
    <div className="section-head">
      <div><h2 id="timeline-heading">Transaction reconstruction</h2><p>{data.timeline.length} events in UTC order</p></div>
      <span className="time-zone">UTC</span>
    </div>
    <div className="lane-key" aria-label="Source lanes">{lanes.map((source, i) => <span key={source}><b>{i + 1}</b>{sourceNames[source]}</span>)}</div>
    {[...groups].map(([date, events]) => <section className="timeline-group" key={date}>
      <h3>{date}</h3>
      <ol className="events">
        {events.map((entry, index) => {
          const x = laneX(entry.source);
          const prev = laneX(events[index - 1]?.source ?? entry.source);
          const flag = flagged?.mode === "refund" && entry.ref === `payments:${flagged.target}`;
          return <li key={`${entry.ref}-${entry.at}-${entry.title}`} className={flag ? "flagged-event" : ""}>
            <time className="mono event-time" dateTime={entry.at}>{time(entry.at)}</time>
            <svg className="trace" viewBox="0 0 80 64" preserveAspectRatio="none" aria-hidden="true">
              {lanes.map(source => <path key={source} d={`M${laneX(source)} 0v64`} stroke="#d6dce4" />)}
              <path d={`M${prev} 0 V8 L${x} 26 V64`} fill="none" stroke="currentColor" strokeWidth="1.5" />
              <circle cx={x} cy="32" r="7" fill="currentColor" /><text x={x} y="35" textAnchor="middle" fill="white" fontSize="9">{lanes.indexOf(entry.source)+1}</text>
            </svg>
            <div className="event-copy"><strong>{entry.title}{flag && <small className="exception-label">Excess capture</small>}</strong>
              <span>{sourceNames[entry.source]}{entry.detail && ` · ${entry.detail}`}</span>
            </div>
            {entry.amount !== null && <span className="mono event-amount">{money(entry.amount, data.totals.currency)}</span>}
            <button className="icon-button record-link" aria-label={`Inspect ${entry.title} from ${sourceNames[entry.source]}`}
              title="Inspect source record" onClick={() => openRecord(entry.ref)}><ArrowUpRight size={16} aria-hidden="true" /></button>
          </li>;
        })}
      </ol>
    </section>)}
  </section>;
}

export function SourceRecords({ data, selection }: { data: Case; selection: { ref: string } | null }) {
  const selected = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    if (!selected.current) return;
    selected.current.open = true;
    selected.current.querySelector("summary")?.focus({ preventScroll: true });
    selected.current?.scrollIntoView({ block: "nearest" });
  }, [selection]);

  return <section className="evidence">
    <div className="section-head"><div><h2>Source records</h2><p>Evidence used to reconstruct this transaction</p></div></div>
    {(Object.keys(sourceNames) as Source[]).map((source) => <section className="source-section" key={source}>
      <div className="source-title"><SourceIcon source={source} /><h3>{sourceNames[source]} · {source === "payments" && data.payment_source === "stripe_test" ? "Stripe test mode" : "Simulated"}</h3>
        <span className="records-count">{data.sources[source].length} records</span></div>
      {data.sources[source].length === 0 && <p className="source-empty">No records returned for this order.</p>}
      {data.sources[source].map((record) => <details key={record.ref}
        className="record" ref={record.ref === selection?.ref ? selected : undefined}>
        <summary className="mono">{record.id}</summary>
        <pre>{JSON.stringify(record.raw, null, 2)}</pre>
      </details>)}
    </section>)}
  </section>;
}

export const outcomeNames = {
  executed: "Simulated refund executed", recorded: "Approval recorded", rejected: "Proposal rejected",
  operator_investigation: "Refund requires investigation",
  pending: "Awaiting Stripe confirmation", provider_failed: "Stripe test refund failed",
  stripe_refunded: "Stripe test refund confirmed", stale: "Approved evidence changed",
};

export function AuditTrail({ audit }: { audit: Audit[] }) {
  return <section className="evidence">
    <div className="section-head"><div><h2>Audit trail</h2><p>Decisions and the evidence they were based on</p></div></div>
    {!audit.length && <p className="empty-line">No review decisions for this case yet.</p>}
    {audit.map((review) => <article className="audit-entry" key={review.finding.proposal.id}>
      <time className="mono" dateTime={review.at}>{day(review.at)} · {time(review.at)} UTC</time>
      <h3>{outcomeNames[review.outcome]}</h3>
      <p>{review.finding.proposal.title} · {review.actor}</p>
      <blockquote>{review.reason}</blockquote>
      {review.receipt && <p>Receipt <code>{review.receipt}</code></p>}
      {review.reconciliation_checks?.map((check, index) => <div key={index}>
        <h4>{publicDemo ? "Simulated evidence check recorded" : "Provider evidence checked"}</h4>
        <p>{day(check.at)} · {time(check.at)} UTC · {check.actor} · {check.outcome === "provider_unavailable" ? "Provider unavailable" : outcomeNames[check.outcome]}</p>
        <blockquote>{check.reason}</blockquote>
      </div>)}
      <details className="record"><summary>Evidence at review</summary><pre>{JSON.stringify(review.evidence_snapshot, null, 2)}</pre></details>
    </article>)}
  </section>;
}
