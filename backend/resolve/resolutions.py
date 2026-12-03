"""Persist the human decision before any external write. Reconciliation also runs on webhook delivery."""
from datetime import datetime, timedelta, timezone
import hmac
import os

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from .sources import insert_record
from .stripe_gateway import StripeUnavailable


def demo_login():
    return not any(os.getenv(k) for k in ("RESOLVE_REVIEWER", "RESOLVE_REVIEWER_PASSWORD", "STRIPE_SECRET_KEY"))


def reviewer(credentials, external):
    if demo_login() and not external:
        user, password = "demo", "demo"
    else:
        user, password = os.getenv("RESOLVE_REVIEWER"), os.getenv("RESOLVE_REVIEWER_PASSWORD")
    if external and (user, password) == ("demo", "demo"):
        raise HTTPException(403, "Configure a private Stripe reviewer password.")
    if not (user and password and credentials
            and hmac.compare_digest(credentials.username.encode(), user.encode())
            and hmac.compare_digest(credentials.password.encode(), password.encode())):
        raise HTTPException(401, "Valid reviewer credentials are required.")
    return user


def lock_order(db, order_id):
    row = db.execute("""SELECT payload FROM source_record
                        WHERE source='orders' AND record_id=%s FOR UPDATE""", (order_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Order was not found.")
    return row["payload"]


def sync_payments(db, order, gateway):
    rows = gateway.records(order)
    # Replace only after every provider page was fetched and checked.
    db.execute("DELETE FROM source_record WHERE source='payments' AND order_id=%s", (order["order_id"],))
    for row in rows:
        insert_record(db, "payments", row)
    return rows


def store_audit(db, audit):
    db.execute("""UPDATE case_review SET payload=%s WHERE order_id=%s AND proposal_id=%s""",
               (Jsonb(audit), audit["order_id"], audit["finding"]["proposal"]["id"]))


def reconcile_receipt(db, audit, rows):
    proposal = audit["finding"]["proposal"]
    matches = [r for r in rows if r["kind"] == "refund" and
               (r.get("resolve_key") == audit["idempotency_key"] or r["payment_id"] == audit["receipt"])]
    if not matches:
        return False
    if len(matches) != 1:
        return True  # Ambiguous receipts require investigation. Never issue another request.
    refund = matches[0]
    if ((audit["receipt"] and refund["payment_id"] != audit["receipt"])
            or refund.get("resolve_key") != audit["idempotency_key"]
            or refund.get("charge_id") != proposal["target"] or refund["value_minor"] != proposal["amount"]
            or refund["currency_code"].upper() != proposal["currency"]):
        return True
    previous = audit["receipt"], audit["outcome"]
    audit["receipt"] = refund["payment_id"]
    audit["outcome"] = {"succeeded": "stripe_refunded", "failed": "provider_failed",
                        "canceled": "provider_failed"}.get(refund["state"], "pending")
    if previous != (audit["receipt"], audit["outcome"]):
        store_audit(db, audit)
    return True


def refresh_receipts(db, order_id, rows):
    for row in db.execute("""SELECT payload FROM case_review WHERE order_id=%s
                          AND payload ? 'idempotency_key'""", (order_id,)).fetchall():
        reconcile_receipt(db, row["payload"], rows)


def pending_reviews(db, order_id):
    return [r["payload"] for r in db.execute("""SELECT payload FROM case_review
           WHERE order_id=%s AND payload->>'outcome'='pending'""", (order_id,))]


def settle(database, gateway, order_id, proposal_id, build_case):
    with database() as db:
        while True:
            order = lock_order(db, order_id)
            row = db.execute("SELECT payload FROM case_review WHERE order_id=%s AND proposal_id=%s",
                             (order_id, proposal_id)).fetchone()
            if not row:
                raise HTTPException(404, "Review was not found.")
            audit = row["payload"]
            if audit["outcome"] != "pending":
                return audit
            try:
                rows = sync_payments(db, order, gateway)
                if reconcile_receipt(db, audit, rows) or audit["receipt"]:
                    return audit
                now = datetime.now(timezone.utc)
                # Stripe may prune keys after 24h. Beyond this window, only observe receipts.
                if now - datetime.fromisoformat(audit["at"]) >= timedelta(hours=23):
                    return audit
                case = build_case(db, order_id, now)
                if not any(f["proposal"] and f["proposal"]["id"] == proposal_id for f in case["findings"]):
                    # After an ambiguous write, only a verified receipt can close the reservation.
                    if not audit.get("attempted_at"):
                        audit["outcome"] = "stale"
                        store_audit(db, audit)
                    return audit
                if not audit.get("attempted_at"):
                    audit["attempted_at"] = now.isoformat()
                    store_audit(db, audit)
                    db.commit()
                    # Reacquire the order lock and revalidate after making the attempt marker durable.
                    continue
                audit["receipt"] = gateway.refund(order_id, audit["finding"]["proposal"], audit["idempotency_key"])
                store_audit(db, audit)
                reconcile_receipt(db, audit, sync_payments(db, order, gateway))
            except StripeUnavailable:
                # A timeout can follow a committed refund. Preserve the reservation and original key.
                pass
            return audit
