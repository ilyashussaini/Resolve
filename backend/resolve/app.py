from contextlib import asynccontextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Path as PathParam, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from psycopg import connect, IsolationLevel
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .engine import investigate
from .fixtures import RECORDS
from .sources import SOURCES, SimulatedPayments, Source, insert_record, records_for

OrderId = Annotated[str, PathParam(pattern=r"^ORD-[0-9]+$", max_length=24)]
ProposalId = Annotated[str, PathParam(pattern=r"^[0-9a-f]{24}$")]


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject"]
    actor: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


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
    for source, rows in RECORDS.items():
        for raw in rows:
            insert_record(db, source, raw)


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
    if open_findings:
        status = "Needs review" if any(item["certainty"] == "confirmed" for item in open_findings) else "Uncertain"
    else:
        status = "Reviewed" if audit else "Healthy"
    return {**case, "audit": audit, "status": status}


def create_app(database_url=None):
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

    app = FastAPI(title="Resolve", description="Synthetic transaction investigations and simulated reviews.",
                  lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])

    @app.get("/api/health")
    def health():
        with database() as db:
            db.execute("SELECT 1")
        return {"status": "ok", "environment": "simulation"}

    @app.get("/api/simulated/{source}")
    def source_records(source: Source, order_id: Annotated[str, Query(pattern=r"^ORD-[0-9]+$", max_length=24)]):
        with database(snapshot=True) as db:
            return {"source": source, "simulated": True, "order_id": order_id,
                    "records": records_for(db, source, order_id)}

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
                cases.append({key: case[key] for key in ("order_id", "buyer", "item", "status")}
                             | {"summary": summary})
            return cases

    @app.get("/api/cases/{order_id}")
    def get_case(order_id: OrderId):
        with database(snapshot=True) as db:
            return build_case(db, order_id, datetime.now(timezone.utc))

    @app.put("/api/cases/{order_id}/reviews/{proposal_id}")
    def review_case(order_id: OrderId, proposal_id: ProposalId, review: Review):
        with database() as db:
            # Serialize reviews for this order. The simulated refund and audit commit together.
            locked = db.execute(
                "SELECT 1 FROM source_record WHERE source = 'orders' AND record_id = %s FOR UPDATE",
                (order_id,),
            ).fetchone()
            if not locked:
                raise HTTPException(404, "Order was not found.")
            previous = db.execute(
                "SELECT payload FROM case_review WHERE order_id = %s AND proposal_id = %s",
                (order_id, proposal_id),
            ).fetchone()
            if previous:
                if previous["payload"]["decision"] != review.decision:
                    raise HTTPException(409, "This proposal already has a different review decision.")
                return previous["payload"]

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
                    receipt = SimulatedPayments().refund(db, order_id, proposal, now)
                    outcome = "executed"
            evidence = {row["ref"]: row["raw"] for rows in case["sources"].values() for row in rows}
            audit = {
                **review.model_dump(), "at": now.isoformat(), "order_id": order_id,
                "finding": current, "outcome": outcome, "receipt": receipt,
                "evidence_snapshot": {ref: evidence[ref] for ref in current["evidence"]},
            }
            db.execute(
                "INSERT INTO case_review (order_id, proposal_id, reviewed_at, payload) VALUES (%s, %s, %s, %s)",
                (order_id, proposal_id, now, Jsonb(audit)),
            )
            return audit

    static_dir = Path(os.environ.get("RESOLVE_STATIC_DIR", "frontend/dist"))
    if static_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=static_dir / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        def workspace():
            return FileResponse(static_dir / "index.html")

    return app


app = create_app()
