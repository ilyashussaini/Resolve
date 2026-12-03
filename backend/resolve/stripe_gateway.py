"""Test-mode Stripe boundary. Only explicitly registered PaymentIntents belong to a case."""

from contextlib import contextmanager
from datetime import datetime, timezone
import logging
import os

import stripe


class RefundDeadlineExpired(Exception):
    """The approved request can now only be observed."""


class StripeUnavailable(Exception):
    """Safe for API errors; SDK exceptions can contain request or customer details."""


def require(condition):
    if not condition:
        raise StripeUnavailable("Stripe test evidence is incomplete or does not match this order.")


@contextmanager
def provider_errors():
    try:
        yield
    except (stripe.StripeError, KeyError, ValueError, TypeError, AttributeError, OverflowError):
        raise StripeUnavailable("Stripe test-mode evidence could not be verified. Refresh and try again.") from None


def timestamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def capture_time(charge, intent):
    # For synchronous card captures the charge's balance transaction records the actual posting.
    # Charge.created alone can be hours or days earlier than a manual capture.
    transaction = charge.get("balance_transaction")
    if (charge["status"] == "succeeded" and charge["captured"] and charge["paid"]
            and charge.get("disputed") is False and intent.get("capture_method") == "automatic"
            and intent["status"] == "succeeded" and intent["latest_charge"] == charge["id"]
            and charge["payment_method_details"]["type"] == "card" and isinstance(transaction, dict)
            and transaction.get("source") == charge["id"] and transaction.get("created")):
        return timestamp(transaction["created"])
    return None


class StripeGateway:
    def __init__(self):
        key = os.environ.get("STRIPE_SECRET_KEY", "")
        if not key.startswith("sk_test_"):
            raise StripeUnavailable("Configure a Stripe test secret key locally.")
        # SDK debug output can include full payment objects, including client secrets.
        if os.environ.get("STRIPE_LOG") in ("info", "debug"):
            raise StripeUnavailable("Disable Stripe SDK console logging before using Resolve.")
        stripe.log = None
        logging.getLogger("stripe").setLevel(logging.CRITICAL)
        self.api = stripe.StripeClient(key, http_client=stripe.RequestsClient(timeout=8),
                                      max_network_retries=0).v1

    def intent(self, intent_id, order_id):
        intent = self.api.payment_intents.retrieve(intent_id).to_dict()
        require(intent["livemode"] is False and intent["id"] == intent_id
                and intent["metadata"].get("resolve_order_id") == order_id)
        return intent

    def refunds(self, charge):
        refunds = []
        for item in self.api.refunds.list(params={"charge": charge["id"], "limit": 100}).auto_paging_iter():
            refund = item.to_dict()
            require(refund["charge"] == charge["id"] and refund["payment_intent"] == charge["payment_intent"]
                    and refund["currency"] == charge["currency"] and refund.get("livemode", False) is False)
            refunds.append(refund)
        return refunds

    def records(self, order):
        order_id = order["order_id"]
        rows = []
        with provider_errors():
            ids = order["stripe_intents"]
            require(isinstance(ids, list) and ids and len(ids) == len(set(ids)))
            for intent_id in ids:
                intent = self.intent(intent_id, order_id)
                base = {"provider": "stripe_test", "order_id": order_id, "payment_identity": intent_id,
                        "intent_status": intent["status"], "obligation_id": intent["metadata"].get("resolve_obligation_id")}
                charges = self.api.charges.list(params={"payment_intent": intent_id, "limit": 100,
                                                        "expand": ["data.balance_transaction"]})
                charge_rows = []
                for item in charges.auto_paging_iter():
                    charge = item.to_dict()
                    require(charge["livemode"] is False and charge["payment_intent"] == intent_id
                            and charge["metadata"].get("resolve_order_id") == order_id)
                    obligation = charge["metadata"].get("resolve_obligation_id")
                    require(obligation == base["obligation_id"])
                    captured = charge["captured"] and charge["paid"] and charge["status"] == "succeeded"
                    state = "succeeded" if captured else "failed" if charge["status"] == "failed" else "processing"
                    row = {**base, "kind": "charge", "payment_id": charge["id"], "state": state,
                           "value_minor": charge["amount_captured"] if captured else charge["amount"],
                           "currency_code": charge["currency"], "updated_at": timestamp(charge["created"]),
                           "captured_at": capture_time(charge, intent)}
                    rows.append(row)
                    charge_rows.append(row)
                    refunds = self.refunds(charge)
                    settled = sum(refund["amount"] for refund in refunds if refund["status"] == "succeeded")
                    outstanding = sum(refund["amount"] for refund in refunds
                                      if refund["status"] not in ("failed", "canceled", "succeeded"))
                    require(settled <= charge["amount_refunded"] <= settled + outstanding)
                    for refund in refunds:
                        status = refund["status"]
                        rows.append({**base, "kind": "refund", "payment_id": refund["id"],
                                     "charge_id": charge["id"], "currency_code": refund["currency"],
                                     "updated_at": timestamp(refund["created"]), "value_minor": refund["amount"],
                                     "state": status if status in ("succeeded", "failed", "canceled") else "processing",
                                     "resolve_key": refund["metadata"].get("resolve_key")})
                require(sum(r["value_minor"] for r in charge_rows if r["state"] == "succeeded")
                        == intent["amount_received"])
                if not charge_rows:
                    require(intent["status"] != "succeeded")
                    rows.append({**base, "kind": "charge", "payment_id": intent_id, "captured_at": None,
                                 "currency_code": intent["currency"], "value_minor": intent["amount"],
                                 "state": "canceled" if intent["status"] == "canceled" else "processing",
                                 "updated_at": timestamp(intent["created"])})
        return rows

    def refund(self, order_id, proposal, key, deadline):
        with provider_errors():
            charge = self.api.charges.retrieve(proposal["target"], params={"expand": ["balance_transaction"]}).to_dict()
            require(charge["livemode"] is False and charge["id"] == proposal["target"]
                    and charge["metadata"].get("resolve_order_id") == order_id
                    and charge["currency"].upper() == proposal["currency"]
                    and charge["amount_captured"] == proposal["amount"])
            intent = self.intent(charge["payment_intent"], order_id)
            require(capture_time(charge, intent) and intent["id"] == proposal["payment_identity"]
                    and proposal["obligation_id"] and proposal["obligation_id"] == charge["metadata"].get("resolve_obligation_id")
                    and proposal["obligation_id"] == intent["metadata"].get("resolve_obligation_id"))
            refunds = self.refunds(charge)
            for refund in refunds:
                if refund["metadata"].get("resolve_key") == key:
                    require(refund["amount"] == proposal["amount"])
                    return refund["id"]
            require(charge["amount_refunded"] == 0
                    and all(refund["status"] in ("failed", "canceled") for refund in refunds))
            if datetime.now(timezone.utc) >= deadline:
                raise RefundDeadlineExpired
            created = self.api.refunds.create(params={"charge": charge["id"], "amount": proposal["amount"],
                                                     "reason": "duplicate",
                                                     "metadata": {"resolve_key": key, "resolve_order_id": order_id}},
                                              options={"idempotency_key": key}).to_dict()
            require(created["charge"] == charge["id"] and created["amount"] == proposal["amount"]
                    and created["currency"] == charge["currency"] and created["metadata"].get("resolve_key") == key)
            return created["id"]
