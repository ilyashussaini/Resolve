from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from time import monotonic, sleep
from unittest.mock import Mock, patch

from psycopg import connect, errors
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from resolve.resolutions import lock_order, sync_payments
from resolve.sources import install_source_guards, records_for
from test_api import WorkflowDatabase


class SourceWriteTests(WorkflowDatabase):
    def setUp(self):
        super().setUp()
        self.reviewer = self.enterContext(connect(self.test_url, row_factory=dict_row))
        self.writer = self.enterContext(connect(self.test_url, row_factory=dict_row))

    def test_refresh_can_replace_child_while_direct_update_waits(self):
        order = lock_order(self.reviewer, "ORD-10482")
        provider = Mock()
        provider.records.return_value = records_for(self.reviewer, "payments", order["order_id"])
        with ThreadPoolExecutor(max_workers=1) as pool:
            update = pool.submit(self.writer.execute, """
                UPDATE source_record SET payload = payload || '{"writer":"after refresh"}'::jsonb
                WHERE source='payments' AND record_id='PAY-89204'
            """)
            try:
                deadline = monotonic() + 5
                while not self.reviewer.execute(
                    "SELECT pg_backend_pid() = ANY(pg_blocking_pids(%s)) AS blocked",
                    (self.writer.info.backend_pid,),
                ).fetchone()["blocked"]:
                    self.assertLess(monotonic(), deadline, "Direct update never waited for refresh")
                    sleep(.01)
                self.reviewer.execute("SET LOCAL lock_timeout = '1s'")
                sync_payments(self.reviewer, order, provider)
                self.reviewer.commit()
            finally:
                self.reviewer.rollback()
            self.assertEqual(update.result(timeout=5).rowcount, 1)
            self.writer.commit()
        row = self.reviewer.execute(
            "SELECT payload FROM source_record WHERE source='payments' AND record_id='PAY-89204'"
        ).fetchone()
        self.assertEqual(row["payload"]["writer"], "after refresh")

    def test_review_blocks_source_insert_update_and_delete_even_from_direct_sql(self):
        lock_order(self.reviewer, "ORD-10482")
        for statement in (
            "UPDATE source_record SET payload = payload WHERE record_id='PAY-89201'",
            "DELETE FROM source_record WHERE record_id='PAY-89201'",
            """INSERT INTO source_record (source, record_id, order_id, payload)
               VALUES ('payments', 'NEW', 'ORD-10482', '{}'::jsonb)""",
        ):
            with self.subTest(statement=statement):
                with self.assertRaises(errors.LockNotAvailable):
                    with self.writer.transaction():
                        self.writer.execute("SET LOCAL lock_timeout = '100ms'")
                        self.writer.execute(statement)

    def test_approval_waits_for_inflight_update_then_refuses_stale_proposal(self):
        url = self.review_url("ORD-10482")
        self.writer.execute("""UPDATE source_record SET payload = jsonb_set(payload, '{state}', '"failed"')
                               WHERE source='payments' AND record_id='PAY-89204'""")
        reviewer_pid = Queue()

        def observe_lock(db, order_id):
            reviewer_pid.put(db.info.backend_pid)
            return lock_order(db, order_id)

        with patch("resolve.app.lock_order", side_effect=observe_lock), ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(self.client.put, url, json={"decision": "approve", "reason": "Two captures"})
            try:
                pid = reviewer_pid.get(timeout=5)
                deadline = monotonic() + 5
                while not self.writer.execute(
                    "SELECT pg_backend_pid() = ANY(pg_blocking_pids(%s)) AS blocked", (pid,)
                ).fetchone()["blocked"]:
                    self.assertLess(monotonic(), deadline, "Approval never waited for the source writer")
                    sleep(.01)
            finally:
                self.writer.commit()
            self.assertEqual(result.result(timeout=5).status_code, 409)
        self.assertFalse(self.case("ORD-10482")["audit"])

    def test_upgrade_backfills_only_exact_unreviewed_legacy_fixtures(self):
        db = self.reviewer
        db.execute("""UPDATE source_record SET payload = payload - 'payment_identity' - 'obligation_id' - 'captured_at'
                      WHERE source='payments'""")
        db.execute("""UPDATE source_record SET payload = jsonb_set(payload, '{updated_at}', '"2025-04-01T00:00:00Z"')
                      WHERE record_id='PAY-89203'""")
        db.execute("""INSERT INTO case_review VALUES ('ORD-10483', 'legacy-review', now(), %s)""", (Jsonb({}),))
        install_source_guards(db)
        install_source_guards(db)
        charges = {r["record_id"]: r["payload"] for r in db.execute(
            "SELECT record_id, payload FROM source_record WHERE source='payments'"
        )}
        self.assertEqual(charges["PAY-89201"]["captured_at"], "2025-03-12T09:15:00Z")
        self.assertNotIn("payment_identity", charges["PAY-89205"])
        self.assertNotIn("captured_at", charges["PAY-89203"])
