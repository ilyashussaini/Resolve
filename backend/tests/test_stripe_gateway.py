from datetime import datetime, timedelta, timezone
import os
from unittest import TestCase
from unittest.mock import MagicMock, patch

import stripe

from resolve.stripe_gateway import RefundDeadlineExpired, StripeGateway, StripeUnavailable


DEADLINE = datetime(2030, 1, 2, tzinfo=timezone.utc)


def resource(fields):
    return stripe.StripeObject.construct_from(fields, None)


def page(*items):
    listing = MagicMock()
    listing.auto_paging_iter.return_value = [resource(item) for item in items]
    return listing


class StripeGatewayTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"STRIPE_SECRET_KEY": "sk_test_" + "fixture"}))
        self.client_factory = self.enterContext(patch("resolve.stripe_gateway.stripe.StripeClient"))
        self.client = self.client_factory.return_value.v1
        self.gateway = StripeGateway()
        self.order = {"order_id": "ORD-20001", "stripe_intents": ["pi_first"]}
        meta = {"resolve_order_id": "ORD-20001", "resolve_obligation_id": "checkout-one"}
        self.intent = {"id": "pi_first", "livemode": False, "metadata": meta, "capture_method": "automatic",
                       "status": "succeeded", "latest_charge": "ch_first", "amount_received": 100}
        self.charge = {"id": "ch_first", "livemode": False, "metadata": meta, "payment_intent": "pi_first",
                       "created": 100, "captured": True, "paid": True, "status": "succeeded",
                       "disputed": False, "amount": 100, "amount_captured": 100, "amount_refunded": 0,
                       "currency": "usd", "balance_transaction": {"source": "ch_first", "created": 102},
                       "payment_method_details": {"type": "card"}, "billing_details": {"name": "private"}}
        self.client.payment_intents.retrieve.return_value = resource(self.intent)
        self.client.charges.list.return_value = page(self.charge)
        self.client.refunds.list.return_value = page()

    def test_records_preserve_intent_capture_identity_without_sensitive_payload(self):
        [row] = self.gateway.records(self.order)
        self.assertEqual((row["payment_id"], row["payment_identity"], row["obligation_id"]),
                         ("ch_first", "pi_first", "checkout-one"))
        self.assertEqual(row["captured_at"], "1970-01-01T00:01:42+00:00")
        self.assertNotIn("billing_details", row)

    def test_live_keys_and_unmatched_metadata_fail_closed(self):
        with patch.dict(os.environ, {"STRIPE_SECRET_KEY": "sk_live_" + "fixture"}):
            with self.assertRaises(StripeUnavailable):
                StripeGateway()
        self.client.charges.list.return_value = page(dict(self.charge, livemode=True))
        with self.assertRaises(StripeUnavailable):
            self.gateway.records(self.order)
        self.client.charges.list.return_value = page(dict(self.charge, metadata={"resolve_order_id": "other"}))
        with self.assertRaises(StripeUnavailable):
            self.gateway.records(self.order)

    def test_disputed_or_delayed_captures_cannot_supply_refundable_evidence(self):
        for changes in ({"disputed": True}, {"balance_transaction": None}):
            self.client.charges.list.return_value = page(dict(self.charge, **changes))
            self.assertIsNone(self.gateway.records(self.order)[0]["captured_at"])

    def test_read_refund_and_verify_snapshot_before_write(self):
        charge = dict(self.charge, amount_refunded=100)
        self.client.charges.retrieve.return_value = resource(charge)
        refund = {"id": "re_first", "charge": "ch_first", "payment_intent": "pi_first", "created": 104,
                  "currency": "usd", "amount": 100, "status": "succeeded", "metadata": {"resolve_key": "key"}}
        self.client.charges.list.return_value = page(charge)
        self.client.refunds.list.return_value = page(refund)
        rows = self.gateway.records(self.order)
        self.assertEqual(rows[1]["resolve_key"], "key")
        self.assertEqual(rows[1]["charge_id"], "ch_first")
        proposal = {"target": "ch_first", "amount": 100, "currency": "USD",
                    "obligation_id": "checkout-one", "payment_identity": "pi_first"}
        self.assertEqual(self.gateway.refund("ORD-20001", proposal, "key", datetime.min.replace(tzinfo=timezone.utc)), "re_first")
        with self.assertRaises(StripeUnavailable):
            self.gateway.refund("ORD-20001", proposal, "different", DEADLINE)
        self.client.refunds.create.assert_not_called()

    def test_refund_uses_persisted_key_and_approved_amount(self):
        self.client.charges.retrieve.return_value = resource(self.charge)
        refund = {"id": "re_new", "charge": "ch_first", "amount": 100, "currency": "usd",
                  "metadata": {"resolve_key": "key"}}
        self.client.refunds.create.return_value = resource(refund)
        clock = self.enterContext(patch("resolve.stripe_gateway.datetime", wraps=datetime))
        clock.now.return_value = DEADLINE - timedelta(microseconds=1)
        self.assertEqual(self.gateway.refund("ORD-20001", {"target": "ch_first", "amount": 100,
                                                          "currency": "USD", "payment_identity": "pi_first",
                                                          "obligation_id": "checkout-one"}, "key", DEADLINE), "re_new")
        self.assertEqual(self.client_factory.call_args.kwargs["max_network_retries"], 0)
        self.client.refunds.create.assert_called_once()
        args = self.client.refunds.create.call_args
        self.assertEqual(args.kwargs["options"]["idempotency_key"], "key")
        self.assertEqual(args.kwargs["params"]["charge"], "ch_first")

    def test_expiry_during_final_refund_lookup_blocks_submission(self):
        self.client.charges.retrieve.return_value = resource(self.charge)
        proposal = {"target": "ch_first", "amount": 100, "currency": "USD",
                    "obligation_id": "checkout-one", "payment_identity": "pi_first"}
        with patch("resolve.stripe_gateway.datetime", wraps=datetime) as clock:
            for finish in (DEADLINE, DEADLINE + timedelta(hours=1, seconds=1)):
                with self.subTest(finish=finish):
                    clock.now.return_value = DEADLINE - timedelta(minutes=1)

                    def last_read(params):
                        clock.now.return_value = finish
                        return page()

                    self.client.refunds.list.side_effect = last_read
                    with self.assertRaises(RefundDeadlineExpired):
                        self.gateway.refund("ORD-20001", proposal, "key", DEADLINE)
                    self.client.refunds.create.assert_not_called()

    def test_provider_error_does_not_escape(self):
        self.client.payment_intents.retrieve.side_effect = stripe.APIConnectionError("private-message")
        with self.assertRaises(StripeUnavailable) as exc:
            self.gateway.records(self.order)
        self.assertNotIn("private-message", str(exc.exception))

    def test_obligation_reassignment_between_review_and_write_fails_closed(self):
        self.client.charges.retrieve.return_value = resource(self.charge)
        with self.assertRaises(StripeUnavailable):
            self.gateway.refund("ORD-20001", {"target": "ch_first", "amount": 100, "currency": "USD",
                                             "payment_identity": "pi_first", "obligation_id": "old-checkout"}, "key", DEADLINE)
        self.client.refunds.create.assert_not_called()

    def test_demo_create_uses_dashboard_payment_methods_and_versioned_keys(self):
        from resolve import stripe_demo
        order_id = "ORD-20001"
        def create(*, params, options):
            self.assertNotIn("payment_method_types", params)
            self.assertEqual(params["automatic_payment_methods"], {"enabled": True, "allow_redirects": "never"})
            key = options["idempotency_key"]
            self.assertTrue(key.endswith("-dynamic-v2"))
            return resource({"id": key, "livemode": False, "metadata": params["metadata"]})

        self.client.payment_intents.create.side_effect = create
        self.enterContext(patch.object(stripe_demo, "records_for", return_value=[]))
        self.enterContext(patch.object(stripe_demo, "insert_record"))
        order = stripe_demo.prepare(MagicMock(), self.gateway, order_id)
        self.assertEqual(len(set(order["stripe_intents"])), 2)

    def test_completed_demo_resumes_without_creating_or_confirming_more_payments(self):
        from resolve import stripe_demo
        order = {**self.order, "payment_source": "stripe_test", "stripe_demo": True,
                 "stripe_intents": ["pi_first", "pi_second"], "total_cents": 100, "obligation_id": "checkout-one"}
        self.enterContext(patch.dict(os.environ, {"DATABASE_URL": "unused"}))
        self.enterContext(patch.object(stripe_demo, "connect"))
        self.enterContext(patch.object(stripe_demo, "records_for", return_value=[order]))
        self.enterContext(patch.object(stripe_demo, "lock_order", return_value=order))
        sync = self.enterContext(patch.object(stripe_demo, "sync_payments"))
        self.client.payment_intents.retrieve.side_effect = [
            resource(dict(self.intent, id=i, amount=100, currency="usd")) for i in order["stripe_intents"]
        ]
        stripe_demo.run(order["order_id"])
        self.client.payment_intents.create.assert_not_called()
        self.client.payment_intents.confirm.assert_not_called()
        sync.assert_called_once()
