# Resolve

Resolve is a local investigation workspace for support and operations teams. Enter an order ID to reconcile payments, orders, inventory, and carrier records, then review the proposed resolution against its evidence. The app uses synthetic records and simulated integrations.

## Run locally

Start Docker Desktop or Docker Engine with the Compose plugin, then run from the repository root:

```sh
docker compose up -d --build --wait
```

Open [the workspace](http://127.0.0.1:8000/) or [the API docs](http://127.0.0.1:8000/docs). The database is seeded on its first launch. Reviews survive app restarts. `docker compose down` stops the app and preserves the database volume. Set `RESOLVE_PORT` before startup to use a different local port.

## Demo cases

| Order | What to verify | Resolution |
| --- | --- | --- |
| `ORD-10482` | Maya Chen has two completed $129.00 captures and a failed attempt. The net excess is $129.00. | Approve the simulated refund of `PAY-89204`. The excess becomes $0.00 and the audit trail shows one refund receipt. |
| `ORD-10483` | Jordan Ellis paid $84.50 over 24 hours before investigation. Inventory is reserved and there is no pick or shipment. | Record approval of a manual fulfillment escalation. |
| `ORD-10484` | Alex Morgan's carrier scan says delivered, while the order system reports an exception on the same tracking code. | Approve or reject manual carrier verification. Delivery remains uncertain. |
| `ORD-10485` | Sam Rivera has a failed attempt followed by one completed charge, with matching shipment status. | Healthy control. |
| `ORD-10486` | Riley Brooks has two completed charges and a completed refund that reconciles the order balance. | Healthy control. |

Open a timeline event or a finding's **Supporting records** to inspect the original source payload. Review actions require a name and a reason. The **Audit trail** records the decision, the exact evidence at review time, and any simulated receipt.

![Duplicate charge investigation](docs/screenshots/investigation.png)

[Refund audit screenshot](docs/screenshots/refund-audit.png) · [Mobile workspace screenshot](docs/screenshots/mobile.png)

## How it works

1. FastAPI loads an order's independent source records from PostgreSQL in one consistent read snapshot. The four simulated APIs expose those same records individually, for example [payments for ORD-10482](http://127.0.0.1:8000/api/simulated/payments?order_id=ORD-10482). Replace `payments` with `orders`, `inventory`, or `shipping` to query those sources.
2. The engine matches exact order IDs and checks carrier tracking references against the order. It normalizes payment states and timestamps, then sorts events by UTC time and stable record references. Captured funds and completed, charge-linked refunds are reconciled in integer cents. A failed or pending payment contributes zero to the captured amount.
3. Rules produce findings, certainty, supporting source references, and proposals. A duplicate is eligible for automatic resolution only when two full-order captures have a clear ordering and no refund is pending or settled. A paid order missing a pick or shipment passes a 24-hour check. Conflicting delivery claims remain uncertain.
4. The server derives proposal IDs from the relevant source evidence. It locks the order row, rebuilds the case, and checks the proposal again before committing a decision. Approving a duplicate inserts a refund in the simulated payments source in the same transaction as the audit entry. Repeating the same decision returns the original receipt. A stale proposal or opposing decision returns HTTP 409.

`backend/resolve/engine.py` contains the rules. `sources.py` defines the payment normalization boundary and the simulated refund writer. A future Stripe test-mode adapter can map Stripe's charge and refund data to the same payment model. Remote execution will require a durable retry and reconciliation design across the PostgreSQL and provider transaction boundary.

## Run the checks

```sh
docker compose run --build --rm -T test
```

The backend suite uses a temporary PostgreSQL schema per API test. For browser tests, use a fresh Compose project so tests can approve and reject decisions against fresh fixture data. Node.js 22 and npm are required for the Playwright runner.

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

Use a new project name with a free port for another fresh browser run. GitHub Actions builds the Compose app, runs the PostgreSQL-backed suite, and runs Playwright against the live service.

## Limits and next steps

This is a local, single-reviewer demo. The reviewer name is self-reported. The simulated endpoints share one process and database, and the queue recomputes findings for a small set of orders. The rules support single-currency orders and one tracking reference per order. Fulfillment and delivery approvals record follow-up decisions for a human operator.

Next, connect Stripe in test mode and exercise provider retries and reconciliation. Add authenticated reviewer identities before sharing the workspace, then add integration health and source freshness to help reviewers distinguish missing records from delayed data.
