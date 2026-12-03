"""Deterministic rules over a case's source records and an explicit review clock."""

from datetime import timedelta
from hashlib import sha256
import json

from .sources import PaymentAdapter, SimulatedPayments, record_id, reference, utc

FULFILLMENT_SLA = timedelta(hours=24)


def event(source, raw, at, title, *, detail="", amount=None):
    return {"source": source, "ref": reference(source, raw), "at": utc(at).isoformat(),
            "title": title, "detail": detail, "amount": amount}


def finding(code, title, detail, evidence, certainty="confirmed", action=None, **parameters):
    proposal = None
    if action:
        # A new snapshot must be reviewed when its source evidence or refund target changes.
        payload = {"code": code, "evidence": evidence, **parameters}
        digest = sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:24]
        proposal = {"id": digest, "title": action, **parameters}
    return {"code": code, "title": title, "detail": detail, "certainty": certainty,
            "evidence": [ref for ref, _ in evidence], "proposal": proposal}


def payment_findings(order, raw_payments, payments):
    currency = order["currency"]
    completed_charges = {p.id: p for p in payments if p.kind == "charge" and p.state == "completed"}
    refunds = [p for p in payments if p.kind == "refund" and p.state == "completed"]
    by_charge = {charge: sum(p.cents for p in refunds if p.charge_id == charge)
                 for charge in completed_charges}
    evidence = [(reference("orders", order), order)] + [
        (reference("payments", row), row) for row in sorted(raw_payments, key=lambda row: row["payment_id"])
    ]
    totals = {"currency": currency, "expected": order["total_cents"], "captured": None,
              "refunded": None, "net": None, "excess": None}
    if (any(p.currency != currency for p in payments)
            or any(p.charge_id not in completed_charges for p in refunds)
            or any(cents > completed_charges[key].cents for key, cents in by_charge.items())):
        return totals, [finding("unreconciled_payments", "Payment records need reconciliation",
                                "Currency or refund references prevent a reliable balance.",
                                evidence, "uncertain")]
    captured = sum(p.cents for p in completed_charges.values())
    refunded = sum(p.cents for p in refunds)
    net = captured - refunded
    excess = max(0, net - order["total_cents"])
    totals.update(captured=captured, refunded=refunded, net=net, excess=excess)
    if not completed_charges:
        return totals, [finding("missing_capture", "Payment capture unverified",
                                "The payment source has no completed charge for this order.",
                                evidence, "uncertain")]
    if net < order["total_cents"]:
        return totals, [finding("unverified_balance", "Net payment below order total",
                                "The net captured balance is below the recorded order total.",
                                evidence, "uncertain")]
    if not excess:
        return totals, []
    # shortcut: automate only one later full-order capture, extend after modeling split captures.
    active_charges = sorted(
        (p for p in completed_charges.values() if p.cents > by_charge[p.id]),
        key=lambda p: (p.at, p.id),
    )
    if (len(active_charges) == 2 and all(p.captured_at and p.identity for p in active_charges)
            and active_charges[0].identity != active_charges[1].identity
            and order.get("obligation_id") and all(p.obligation == order["obligation_id"] for p in active_charges)
            and active_charges[0].captured_at < active_charges[1].captured_at
            and excess == order["total_cents"] and not refunded
            and all(p.cents == excess for p in active_charges)
            and not any(p.kind == "refund" and p.state == "pending" for p in payments)):
        duplicate = active_charges[-1]
        target_identity = ({"payment_identity": duplicate.identity, "obligation_id": duplicate.obligation}
                           if order.get("payment_source") == "stripe_test" else {})
        return totals, [finding(
            "duplicate_charge", "Duplicate charge confirmed",
            "Two distinct payments settled the same checkout obligation in full. The later capture is refundable.",
            evidence, action="Refund the duplicate charge", mode="refund",
            target=duplicate.id, amount=excess, currency=currency, **target_identity,
        )]
    return totals, [finding("unverified_overpayment", "Excess payment needs review",
                            "The net amount exceeds the order total. A unique refundable duplicate is unverified.",
                            evidence, "uncertain")]


def fulfillment_findings(order, inventory, shipping, unmatched, raw_payments, paid_at, net, as_of):
    evidence = [(reference("orders", order), order)]
    if unmatched:
        return [finding("unmatched_shipment", "Carrier scan unverified",
                        "A carrier scan for this order uses a different tracking reference.",
                        evidence + [(reference("shipping", row), row) for row in unmatched], "uncertain")]
    if order.get("tracking"):
        if not shipping:
            return [finding("unmatched_shipment", "Carrier scan unverified",
                            "No carrier scan matches the tracking reference on the order.",
                            evidence, "uncertain")]
        latest = max(shipping, key=lambda row: utc(row["scanned_at"]))
        order_delivery = order.get("delivery_state")
        if order_delivery and (latest["scan_state"] == "delivered") != (order_delivery == "delivered"):
            return [finding(
                "shipping_conflict", "Delivery status conflicts",
                f"The carrier reports {latest['scan_state']}, while the order system shows {order_delivery}. "
                "The actual delivery outcome requires confirmation.",
                evidence + [(reference("shipping", latest), latest)], "uncertain",
                action="Verify delivery with the carrier", mode="manual",
            )]
    if (order["state"] == "paid" and net == order["total_cents"] and paid_at
            and as_of >= paid_at.at + FULFILLMENT_SLA and not shipping
            and not any(row["allocation_state"] == "picked" for row in inventory)):
        return [finding(
            "missing_fulfillment", "Paid order missing fulfillment",
            "Payment settled over 24 hours ago, with no pick or shipment recorded.",
            evidence + [(reference("payments", row), row) for row in raw_payments]
            + [(reference("inventory", row), row) for row in inventory],
            action="Escalate to fulfillment operations", mode="manual",
        )]
    return []


def investigate(records, as_of, payment_adapter: PaymentAdapter | None = None):
    order, = records["orders"]
    order_id = order["order_id"]
    # Match by exact order ID, then require the same tracking reference for carrier events.
    records = {source: [row for row in rows if row["order_id"] == order_id]
               for source, rows in records.items()}
    raw_payments = records["payments"]
    inventory = records["inventory"]
    shipping = [row for row in records["shipping"] if row["tracking_code"] == order.get("tracking")]
    unmatched = [row for row in records["shipping"] if row["tracking_code"] != order.get("tracking")]
    adapter = payment_adapter if payment_adapter is not None else SimulatedPayments()
    payments = [adapter.normalize(row) for row in raw_payments]
    totals, findings = payment_findings(order, raw_payments, payments)
    paid_at = max((p for p in payments if p.captured_at),
                  key=lambda p: (p.at, p.id), default=None)
    findings += fulfillment_findings(order, inventory, shipping, unmatched, raw_payments, paid_at, totals["net"], as_of)

    timeline = [
        event("orders", order, order["placed_at"], "Order placed", detail=order["item"]),
        event("orders", order, order["updated_at"], {
            "paid": "Order marked paid", "in_fulfillment": "Fulfillment started", "shipped": "Order marked shipped",
        }.get(order["state"], "Order updated")),
    ]
    if order.get("delivery_state"):
        timeline.append(event("orders", order, order["delivery_updated_at"],
                              f"Delivery marked {order['delivery_state']}"))
    for row, payment in zip(raw_payments, payments, strict=True):
        detail = f"Original charge {payment.charge_id}" if payment.charge_id else ""
        if payment.kind == "charge" and payment.state == "completed" and not payment.captured_at:
            detail = "Source observation; capture time unverified"
        timeline.append(event(
            "payments", row, payment.at.isoformat(), f"{payment.kind.title()} {payment.state}",
            detail=detail,
            amount=payment.cents if payment.currency == totals["currency"] else None,
        ))
    for row in inventory:
        title = {"held": "Stock reserved", "picked": "Inventory picked"}.get(row["allocation_state"], "Inventory updated")
        timeline.append(event("inventory", row, row["recorded_at"], title, detail=row["sku"]))
    for row in shipping:
        timeline.append(event("shipping", row, row["scanned_at"], f"Carrier scan · {row['scan_state']}",
                              detail=row["tracking_code"]))
    timeline.sort(key=lambda entry: (entry["at"], entry["ref"], entry["title"]))
    return {
        "order_id": order_id, "buyer": order["buyer"], "item": order["item"],
        "placed_at": utc(order["placed_at"]).isoformat(), "totals": totals, "findings": findings,
        "timeline": timeline,
        "sources": {
            source: [{"ref": reference(source, row), "id": record_id(source, row), "raw": row}
                     for row in rows]
            for source, rows in records.items()
        },
    }
