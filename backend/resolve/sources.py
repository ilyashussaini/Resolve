"""Simulator storage and the payment-provider normalization boundary."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal, Protocol

from psycopg.types.json import Jsonb

from .fixtures import RECORDS

Source = Literal["orders", "payments", "inventory", "shipping"]
SOURCES = ("orders", "payments", "inventory", "shipping")


def utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("Source timestamps must include an offset")
    return parsed.astimezone(timezone.utc)


def record_id(source, raw):
    if source == "shipping":
        return f"{raw['tracking_code']}/{raw['scanned_at']}"
    return raw[{"orders": "order_id", "payments": "payment_id", "inventory": "reservation_id"}[source]]


def reference(source, raw):
    return f"{source}:{record_id(source, raw)}"


def records_for(db, source: Source, order_id: str):
    return [row["payload"] for row in db.execute(
        """SELECT payload FROM source_record
           WHERE source = %s AND order_id = %s ORDER BY record_id""",
        (source, order_id),
    )]


def insert_record(db, source, raw):
    db.execute(
        """INSERT INTO source_record (source, record_id, order_id, payload)
           VALUES (%s, %s, %s, %s) ON CONFLICT (source, record_id) DO NOTHING""",
        (source, record_id(source, raw), raw["order_id"], Jsonb(raw)),
    )


def install_source_guards(db):
    # Coordinate direct SQL writes, provider refreshes and simulation writes with review_case's order lock.
    db.execute("""
        CREATE OR REPLACE FUNCTION lock_source_order() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE owner text;
        BEGIN
            IF TG_OP = 'UPDATE' AND (OLD.order_id, OLD.record_id, OLD.source)
                                    <> (NEW.order_id, NEW.record_id, NEW.source) THEN
                RAISE EXCEPTION 'Source record identity cannot be reassigned';
            END IF;
            IF TG_OP = 'DELETE' THEN owner := OLD.order_id; ELSE owner := NEW.order_id; END IF;
            IF COALESCE(NEW.source, OLD.source) <> 'orders' THEN
                PERFORM 1 FROM source_record WHERE source = 'orders' AND record_id = owner FOR UPDATE;
                IF NOT FOUND THEN RAISE EXCEPTION 'Missing parent order'; END IF;
            END IF;
            IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
            RETURN NEW;
        END $$
    """)
    db.execute("""
        CREATE OR REPLACE TRIGGER lock_source_order
        BEFORE INSERT OR UPDATE OR DELETE ON source_record
        FOR EACH ROW EXECUTE FUNCTION lock_source_order()
    """)
    # Upgrade only exact original fixtures. Preserve source edits and the evidence behind historic decisions.
    added = {"captured_at", "obligation_id", "payment_identity"}
    for source in ("orders", "payments"):
        for row in RECORDS[source]:
            legacy = {key: value for key, value in row.items() if key not in added}
            if legacy != row:
                db.execute("""
                    UPDATE source_record SET payload = %s
                    WHERE source = %s AND record_id = %s AND payload = %s AND NOT EXISTS (
                        SELECT 1 FROM case_review WHERE order_id = source_record.order_id
                    )
                """, (Jsonb(row), source, record_id(source, row), Jsonb(legacy)))


@dataclass(frozen=True)
class Payment:
    id: str
    kind: str
    state: str
    cents: int
    currency: str
    at: datetime
    charge_id: str | None
    captured_at: datetime | None
    identity: str | None
    obligation: str | None

class PaymentAdapter(Protocol):
    def normalize(self, raw: dict) -> Payment: ...


class SimulatedPayments:
    def normalize(self, raw: dict) -> Payment:
        cents = raw["value_minor"]
        if type(cents) is not int or cents <= 0:
            raise ValueError("Payment amount must be positive integer cents")
        kind = raw["kind"]
        if kind not in {"charge", "refund"}:
            raise ValueError("Unknown payment kind")
        state = {"succeeded": "completed", "failed": "failed", "processing": "pending",
                 "canceled": "failed"}[raw["state"]]
        captured = raw.get("captured_at") if kind == "charge" and state == "completed" else None
        captured_at = utc(captured) if captured else None
        return Payment(raw["payment_id"], kind, state, cents, raw["currency_code"].upper(),
                       captured_at or utc(raw.get("occurred_at") or raw["updated_at"]), raw.get("charge_id"),
                       captured_at, raw.get("payment_identity"), raw.get("obligation_id"))

    def refund(self, db, order_id, proposal, now):
        # The proposal digest is the simulator's idempotency key and receipt ID.
        refund_id = f"REF-{proposal['id']}"
        payload = {
            "payment_id": refund_id, "order_id": order_id, "kind": "refund",
            "charge_id": proposal["target"], "state": "succeeded",
            "value_minor": proposal["amount"], "currency_code": proposal["currency"].lower(),
            "updated_at": now.isoformat(),
        }
        db.execute(
            "INSERT INTO source_record (source, record_id, order_id, payload) VALUES ('payments', %s, %s, %s)",
            (refund_id, order_id, Jsonb(payload)),
        )
        return refund_id
