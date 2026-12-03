from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
import time
from unittest.mock import patch
from uuid import uuid4

from psycopg import connect
from psycopg.types.json import Jsonb

from resolve.fixtures import RECORDS
from resolve.resolutions import store_audit
from resolve.stripe_gateway import RefundDeadlineExpired, StripeUnavailable
from test_api import WorkflowDatabase


class SandboxDouble:
    """Models ambiguous writes independently of Resolve's database."""
    def __init__(self):
        self.rows = [{**r, "provider": "stripe_test"} for r in RECORDS["payments"] if r["order_id"] == "ORD-10482"]
        self.keys = []
        self.failure = None

    def records(self, order):
        if self.failure == "read":
            raise StripeUnavailable()
        return deepcopy(self.rows)

    def refund(self, order_id, proposal, key, deadline):
        self.keys.append(key)
        if self.failure == "before":
            raise StripeUnavailable()
        if not any(r.get("resolve_key") == key for r in self.rows):
            self.rows.append({"payment_id": "re_test_receipt", "order_id": order_id, "provider": "stripe_test",
                              "kind": "refund", "state": "succeeded", "charge_id": proposal["target"],
                              "value_minor": proposal["amount"], "currency_code": "usd",
                              "resolve_key": key, "updated_at": datetime.now(timezone.utc).isoformat()})
        if self.failure == "after":
            raise StripeUnavailable()
        return "re_test_receipt"


class StripeReviewTests(WorkflowDatabase):
    order = "ORD-10482"
    approval = {"decision": "approve", "reason": "Verified two captures of the same checkout."}

    def setUp(self):
        self.provider = SandboxDouble()
        super().setUp()
        self.password = uuid4().hex
        self.secret = uuid4().hex
        self.enterContext(patch.dict(os.environ, RESOLVE_REVIEWER="reviewer",
                                    RESOLVE_REVIEWER_PASSWORD=self.password, STRIPE_WEBHOOK_SECRET=self.secret))
        self.client.auth = ("reviewer", self.password)
        with connect(self.test_url) as db:
            db.execute("""UPDATE source_record SET payload=payload || %s
                       WHERE source='orders' AND order_id=%s""",
                       (Jsonb({"payment_source": "stripe_test", "stripe_intents": ["pi_registered"]}), self.order))
        self.url = self.review_url(self.order)

    def approve(self):
        return self.client.put(self.url, json=self.approval)

    def test_authenticated_concurrent_approvals_have_one_external_effect(self):
        self.client.auth = ("demo", "demo")
        self.assertEqual(self.approve().status_code, 401)
        self.client.auth = ("reviewer", self.password)
        self.assertEqual(self.client.put(self.url, json={**self.approval, "actor": "invented"}).status_code, 422)
        self.assertEqual(self.provider.keys, [])
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.approve(), range(4)))
        self.assertTrue(all(r.status_code == 200 for r in results))
        [audit] = self.case(self.order)["audit"]
        self.assertEqual((audit["actor"], audit["outcome"], audit["receipt"]),
                         ("reviewer", "stripe_refunded", "re_test_receipt"))
        self.assertEqual(self.provider.keys, [audit["idempotency_key"]])
        self.assertEqual(self.client.get("/api/simulated/payments", params={"order_id": self.order}).json()["records"], [])

    def test_verified_late_failure_updates_audit_without_another_refund(self):
        self.assertEqual(self.approve().json()["outcome"], "stripe_refunded")
        self.provider.rows[-1]["state"] = "failed"
        self.assertEqual(self.webhook("evt_failed", 300).status_code, 200)
        case = self.case(self.order)
        self.assertEqual(case["audit"][0]["outcome"], "provider_failed")
        self.assertEqual(case["totals"]["excess"], 12900)
        self.assertEqual(len(self.provider.keys), 1)

    def test_mismatched_receipt_never_completes_or_resubmits(self):
        self.provider.failure = "after"
        self.assertEqual(self.approve().json()["outcome"], "pending")
        self.provider.rows[-1]["charge_id"] = "different-charge"
        self.provider.failure = None
        endpoint = self.url + "/reconcile"
        self.assertEqual(self.client.post(endpoint).json()["outcome"], "operator_investigation")
        self.assertEqual(self.client.post(endpoint).status_code, 409)
        self.client.auth = ("demo", "demo")
        note = {"reason": "Compared the receipt with the provider ledger."}
        self.assertEqual(self.client.post(endpoint, json=note).status_code, 401)
        self.client.auth = ("reviewer", self.password)
        self.assertEqual(self.client.post(endpoint, json={"reason": " "}).status_code, 422)
        self.provider.failure = "read"
        response = self.client.post(endpoint, json=note).json()
        self.assertEqual(response["reconciliation_checks"][0]["outcome"], "provider_unavailable")
        self.provider.failure = None
        self.provider.rows[-1]["charge_id"] = "PAY-89204"
        response = self.client.post(endpoint, json=note).json()
        self.assertEqual(response["outcome"], "stripe_refunded")
        check = response["reconciliation_checks"][1]
        self.assertEqual((check["actor"], check["reason"], check["receipt"]),
                         ("reviewer", note["reason"], "re_test_receipt"))
        self.assertEqual(self.case(self.order)["audit"], [response])
        self.assertEqual(len(self.provider.keys), 1)

    def test_local_rollback_after_provider_success_recovers_original_receipt(self):
        def interrupt(db, audit):
            if audit.get("receipt"):
                raise RuntimeError("simulated interruption before local commit")
            store_audit(db, audit)

        with patch("resolve.resolutions.store_audit", side_effect=interrupt):
            with self.assertRaisesRegex(RuntimeError, "simulated interruption"):
                self.approve()
        with connect(self.test_url) as db:
            audit, = db.execute("SELECT payload FROM case_review").fetchone()
            self.assertEqual((audit["outcome"], audit["receipt"]), ("pending", None))
            self.assertTrue(audit["attempted_at"])
        self.assertEqual(self.client.post(self.url + "/reconcile").json()["outcome"], "stripe_refunded")
        self.assertEqual(self.provider.keys, [audit["idempotency_key"]])
        self.assertEqual(len(self.case(self.order)["audit"]), 1)

    def test_multiple_receipts_require_investigation(self):
        self.provider.failure = "after"
        self.approve()
        self.provider.rows.append({**self.provider.rows[-1], "payment_id": "re_conflict"})
        audit = self.case(self.order)["audit"][0]
        self.assertEqual(audit["outcome"], "operator_investigation")
        self.assertIn("Multiple", audit["investigation_reason"])
        self.assertEqual(len(self.provider.keys), 1)

    def test_old_processing_receipt_stays_reserved_until_provider_confirms(self):
        self.provider.failure = "after"
        self.approve()
        self.provider.rows[-1]["state"] = "processing"
        old = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
        with connect(self.test_url) as db:
            db.execute("UPDATE case_review SET payload=payload || %s", (Jsonb({"at": old}),))
        audit = self.case(self.order)["audit"][0]
        self.assertEqual((audit["outcome"], audit["receipt"]), ("operator_investigation", "re_test_receipt"))
        self.provider.rows[-1]["state"] = "succeeded"
        result = self.client.post(self.url + "/reconcile", json={"reason": "Provider status checked."})
        self.assertEqual(result.json()["outcome"], "stripe_refunded")
        self.assertEqual(len(self.provider.keys), 1)

    def test_provider_read_failure_and_changed_target_block_approval(self):
        self.provider.failure = "read"
        self.assertEqual(self.approve().status_code, 503)
        self.provider.failure = None
        self.provider.rows[1]["obligation_id"] = "separate-checkout"
        self.assertEqual(self.approve().status_code, 409)
        self.assertFalse(self.case(self.order)["audit"])
        self.assertFalse(self.provider.keys)

    def test_timeout_before_receipt_retries_same_key(self):
        self.provider.failure = "before"
        result = self.approve().json()
        self.assertEqual(result["outcome"], "pending")
        self.provider.failure = None
        for _ in range(2):
            self.assertEqual(self.client.post(self.url + "/reconcile").json()["outcome"], "stripe_refunded")
        self.assertEqual(self.provider.keys, [result["idempotency_key"]] * 2)

    def test_deadline_reached_at_gateway_reserves_original_request(self):
        self.provider.failure = "before"
        original = self.approve().json()
        with patch.object(self.provider, "refund", side_effect=RefundDeadlineExpired) as submit:
            audit = self.client.post(self.url + "/reconcile").json()
        self.assertEqual(submit.call_args.args[-1], datetime.fromisoformat(original["at"]) + timedelta(hours=23))
        self.assertEqual(audit["outcome"], "operator_investigation")
        self.assertEqual(audit["idempotency_key"], original["idempotency_key"])
        self.assertEqual(audit["at"], original["at"])

    def test_expired_ambiguous_key_is_observation_only(self):
        self.provider.failure = "before"
        self.assertEqual(self.approve().json()["outcome"], "pending")
        old = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
        with connect(self.test_url) as db:
            db.execute("UPDATE case_review SET payload=payload || %s", (Jsonb({"at": old}),))
        self.provider.failure = None
        audit = self.client.post(self.url + "/reconcile").json()
        self.assertEqual(audit["outcome"], "operator_investigation")
        self.assertIn("expired", audit["investigation_reason"])
        self.provider.rows[0]["updated_at"] = "2025-03-15T00:00:00Z"
        replacement = self.review_url(self.order)
        self.assertNotEqual(replacement, self.url)
        self.assertEqual(self.client.put(replacement, json=self.approval).status_code, 409)
        response = self.client.post(self.url + "/reconcile", json={"reason": "No receipt in sandbox."}).json()
        self.assertEqual(response["reconciliation_checks"][0]["outcome"], "operator_investigation")
        self.assertEqual(len(self.provider.keys), 1)

    def webhook(self, event_id, created, valid=True, live=False):
        event = {"id": event_id, "object": "event", "type": "refund.updated", "created": created, "livemode": live,
                 "data": {"object": {"id": "re_test_receipt", "object": "refund",
                                     "payment_intent": "pi_registered", "status": "pending"}}}
        body = json.dumps(event).encode()
        stamp = str(int(time.time()))
        digest = hmac.new((self.secret if valid else "wrong").encode(), stamp.encode() + b"." + body,
                          hashlib.sha256).hexdigest()
        return self.client.post("/api/stripe/webhook", content=body,
                                headers={"Stripe-Signature": f"t={stamp},v1={digest}"})

    def test_signed_duplicate_and_out_of_order_events_recover_lost_response(self):
        self.provider.failure = "after"
        self.assertEqual(self.approve().json()["outcome"], "pending")
        self.assertEqual(self.webhook("evt_new", 200, valid=False).status_code, 400)
        self.assertEqual(self.webhook("evt_live", 200, live=True).status_code, 400)
        self.provider.failure = "read"
        self.assertEqual(self.webhook("evt_new", 200).status_code, 503)
        self.provider.failure = None
        for event_id, created in (("evt_new", 200), ("evt_new", 200), ("evt_old", 100)):
            result = self.webhook(event_id, created)
            self.assertEqual(result.status_code, 200, result.text)
        with connect(self.test_url) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM stripe_webhook").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT payload->>'outcome' FROM case_review").fetchone()[0], "stripe_refunded")
        self.assertEqual(len(self.provider.keys), 1)
