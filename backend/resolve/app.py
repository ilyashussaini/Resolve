from contextlib import asynccontextmanager
from datetime import datetime, timezone
import os
from uuid import uuid4

from pathlib import Path
from typing import Annotated, Literal

import stripe
from fastapi import Depends, FastAPI, HTTPException, Request, Path as PathParam, Query
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from psycopg import connect, IsolationLevel
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .engine import investigate
from .fixtures import RECORDS
from .sources import SOURCES, SimulatedPayments, Source, install_source_guards, insert_record, records_for
from .stripe_gateway import StripeGateway, StripeUnavailable
from .resolutions import (demo_login, lock_order, pending_reviews, refresh_receipts, reviewer, settle, sync_payments)

Credentials = Annotated[HTTPBasicCredentials | None, Depends(HTTPBasic(auto_error=False))]
OrderId = Annotated[str, PathParam(pattern=r"^ORD-[0-9]+$", max_length=24)]
ProposalId = Annotated[str, PathParam(pattern=r"^[0-9a-f]{24}$")]


class ReconciliationNote(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Review(ReconciliationNote):
    decision: Literal["approve", "reject"]


def initialize(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS source_record (
            source text NOT NULL CHECK (source IN ('orders', 'payments', 'inventory', 'shipping')),
            record_id text NOT NULL,
            order_id text NOT NULL,
            payload jsonb NOT NULL,
            PRIMARY KEY (source, record_id)
        )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS record_lookup ON source_record (order_id, source)")
    db.execute("""
        CREATE TABLE IF NOT EXISTS case_review (
            order_id text NOT NULL,
            proposal_id text NOT NULL,
            reviewed_at timestamptz NOT NULL,
            payload jsonb NOT NULL,
            PRIMARY KEY (order_id, proposal_id)
        )
    """)
    db.execute("CREATE TABLE IF NOT EXISTS stripe_webhook (event_id text PRIMARY KEY)")
    for source, rows in RECORDS.items():
        for raw in rows:
            insert_record(db, source, raw)
    install_source_guards(db)


def build_case(db, order_id, as_of):
    sources = {source: records_for(db, source, order_id) for source in SOURCES}
    if not sources["orders"]:
        raise HTTPException(404, "Order was not found in the simulated order system.")
    case = investigate(sources, as_of)
    audit = [row["payload"] for row in db.execute(
        "SELECT payload FROM case_review WHERE order_id = %s ORDER BY reviewed_at DESC, proposal_id",
        (order_id,),
    )]
    reviewed = {review["finding"]["proposal"]["id"] for review in audit}
    open_findings = [item for item in case["findings"]
                     if not item["proposal"] or item["proposal"]["id"] not in reviewed]
    if any(review["outcome"] in ("pending", "operator_investigation") for review in audit):
        status = "Needs review"
    elif open_findings:
        status = "Needs review" if any(item["certainty"] == "confirmed" for item in open_findings) else "Uncertain"
    else:
        status = "Reviewed" if audit else "Healthy"
    payment_source = sources["orders"][0].get("payment_source", "simulated")
    return {**case, "audit": audit, "status": status, "payment_source": payment_source,
            "demo_login": demo_login() and payment_source == "simulated"}


def create_app(database_url=None, stripe_gateway=None):
    def gateway():
        return stripe_gateway if stripe_gateway is not None else StripeGateway()

    def database(*, snapshot=False):
        db = connect(database_url or os.environ["DATABASE_URL"], row_factory=dict_row)
        if snapshot:
            db.isolation_level = IsolationLevel.REPEATABLE_READ
            db.read_only = True
        return db

    @asynccontextmanager
    async def lifespan(_app):
        with database() as db:
            initialize(db)
        yield

    app = FastAPI(title="Resolve", description="Synthetic order investigations with simulated or Stripe test-mode payments.",
                  lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])

    @app.exception_handler(StripeUnavailable)
    async def unavailable(_request, _error):
        return JSONResponse({"detail": "Stripe test evidence is unavailable. Check local configuration and retry."},
                            status_code=503)

    @app.get("/api/health")
    def health():
        with database() as db:
            db.execute("SELECT 1")
        return {"status": "ok", "environment": "sandbox"}

    @app.get("/api/simulated/{source}")
    def source_records(source: Source, order_id: Annotated[str, Query(pattern=r"^ORD-[0-9]+$", max_length=24)]):
        with database(snapshot=True) as db:
            return {"source": source, "simulated": True, "order_id": order_id,
                    "records": [r for r in records_for(db, source, order_id)
                                if r.get("provider") != "stripe_test"]}

    @app.get("/api/cases")
    def list_cases(q: Annotated[str, Query(max_length=100)] = ""):
        with database(snapshot=True) as db:
            orders = db.execute("SELECT payload FROM source_record WHERE source = 'orders' ORDER BY order_id")
            as_of = datetime.now(timezone.utc)
            cases = []
            for row in orders:
                order = row["payload"]
                if q.strip().casefold() not in f"{order['order_id']} {order['buyer']} {order['item']}".casefold():
                    continue
                case = build_case(db, order["order_id"], as_of)
                findings = case["findings"]
                summary = findings[0]["title"] if findings else "No discrepancies"
                if not findings and case["audit"]:
                    summary = case["audit"][0]["finding"]["title"]
                if any(review["outcome"] == "pending" for review in case["audit"]):
                    summary = "Awaiting Stripe refund confirmation"
                if any(review["outcome"] == "operator_investigation" for review in case["audit"]):
                    summary = "Refund needs operator investigation"
                cases.append({key: case[key] for key in ("order_id", "buyer", "item", "status")}
                             | {"summary": summary})
            return cases

    @app.get("/api/cases/{order_id}")
    def get_case(order_id: OrderId):
        with database() as db:
            order = lock_order(db, order_id)
            if order.get("payment_source") == "stripe_test":
                rows = sync_payments(db, order, gateway())
                refresh_receipts(db, order_id, rows)
            return build_case(db, order_id, datetime.now(timezone.utc))

    @app.put("/api/cases/{order_id}/reviews/{proposal_id}")
    def review_case(order_id: OrderId, proposal_id: ProposalId, review: Review, credentials: Credentials):
        with database() as db:
            order = lock_order(db, order_id)
            external = order.get("payment_source") == "stripe_test"
            actor = reviewer(credentials, external)
            previous = db.execute(
                "SELECT payload FROM case_review WHERE order_id = %s AND proposal_id = %s",
                (order_id, proposal_id),
            ).fetchone()
            if previous:
                if previous["payload"]["decision"] != review.decision:
                    raise HTTPException(409, "This proposal already has a different review decision.")
                return previous["payload"]

            if external:
                rows = sync_payments(db, order, gateway())
                refresh_receipts(db, order_id, rows)
            now = datetime.now(timezone.utc)
            case = build_case(db, order_id, now)
            current = next((item for item in case["findings"]
                            if item["proposal"] and item["proposal"]["id"] == proposal_id), None)
            if not current:
                raise HTTPException(409, "The source evidence has changed. Refresh the case before reviewing.")
            proposal = current["proposal"]
            receipt = None
            outcome = "rejected"
            if review.decision == "approve":
                outcome = "recorded"
                if proposal["mode"] == "refund":
                    if external:
                        if pending_reviews(db, order_id):
                            raise HTTPException(409, "An approved refund still needs reconciliation.")
                        outcome = "pending"
                    else:
                        receipt = SimulatedPayments().refund(db, order_id, proposal, now)
                        outcome = "executed"
            evidence = {row["ref"]: row["raw"] for rows in case["sources"].values() for row in rows}
            audit = {
                **review.model_dump(), "actor": actor, "at": now.isoformat(), "order_id": order_id,
                "finding": current, "outcome": outcome, "receipt": receipt,
                "evidence_snapshot": {ref: evidence[ref] for ref in current["evidence"]},
            }
            if outcome == "pending":
                audit["idempotency_key"] = f"resolve-{uuid4().hex}"
            db.execute(
                "INSERT INTO case_review (order_id, proposal_id, reviewed_at, payload) VALUES (%s, %s, %s, %s)",
                (order_id, proposal_id, now, Jsonb(audit)),
            )
        if outcome == "pending":
            return settle(database, gateway(), order_id, proposal_id, build_case)
        return audit

    @app.post("/api/cases/{order_id}/reviews/{proposal_id}/reconcile")
    def reconcile(order_id: OrderId, proposal_id: ProposalId, credentials: Credentials,
                  note: ReconciliationNote | None = None):
        actor = reviewer(credentials, external=True)
        return settle(database, gateway(), order_id, proposal_id, build_case,
                      actor=actor, reason=note.reason if note else None)

    async def raw_body(request: Request):
        return await request.body()

    @app.post("/api/stripe/webhook")
    def webhook(request: Request, body: Annotated[bytes, Depends(raw_body)]):
        secret = os.getenv("STRIPE_WEBHOOK_SECRET")
        if not secret:
            raise HTTPException(503, "Webhook signing is not configured.")
        try:
            event = stripe.Webhook.construct_event(body, request.headers.get("stripe-signature", ""), secret).to_dict()
        except (ValueError, KeyError, stripe.SignatureVerificationError):
            raise HTTPException(400, "Invalid Stripe event or signature.") from None
        if event.get("livemode") is not False:
            raise HTTPException(400, "Only test events are accepted.")
        if not event["type"].startswith(("charge.", "refund.", "payment_intent.")):
            return {"received": True}
        obj = event["data"]["object"]
        intent = obj["id"] if obj["object"] == "payment_intent" else obj.get("payment_intent")
        charge = obj["id"] if obj["object"] == "charge" else obj.get("charge")
        with database() as db:
            if not db.execute("INSERT INTO stripe_webhook VALUES (%s) ON CONFLICT DO NOTHING RETURNING event_id",
                              (event["id"],)).fetchone():
                return {"received": True}
            registered = db.execute("""SELECT order_id FROM source_record WHERE source='orders'
                AND payload->>'payment_source'='stripe_test' AND
                ((payload->'stripe_intents') ? %s OR order_id IN
                 (SELECT order_id FROM source_record WHERE source='payments' AND record_id=%s))""",
                (intent, charge)).fetchall()
            for match in registered:
                order = lock_order(db, match["order_id"])
                rows = sync_payments(db, order, gateway())
                refresh_receipts(db, order["order_id"], rows)
        return {"received": True}

    static_dir = Path(os.environ.get("RESOLVE_STATIC_DIR", "frontend/dist"))
    if static_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=static_dir / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        def workspace():
            return FileResponse(static_dir / "index.html")

    return app


app = create_app()
