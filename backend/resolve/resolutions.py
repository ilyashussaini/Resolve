"""Persist the human decision before any external write. Reconciliation also runs on webhook delivery."""
from datetime import datetime, timedelta, timezone
import hmac
import os

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from .sources import insert_record
from .stripe_gateway import RefundDeadlineExpired, StripeUnavailable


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
    # Direct DML takes ROW EXCLUSIVE before any child tuple. Take the conflicting
    # table lock first so refresh cannot hold a parent while waiting for that child.
    db.execute("LOCK TABLE source_record IN SHARE ROW EXCLUSIVE MODE")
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


def investigate_outcome(db, audit, reason):
    if audit.get("investigation_reason") != reason or audit["outcome"] != "operator_investigation":
        audit.update(outcome="operator_investigation", investigation_reason=reason)
        store_audit(db, audit)
    return True


def retry_deadline(audit):
    return datetime.fromisoformat(audit["at"]) + timedelta(hours=23)


def reconcile_receipt(db, audit, rows):
    proposal = audit["finding"]["proposal"]
    expired = datetime.now(timezone.utc) >= retry_deadline(audit)
    matches = [r for r in rows if r["kind"] == "refund" and
               (r.get("resolve_key") == audit["idempotency_key"] or r["payment_id"] == audit["receipt"])]
    if not matches:
        if audit["receipt"]:
            return investigate_outcome(db, audit, "The previously recorded receipt is missing from Stripe.")
        if audit["outcome"] == "pending" and expired:
            return investigate_outcome(db, audit, "The safe retry window expired without a verified receipt.")
        return False
    if len(matches) != 1:
        return investigate_outcome(db, audit, "Multiple Stripe receipts match this approved request.")
    refund = matches[0]
    if ((audit["receipt"] and refund["payment_id"] != audit["receipt"])
            or refund.get("resolve_key") != audit["idempotency_key"]
            or refund.get("charge_id") != proposal["target"] or refund["value_minor"] != proposal["amount"]
            or refund["currency_code"].upper() != proposal["currency"]):
        return investigate_outcome(db, audit, "The Stripe receipt conflicts with the approved charge, amount, currency or key.")
    previous = audit["receipt"], audit["outcome"]
    audit["receipt"] = refund["payment_id"]
    audit["outcome"] = {"succeeded": "stripe_refunded", "failed": "provider_failed",
                        "canceled": "provider_failed"}.get(refund["state"], "pending")
    if audit["outcome"] == "pending" and expired:
        return investigate_outcome(db, audit, "Stripe still reports a pending receipt after the safe retry window.")
    if audit["outcome"] == "pending" and previous[1] == "operator_investigation":
        audit["outcome"] = "operator_investigation"
    if previous != (audit["receipt"], audit["outcome"]):
        store_audit(db, audit)
    return True


def refresh_receipts(db, order_id, rows):
    for row in db.execute("""SELECT payload FROM case_review WHERE order_id=%s
                          AND payload ? 'idempotency_key'""", (order_id,)).fetchall():
        reconcile_receipt(db, row["payload"], rows)


def pending_reviews(db, order_id):
    return [r["payload"] for r in db.execute("""SELECT payload FROM case_review
           WHERE order_id=%s AND payload->>'outcome' IN ('pending','operator_investigation')""", (order_id,))]


def settle(database, gateway, order_id, proposal_id, build_case, *, actor=None, reason=None):
    with database() as db:
        while True:
            order = lock_order(db, order_id)
            row = db.execute("SELECT payload FROM case_review WHERE order_id=%s AND proposal_id=%s",
                             (order_id, proposal_id)).fetchone()
            if not row:
                raise HTTPException(404, "Review was not found.")
            audit = row["payload"]
            if reason or audit["outcome"] == "operator_investigation":
                if not reason:
                    raise HTTPException(409, "Record an operator note to check this refund.")
                if "idempotency_key" not in audit:
                    raise HTTPException(409, "This decision has no Stripe refund request.")
                try:
                    rows = sync_payments(db, order, gateway)
                    reconcile_receipt(db, audit, rows)
                    result = audit["outcome"]
                except StripeUnavailable:
                    result = "provider_unavailable"
                audit.setdefault("reconciliation_checks", []).append({
                    "at": datetime.now(timezone.utc).isoformat(), "actor": actor,
                    "reason": reason, "outcome": result, "receipt": audit.get("receipt"),
                })
                store_audit(db, audit)
                return audit
            if audit["outcome"] != "pending":
                return audit
            try:
                rows = sync_payments(db, order, gateway)
                if reconcile_receipt(db, audit, rows) or audit["receipt"]:
                    return audit
                now = datetime.now(timezone.utc)
                case = build_case(db, order_id, now)
                if not any(f["proposal"] and f["proposal"]["id"] == proposal_id for f in case["findings"]):
                    # After an ambiguous write, only a verified receipt can close the reservation.
                    if not audit.get("attempted_at"):
                        audit["outcome"] = "stale"
                        store_audit(db, audit)
                    else:
                        investigate_outcome(db, audit, "Evidence changed after the refund request may have reached Stripe.")
                    return audit
                if not audit.get("attempted_at"):
                    audit["attempted_at"] = now.isoformat()
                    store_audit(db, audit)
                    db.commit()
                    # Reacquire the order lock and revalidate after making the attempt marker durable.
                    continue
                audit["receipt"] = gateway.refund(
                    order_id, audit["finding"]["proposal"], audit["idempotency_key"], retry_deadline(audit)
                )
                store_audit(db, audit)
                reconcile_receipt(db, audit, sync_payments(db, order, gateway))
            except RefundDeadlineExpired:
                investigate_outcome(db, audit, "The safe retry window expired before submission.")
            except StripeUnavailable:
                # A timeout can follow a committed refund. Preserve the reservation and original key.
                pass
            return audit
