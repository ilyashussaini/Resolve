# Resolve

A customer reports two charges, but the order system shows one purchase. Resolve reconstructs the transaction across payments, orders, inventory and shipping, links discrepancies to source records, and lets a reviewer decide what to do.

**Public interactive demo:** deployment URL pending.

## Try the browser simulation

Open the duplicate-charge case, inspect the later capture, and approve the simulated refund. The audit records the decision. The ambiguous-refund case lets you investigate a reserved refund and record an evidence check. Decisions belong to the visitor's browser tab and survive reloads when session storage is available. **Reset demo** restores the synthetic cases.

Build and preview the same static site that Pages serves, using Node.js 22:

~~~sh
cd frontend
npm ci
npm run build:demo
npx vite preview --mode demo --outDir dist-demo
~~~

![Public simulation showing a duplicate charge and its recommended refund](docs/screenshots/public-demo.png)

[Mobile simulation showing a reserved refund](docs/screenshots/public-demo-mobile.png)

## Architecture

~~~mermaid
flowchart TD
  Visitor[Visitor] --> UI[React and TypeScript investigation workspace]
  UI -->|Public static build| Demo[Synthetic case snapshots and browser session state]
  UI -->|Full local build| API[FastAPI]
  API --> Engine[Deterministic Python investigation rules]
  API --> DB[(PostgreSQL evidence and audit)]
  API -->|Configured local integration| Stripe[Stripe test-mode SDK]
  Stripe -->|Signed webhook| API
~~~

Vite builds both frontend targets. Docker Compose runs the full local service and PostgreSQL. Only the static files in `frontend/dist-demo` are needed for the public simulation. Its refund actions update browser state. Authentication, locking, durable approvals and provider reconciliation run in the full local implementation.

## Deploy to Cloudflare Pages

1. In the Cloudflare dashboard open **Workers & Pages → Create application → Pages → Connect to Git**. Authorize Cloudflare’s GitHub integration for the Resolve repository, select the repository, and start setup. Cloudflare Pages supports private GitHub repositories.
2. Choose `main` as the production branch once the demo changes are merged. Use **None** for the framework preset, `frontend` for the root directory, `npm run build:demo` for the build command and `dist-demo` for the output directory.
3. Set `NODE_VERSION` to `22` for production and preview builds. Leave application secrets and bindings empty. Choose **Save and Deploy** on the Free plan.
4. Open the assigned `pages.dev` address. In your browser’s Network panel, confirm the document response includes `Content-Security-Policy` with `connect-src 'none'`. Approve and reset the simulated duplicate refund and verify that loading and using the demo makes only same-origin asset requests. Open `/?order=ORD-10487` on a phone and record a simulated evidence check. Replace the README placeholder with the verified address.

[Cloudflare Pages build settings](https://developers.cloudflare.com/pages/configuration/build-configuration/) · [Publication audit](docs/publication-audit.md)

## Run locally

Start Docker Desktop or Docker Engine with the Compose plugin, then run from the repository root:

```sh
docker compose up -d --build --wait
```

Open [the workspace](http://127.0.0.1:8000/) or [the API docs](http://127.0.0.1:8000/docs). The database is seeded on its first launch. Reviews survive app restarts. `docker compose down` stops the app and preserves the database volume. Set `RESOLVE_PORT` before startup to use a different local port.

## Stripe test mode

The native sandbox acceptance case reconciled two $129 captures to one $129 refund and $129 net collected. The authenticated approval completed in Microsoft Edge, and Stripe independently confirmed the receipt.

Configure the server-side test key, webhook signing secret and reviewer credentials using local masked prompts. Then seed two sandbox payments for one checkout and follow the refund through its provider receipt. [Setup and walkthrough](docs/stripe-test-mode.md)

## Synthetic cases

| Order | What to verify | Resolution |
| --- | --- | --- |
| `ORD-10482` | Maya Chen has two completed $129.00 captures and a failed attempt. The net excess is $129.00. | Approve the simulated refund of `PAY-89204`. The excess becomes $0.00 and the audit trail shows one refund receipt. |
| `ORD-10483` | Jordan Ellis paid $84.50 over 24 hours before investigation. Inventory is reserved and there is no pick or shipment. | Record approval of a manual fulfillment escalation. |
| `ORD-10484` | Alex Morgan's carrier scan says delivered, while the order system reports an exception on the same tracking code. | Approve or reject manual carrier verification. Delivery remains uncertain. |
| `ORD-10485` | Sam Rivera has a failed attempt followed by one completed charge, with matching shipment status. | Healthy control. |
| `ORD-10486` | Riley Brooks has two completed charges and a completed refund that reconciles the order balance. | Healthy control. |
| `ORD-10487` (public simulation) | The approved duplicate refund timed out and its receipt remains unverified after the retry window. | Record a simulated evidence check. The refund stays reserved. |

Open a timeline event or a finding's **Supporting records** to inspect its source evidence. In the full local workspace, reviews require a server-authenticated reviewer and a reason. The local simulated demo prefills its public demo login. The **Audit trail** records the decision, the exact evidence at review time, and any simulated receipt.

![Duplicate charge investigation](docs/screenshots/investigation.png)

[Refund audit screenshot](docs/screenshots/refund-audit.png) · [Mobile workspace screenshot](docs/screenshots/mobile.png)

## How it works

1. FastAPI loads an order's independent source records from PostgreSQL under an order lock for a case review. The queue reads a consistent snapshot of the last synchronized records. The four simulated APIs expose those same records individually, for example [payments for ORD-10482](http://127.0.0.1:8000/api/simulated/payments?order_id=ORD-10482). Replace `payments` with `orders`, `inventory`, or `shipping` to query those sources.
2. The engine matches exact order IDs and checks carrier tracking references against the order. It normalizes payment states and timestamps, then sorts events by UTC time and stable record references. Captured funds and completed, charge-linked refunds are reconciled in integer cents. A failed or pending payment contributes zero to the captured amount.
3. Rules produce findings, certainty, supporting source references, and proposals. A duplicate is eligible for automatic resolution only when distinct payment identities settled the same checkout obligation in full, have reliable and distinct capture times, and no refund is pending or settled. A paid order missing a pick or shipment passes a 24-hour check. Conflicting delivery claims remain uncertain.
4. The server derives proposal IDs from the relevant source evidence. It locks the order row, rebuilds the case, and checks the proposal again before committing a decision. Approving a duplicate inserts a refund in the simulated payments source in the same transaction as the audit entry. Repeating the same decision returns the original receipt. A stale proposal or opposing decision returns HTTP 409.

`backend/resolve/engine.py` contains the rules. `sources.py` defines the payment normalization boundary and the simulated refund writer. The Stripe gateway fetches each registered PaymentIntent, paginates charges and refunds, and stores allowlisted evidence. External approvals and request keys commit before submission. Signed events and authenticated retries reconcile pending outcomes.

## Run the checks

```sh
docker compose run --build --rm -T test
```

The backend suite uses a temporary PostgreSQL schema per API test. For browser tests, use a fresh Compose project so tests can approve and reject decisions against fresh fixture data. Node.js 22 and npm are required for the Playwright runner. Run the suite in a clean shell with the four Stripe/reviewer variables unset. The tests use generated credentials, real PostgreSQL, and controlled provider responses.

PowerShell:

```powershell
$env:RESOLVE_PORT = '8001'
$env:RESOLVE_URL = 'http://127.0.0.1:8001'
docker compose -p resolve-browser up -d --build --wait
npm.cmd --prefix frontend ci
Push-Location frontend
npx.cmd playwright install chromium
npm.cmd test
Pop-Location
```

Bash:

```sh
RESOLVE_PORT=8001 docker compose -p resolve-browser up -d --build --wait
cd frontend
npm ci
npx playwright install chromium
RESOLVE_URL=http://127.0.0.1:8001 npm test
```

Run the standalone demo suite from `frontend`:

~~~sh
npm run build:demo
npx playwright test --config playwright.demo.config.ts
~~~

Use a new project name with a free port for another fresh local application browser run. GitHub Actions builds the Compose app, runs the PostgreSQL-backed suite, and runs Playwright against the live service.

## Limits and next steps

This loopback demo has one configured reviewer, one tracking reference per order, and a small queue. The integration supports registered Stripe test payments. Fulfillment and delivery actions remain manual follow-ups. A production deployment would need managed reviewer identities, TLS and operational monitoring for unresolved provider outcomes.

## Engineering evaluation

Across 10,000 synthetic orders, micro F1 was 0.957 for Resolve and 0.489 for the baseline. Resolve correctly identified all 500 eligible refunds with zero incorrect executable recommendations. It flagged 500 legitimate returns for balance review. Warm engine latency was 24.2 µs median and 44.5 µs p95.

With the pinned backend dependencies installed, reproduce the 100, 1,000 and 10,000 order runs with `python benchmarks/run.py --seed 482 --sizes 100 1000 10000`.

The [seeded benchmark](benchmarks/README.md) compares Resolve with a payment-total and status baseline. It includes per-category accuracy, refund eligibility, timing samples and the healthy cases that produced false alarms. [Recovery tests and concurrency tradeoffs](docs/reliability.md) describe the controlled provider failures. The [native Stripe acceptance record](docs/stripe-test-mode.md#native-stripe-acceptance-record) documents the separate sandbox transaction.
