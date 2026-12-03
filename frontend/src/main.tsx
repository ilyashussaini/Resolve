import { useEffect, useRef, useState, type FormEvent } from "react";
import { ArrowRight, ChevronRight, Search } from "lucide-react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/inter";
import { type Case, type QueueEntry, publicDemo, request, statusClass } from "./model";
import { CaseWorkspace } from "./workspace";
import { resetDemo } from "./demo";
import "./style.css";

function selectedOrder() {
  return new URLSearchParams(window.location.search).get("order");
}

function App() {
  const [queue, setQueue] = useState<QueueEntry[]>([]);
  const [active, setActive] = useState(selectedOrder);
  const [caseState, setCase] = useState<Case | null>(null);
  const [query, setQuery] = useState("");
  const [attentionOnly, setAttentionOnly] = useState(false);
  const [queueError, setQueueError] = useState("");
  const [caseError, setCaseError] = useState("");
  const [loadingQueue, setLoadingQueue] = useState(true);
  const [reload, setReload] = useState(0);
  const navigateToCase = useRef(false);
  const queueRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const current = caseState?.order_id === active ? caseState : null;

  function selectOrder(orderId: string) {
    if (orderId === active) return;
    const url = new URL(window.location.href);
    url.searchParams.set("order", orderId);
    window.history.pushState(null, "", url);
    navigateToCase.current = true;
    setCaseError("");
    setActive(orderId);
  }

  useEffect(() => {
    const onBack = () => {
      setCaseError("");
      setActive(selectedOrder() ?? queue[0]?.order_id ?? null);
    };
    window.addEventListener("popstate", onBack);
    return () => window.removeEventListener("popstate", onBack);
  }, [queue]);

  useEffect(() => {
    const controller = new AbortController();
    request<QueueEntry[]>("/api/cases", { signal: controller.signal }).then((entries) => {
      setQueue(entries);
      setQueueError("");
      setActive((existing) => existing ?? entries[0]?.order_id ?? null);
    }).catch((error) => {
      if (!controller.signal.aborted) setQueueError(error.message);
    }).finally(() => {
      if (!controller.signal.aborted) setLoadingQueue(false);
    });
    return () => controller.abort();
  }, [reload]);

  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    request<Case>(`/api/cases/${encodeURIComponent(active)}`, { signal: controller.signal })
      .then(setCase)
      .catch((error) => {
        if (!controller.signal.aborted) setCaseError(error.message);
      });
    return () => controller.abort();
  }, [active, reload]);

  useEffect(() => {
    if (!current || !navigateToCase.current) return;
    navigateToCase.current = false;
    document.getElementById("case-heading")?.focus({ preventScroll: true });
    if (window.matchMedia("(max-width: 700px)").matches) {
      document.getElementById("case-sheet")?.scrollIntoView({ block: "start" });
    }
  }, [current]);

  const needsAttention = (item: QueueEntry) => item.status === "Needs review" || item.status === "Uncertain";
  const visible = queue.filter((item) =>
    (!attentionOnly || needsAttention(item)) &&
    `${item.order_id} ${item.buyer} ${item.item} ${item.summary}`.toLowerCase().includes(query.trim().toLowerCase()),
  );

  useEffect(() => {
    const list = listRef.current;
    const selected = list?.querySelector('[aria-current="true"]');
    if (!list || !selected) return;
    const bounds = list.getBoundingClientRect();
    const item = selected.getBoundingClientRect();
    if (item.right > bounds.right) list.scrollLeft += item.right - bounds.right;
    else if (item.left < bounds.left) list.scrollLeft += item.left - bounds.left;
  }, [active, queue, query, attentionOnly]);

  function submitSearch(event: FormEvent) {
    event.preventDefault();
    const exact = query.trim().toUpperCase();
    if (/^ORD-[0-9]+$/.test(exact)) selectOrder(exact);
    else if (visible.length === 1) selectOrder(visible[0].order_id);
  }

  function refresh() {
    setCaseError("");
    setReload((value) => value + 1);
  }

  return <>
    <a className="skip-link" href="#case-sheet">Skip to case</a>
    <header className="app-bar">
      <div className="brand"><span className="brand-mark"></span>Resolve</div>
      <span className="app-context">Transaction investigations</span>
      {publicDemo ? <nav className="demo-tools" aria-label="Public demo">
        <span>Public simulation</span>
        <a href="https://github.com/ilyashussaini/Resolve">GitHub</a>
        <button type="button" onClick={() => {
          if (window.confirm("Reset this demo? Your local decisions and investigation notes will be cleared.")) {
            resetDemo();
            window.location.assign(window.location.pathname);
          }
        }}>Reset demo</button>
      </nav> : <span className="sandbox">{current?.payment_source === "stripe_test" ? "Stripe test payments" : "Sandbox workspace"}</span>}
    </header>
    <div className="layout">
      <aside className="queue" aria-label="Investigation queue">
        <div className="queue-top">
          <h2>Investigations</h2>
          <form className="search" onSubmit={submitSearch} role="search" aria-label="Find an investigation">
            <Search size={17} aria-hidden="true" />
            <input ref={queueRef} aria-label="Search investigations" placeholder="Order or customer"
              type="search" value={query} onChange={(event) => setQuery(event.target.value)} maxLength={100} />
            <button className="icon-button" type="submit" aria-label="Find order" title="Find order">
              <ArrowRight size={16} aria-hidden="true" />
            </button>
          </form>
          <div className="queue-filters" role="group" aria-label="Filter investigations">
            <button aria-pressed={!attentionOnly} onClick={() => setAttentionOnly(false)}>All <span>{queue.length}</span></button>
            <button aria-pressed={attentionOnly} onClick={() => setAttentionOnly(true)}>Needs attention <span>{queue.filter(needsAttention).length}</span></button>
          </div>
        </div>
        {loadingQueue && <p className="queue-state" role="status">Loading investigations…</p>}
        {queueError && <div className="queue-state" role="alert">{queueError} <button className="text-button" onClick={refresh}>Retry</button></div>}
        {!loadingQueue && !queueError && !visible.length && <p className="queue-state" role="status">No matching orders.</p>}
        <ul className="queue-list" ref={listRef}>
          {visible.map((item) => <li key={item.order_id}>
            <button className="queue-item" aria-current={active === item.order_id ? "true" : undefined}
              onClick={() => selectOrder(item.order_id)}>
              <span className="queue-line"><span className="mono">{item.order_id}</span><span className="queue-buyer">{item.buyer}</span></span>
              <span className="queue-summary">{item.summary}</span>
              <span className="queue-line"><span className={`queue-status status-${statusClass[item.status]}`}>{item.status}</span><ChevronRight size={15} aria-hidden="true" /></span>
            </button>
          </li>)}
        </ul>
        <div className="queue-footer"><span className="connection-dot" /> Synthetic records</div>
      </aside>
      <main id="case-sheet" className="case-sheet" tabIndex={-1}>
        {caseError ? <div className="page-state" role="alert"><h1>Case unavailable</h1><p>{caseError}</p>
          <button className="button" onClick={() => queueRef.current?.focus()}>Search orders</button>{" "}
          <button className="button" onClick={refresh}>Retry</button></div>
          : current ? <CaseWorkspace key={current.order_id} data={current} onReviewed={refresh} />
            : <div className="page-state" role="status">{active || loadingQueue ? "Loading evidence…" : "Select an investigation."}</div>}
      </main>
    </div>
  </>;
}

createRoot(document.getElementById("root")!).render(<App />);
