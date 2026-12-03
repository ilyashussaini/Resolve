import { Archive, ArrowUpRight, CreditCard, Package, Truck } from "lucide-react";
import { useEffect, useRef } from "react";
import { type Audit, type Case, type Source, type TimelineEntry, day, money, sourceNames, time } from "./model";

const sourceIcons = { orders: Package, payments: CreditCard, inventory: Archive, shipping: Truck };

export function SourceIcon({ source }: { source: Source }) {
  const Icon = sourceIcons[source];
  return <span className={`source-icon source-${source}`}><Icon size={15} aria-hidden="true" /></span>;
}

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
      <div><h2 id="timeline-heading">Evidence timeline</h2><p>{data.timeline.length} events from connected records</p></div>
      <span className="time-zone">UTC</span>
    </div>
    {[...groups].map(([date, events]) => <section className="timeline-group" key={date}>
      <h3>{date}</h3>
      <ol className="events">
        {events.map((entry) => {
          const flag = flagged?.mode === "refund" && entry.ref === `payments:${flagged.target}`;
          return <li key={`${entry.ref}-${entry.at}-${entry.title}`} className={flag ? "flagged-event" : ""}>
            <time className="mono event-time" dateTime={entry.at}>{time(entry.at)}</time>
            <SourceIcon source={entry.source} />
            <div className="event-copy"><strong>{entry.title}</strong>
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
    <div className="section-head"><div><h2>Source records</h2><p>Original payloads from each simulated integration</p></div></div>
    {(Object.keys(sourceNames) as Source[]).map((source) => <section className="source-section" key={source}>
      <div className="source-title"><SourceIcon source={source} /><h3>{sourceNames[source]}</h3>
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

export const outcomeNames = { executed: "Simulated refund executed", recorded: "Approval recorded", rejected: "Proposal rejected" };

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
      <details className="record"><summary>Evidence at review</summary><pre>{JSON.stringify(review.evidence_snapshot, null, 2)}</pre></details>
    </article>)}
  </section>;
}
