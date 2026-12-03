"""Create or resume two test payments for a synthetic Resolve checkout."""

import argparse
from datetime import datetime, timezone
import os
import re
from time import sleep

from psycopg import connect
from psycopg.rows import dict_row

from .resolutions import lock_order, sync_payments
from .sources import insert_record, records_for
from .stripe_gateway import StripeGateway, StripeUnavailable, provider_errors, require


def prepare(db, gateway, order_id):
    # Serialize two seed commands even before the order exists.
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (order_id,))
    existing = records_for(db, "orders", order_id)
    if existing:
        order = existing[0]
        require(order.get("payment_source") == "stripe_test" and order.get("stripe_demo") is True
                and len(order["stripe_intents"]) == 2)
        return order
    at = datetime.now(timezone.utc).isoformat()
    obligation = f"CHECKOUT-{order_id}"
    metadata = {"resolve_order_id": order_id, "resolve_obligation_id": obligation}
    ids = []
    for index in range(2):
        # Unconfirmed intents cannot collect funds, even if the process dies before the DB commit.
        # Stripe binds idempotency keys to the original request parameters.
        intent = gateway.api.payment_intents.create(
            params={"amount": 12900, "currency": "usd", "capture_method": "automatic",
                    "automatic_payment_methods": {"enabled": True, "allow_redirects": "never"},
                    "metadata": metadata},
            options={"idempotency_key": f"resolve-demo-{order_id}-intent-{index}-dynamic-v2"},
        ).to_dict()
        require(intent["livemode"] is False and intent["metadata"]["resolve_order_id"] == order_id)
        ids.append(intent["id"])
    require(len(set(ids)) == 2)
    order = {"order_id": order_id, "buyer": "Morgan Lane", "item": "Studio Desk Lamp", "total_cents": 12900,
             "currency": "USD", "placed_at": at, "updated_at": at, "state": "in_fulfillment",
             "obligation_id": obligation, "payment_source": "stripe_test", "stripe_intents": ids, "stripe_demo": True}
    insert_record(db, "orders", order)
    return order


def run(order_id):
    gateway = StripeGateway()
    with provider_errors(), connect(os.environ["DATABASE_URL"], row_factory=dict_row) as db:
        order = prepare(db, gateway, order_id)
        # Both intent IDs must be durable before either PaymentIntent can be confirmed.
        db.commit()
        lock_order(db, order_id)
        for index, intent_id in enumerate(order["stripe_intents"]):
            intent = gateway.intent(intent_id, order_id)
            require(intent["amount"] == order["total_cents"] and intent["currency"] == "usd"
                    and intent["metadata"].get("resolve_obligation_id") == order["obligation_id"])
            if intent["status"] == "succeeded":
                continue
            require(intent["status"] in ("requires_payment_method", "requires_confirmation"))
            if index:
                # Stripe timestamps are whole seconds. A tied capture stays uncertain in Resolve.
                sleep(2)
            confirmed = gateway.api.payment_intents.confirm(
                intent_id, params={"payment_method": "pm_card_visa"},
                options={"idempotency_key": f"resolve-demo-confirm-{intent_id}"},
            ).to_dict()
            require(confirmed["id"] == intent_id and confirmed["livemode"] is False
                    and confirmed["status"] == "succeeded")
        sync_payments(db, order, gateway)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("order_id", help="Unique synthetic order identifier, e.g. ORD-20001")
    order_id = parser.parse_args().order_id
    if not re.fullmatch(r"ORD-[0-9]{1,20}", order_id):
        parser.error("Use ORD- followed by 1 to 20 digits.")
    try:
        run(order_id)
    except StripeUnavailable as exc:
        parser.exit(1, f"{exc} Rerun with the same order ID to resume.\n")
    print(f"Stripe test payments synchronized. Open Resolve and search for {order_id}.")
