"""Simulator storage and the payment-provider normalization boundary."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal, Protocol

from psycopg.types.json import Jsonb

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


@dataclass(frozen=True)
class Payment:
    id: str
    kind: str
    state: str
    cents: int
    currency: str
    at: datetime
    charge_id: str | None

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
        return Payment(raw["payment_id"], kind, state, cents, raw["currency_code"].upper(),
                       utc(raw["updated_at"]), raw.get("charge_id"))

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
