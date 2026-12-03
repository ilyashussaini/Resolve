from concurrent.futures import ThreadPoolExecutor
import os
from unittest import TestCase
from uuid import uuid4

from fastapi.testclient import TestClient
from psycopg import connect, sql
from psycopg.conninfo import make_conninfo

from resolve.app import create_app


class WorkflowDatabase(TestCase):
    def setUp(self):
        url = os.environ["DATABASE_URL"]
        schema = f"test_{uuid4().hex}"
        schema_name = sql.Identifier(schema)
        with connect(url) as db:
            db.execute(sql.SQL("CREATE SCHEMA {}").format(schema_name))

        def drop_schema():
            with connect(url) as db:
                db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema_name))

        self.addCleanup(drop_schema)
        self.test_url = make_conninfo(url, options=f"-c search_path={schema}")
        self.client = self.enterContext(TestClient(create_app(self.test_url, getattr(self, 'provider', None))))
        self.client.auth = ('demo', 'demo')

    def case(self, order_id):
        response = self.client.get(f"/api/cases/{order_id}")
        self.assertEqual(response.status_code, 200)
        return response.json()

    def review_url(self, order_id):
        proposal = self.case(order_id)["findings"][0]["proposal"]
        return f"/api/cases/{order_id}/reviews/{proposal['id']}"


class PostgresWorkflowTests(WorkflowDatabase):
    def test_concurrent_approval_refunds_once_and_preserves_audit(self):
        order_id = "ORD-10482"
        url = self.review_url(order_id)
        approval = {"decision": "approve", "reason": "Two settled captures"}
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.client.put(url, json=approval), range(4)))
        for result in results:
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json(), results[0].json())
        audit = results[0].json()
        self.assertEqual(audit["outcome"], "executed")
        self.assertTrue(audit["finding"]["evidence"])
        [refund] = [p for p in self.client.get(
            f"/api/simulated/payments?order_id={order_id}"
        ).json()["records"] if p["kind"] == "refund"]
        self.assertEqual((refund["payment_id"], refund["charge_id"], refund["value_minor"]),
                         (audit["receipt"], "PAY-89204", 12900))
        case = self.case(order_id)
        self.assertEqual(case["audit"], [audit])
        self.assertEqual(case["totals"]["net"], 12900)
        self.assertEqual(case["findings"], [])
        self.assertEqual(case["status"], "Reviewed")
        self.assertEqual(self.client.put(url, json={**approval, "decision": "reject"}).status_code, 409)

    def test_manual_approval_and_rejection_preserve_source_records(self):
        for order_id, decision, outcome in (("ORD-10483", "approve", "recorded"),
                                             ("ORD-10484", "reject", "rejected")):
            with self.subTest(order=order_id):
                before = self.case(order_id)
                url = self.review_url(order_id)
                response = self.client.put(url, json={"decision": decision,
                                                     "reason": "Reviewed source evidence"})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["outcome"], outcome)
                after = self.case(order_id)
                self.assertEqual(after["sources"], before["sources"])
                self.assertEqual(after["findings"], before["findings"])
                self.assertEqual(after["status"], "Reviewed")

    def test_stale_proposal_requires_new_review(self):
        order_id = "ORD-10482"
        url = self.review_url(order_id)
        with connect(self.test_url) as db:
            db.execute("""UPDATE source_record SET payload = jsonb_set(payload, '{state}', '"failed"')
                          WHERE source = 'payments' AND record_id = 'PAY-89204'""")
        result = self.client.put(url, json={"decision": "approve",
                                           "reason": "Old duplicate proposal"})
        self.assertEqual(result.status_code, 409)
        self.assertEqual(self.case(order_id)["audit"], [])

    def test_search_exact_lookup_and_independent_source_apis(self):
        found = self.client.get("/api/cases", params={"q": "aLeX"}).json()
        self.assertEqual([entry["order_id"] for entry in found], ["ORD-10484"])
        self.assertEqual(self.client.get("/api/cases/ORD-99999").status_code, 404)
        for source in ("orders", "payments", "inventory", "shipping"):
            response = self.client.get(f"/api/simulated/{source}?order_id=ORD-10484")
            self.assertEqual(response.status_code, 200)
            result = response.json()
            self.assertTrue(result["simulated"])
            self.assertTrue(result["records"])
            self.assertEqual({p["order_id"] for p in result["records"]}, {"ORD-10484"})
