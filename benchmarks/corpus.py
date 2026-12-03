"""Synthetic order stories, business expectations and independently permuted evidence."""
from datetime import datetime, timedelta, timezone
import random

AS_OF = datetime(2026, 1, 31, 12, tzinfo=timezone.utc)
# Written from the incident brief. A healthy return can legitimately reduce net collected.
STORIES = {
    "clean": (), "retry_then_success": (), "pending_authorization": (),
    "equal_line_items": (), "replayed_capture": (), "late_carrier_scan": (),
    "approved_return": (), "duplicate_already_refunded": (),
    "double_capture": ("duplicate_charge",), "failed_checkout": ("missing_capture",),
    "pending_checkout": ("missing_capture",), "short_payment": ("unverified_balance",),
    "partial_duplicate_refund": ("unverified_overpayment",),
    "unknown_payment_identity": ("unverified_overpayment",),
    "wrong_currency": ("unreconciled_payments",), "orphan_refund": ("unreconciled_payments",),
    "warehouse_drop": ("missing_fulfillment",), "carrier_disagreement": ("shipping_conflict",),
    "wrong_tracking": ("unmatched_shipment",), "fresh_checkout": (),
}


def generate(size, seed):
    rng = random.Random(seed)
    deck = list(STORIES)
    for n in range(size):
        if n % len(deck) == 0:
            rng.shuffle(deck)
        story = deck[n % len(deck)]
        oid = f"ORD-{500000 + n}"
        price = rng.randrange(500, 75000) * 2
        origin = AS_OF - timedelta(hours=1 if story == "fresh_checkout" else rng.randrange(48, 600),
                                   minutes=rng.randrange(60))

        def stamp(seconds):
            return (origin + timedelta(seconds=seconds)).isoformat()

        cur = rng.choice(["USD", "CAD", "EUR"])
        oid_checkout = f"checkout-{n}"
        order = {"order_id": oid, "buyer": f"Buyer {rng.randrange(1500)}", "item": rng.choice(
            ["Task lamp", "Standing mat", "Desk shelf"]), "total_cents": price, "currency": cur,
            "obligation_id": oid_checkout, "state": "in_fulfillment", "placed_at": stamp(0), "updated_at": stamp(80)}

        def charge(i, cents, state="succeeded"):
            at = stamp(i * 17)
            return {"order_id": oid, "payment_id": f"ch-{n}-{i}", "kind": "charge", "state": state,
                    "value_minor": cents, "currency_code": cur, "updated_at": at,
                    "captured_at": at if state == "succeeded" else None, "payment_identity": f"pi-{n}-{i}",
                    "obligation_id": oid_checkout}

        first = charge(1, price)
        second = charge(2, price)
        payments = [first]
        inventory = [{"order_id": oid, "reservation_id": f"res-{n}", "sku": f"sku-{n % 47}",
                      "allocation_state": "picked", "recorded_at": stamp(75)}]
        shipping = []
        if story in ("double_capture", "duplicate_already_refunded", "partial_duplicate_refund",
                     "unknown_payment_identity"):
            payments.append(second)
        if story == "unknown_payment_identity":
            del second["payment_identity"]
        if story in ("approved_return", "duplicate_already_refunded", "partial_duplicate_refund", "orphan_refund"):
            target = {"approved_return": first["payment_id"], "orphan_refund": "unknown"}.get(story, second["payment_id"])
            payments.append({"order_id": oid, "payment_id": f"re-{n}", "kind": "refund", "state": "succeeded",
                             "charge_id": target, "value_minor": price // 2 if story == "partial_duplicate_refund" else price,
                             "currency_code": cur, "updated_at": stamp(300)})
        if story == "equal_line_items":
            # Two distinct purchase obligations settled together on one order, at equal prices.
            first.update(value_minor=price // 2, obligation_id=f"line-{n}-a")
            second.update(value_minor=price // 2, obligation_id=f"line-{n}-b")
            payments.append(second)
        if story == "replayed_capture":
            payments.append(dict(first))
        if story in ("failed_checkout", "pending_checkout"):
            first.update(state="failed" if story == "failed_checkout" else "processing", captured_at=None)
        if story in ("retry_then_success", "pending_authorization"):
            payments.insert(0, charge(0, price, "failed" if story == "retry_then_success" else "processing"))
        if story == "short_payment":
            first["value_minor"] -= 100
        if story == "wrong_currency":
            first["currency_code"] = "GBP"
        if story in ("warehouse_drop", "fresh_checkout"):
            order["state"] = "paid"
            inventory.clear()
        if story in ("carrier_disagreement", "late_carrier_scan", "wrong_tracking"):
            order.update(state="shipped", tracking=f"parcel-{n}", delivery_state="delivered", delivery_updated_at=stamp(1000))
            for offset, status in [(100, "in_transit"), (900, "exception" if story == "carrier_disagreement" else "delivered")]:
                shipping.append({"order_id": oid, "tracking_code": "unrelated" if story == "wrong_tracking" else order["tracking"],
                                 "scan_state": status, "scanned_at": stamp(offset)})
        rng.shuffle(payments)
        rng.shuffle(shipping)
        if story == "late_carrier_scan":
            shipping.sort(key=lambda row: row["scanned_at"], reverse=True)
        expected_refund = (second["payment_id"], price, cur) if story == "double_capture" else None
        yield story, {"orders": [order], "payments": payments, "inventory": inventory, "shipping": shipping}, expected_refund
