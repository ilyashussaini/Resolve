from copy import deepcopy
from datetime import datetime, timezone
from unittest import TestCase

from resolve.engine import investigate
from resolve.fixtures import RECORDS

AS_OF = datetime(2025, 3, 14, tzinfo=timezone.utc)


def sources(order_id):
    return deepcopy({
        source: [record for record in records if record["order_id"] == order_id]
        for source, records in RECORDS.items()
    })


class InvestigationTests(TestCase):
    def case(self, order_id):
        return investigate(sources(order_id), AS_OF)

    def test_duplicate_uses_only_captured_charges_and_refundable_balance(self):
        case = self.case("ORD-10482")
        self.assertEqual(case["totals"], {"expected": 12900, "captured": 25800, "refunded": 0, "net": 25800, "excess": 12900, "currency": "USD"})
        [finding] = case["findings"]
        self.assertEqual((finding["code"], finding["certainty"]), ("duplicate_charge", "confirmed"))
        self.assertEqual(finding["proposal"]["target"], "PAY-89204")
        self.assertEqual(finding["proposal"]["amount"], 12900)
        refs = {entry["ref"] for records in case["sources"].values() for entry in records}
        self.assertTrue(set(finding["evidence"]).issubset(refs))
        self.assertEqual(case["timeline"], sorted(case["timeline"], key=lambda e: (e["at"], e["ref"], e["title"])))

    def test_fulfillment_and_conflicting_shipping(self):
        [missing] = self.case("ORD-10483")["findings"]
        [conflict] = self.case("ORD-10484")["findings"]
        self.assertEqual(missing["code"], "missing_fulfillment")
        self.assertEqual(conflict["code"], "shipping_conflict")
        self.assertEqual(conflict["certainty"], "uncertain")
        self.assertEqual(missing["proposal"]["mode"], "manual")
        self.assertEqual(conflict["proposal"]["mode"], "manual")

    def test_updated_at_cannot_reverse_capture_order(self):
        records = sources("ORD-10482")
        original = records["payments"][0]
        original["updated_at"] = "2025-03-15T10:00:00Z"
        case = investigate(records, AS_OF)
        self.assertEqual(case["findings"][0]["proposal"]["target"], "PAY-89204")
        event = next(e for e in case["timeline"] if e["ref"] == "payments:PAY-89201")
        self.assertEqual(event["at"], "2025-03-12T09:15:00+00:00")

    def test_only_distinct_payments_for_the_same_obligation_are_refundable(self):
        baseline = sources("ORD-10482")
        first = baseline["payments"][0]
        for field, replacement in (
            ("obligation_id", "another-obligation"), ("obligation_id", None),
            ("payment_identity", None), ("captured_at", None),
            ("payment_identity", first["payment_identity"]), ("captured_at", first["captured_at"]),
        ):
            with self.subTest(field=field, replacement=replacement):
                records = deepcopy(baseline)
                records["payments"][1][field] = replacement
                [finding] = investigate(records, AS_OF)["findings"]
                self.assertEqual(finding["certainty"], "uncertain")
                self.assertIsNone(finding["proposal"])

    def test_healthy_controls_with_failed_attempt_and_completed_refund(self):
        for order in ("ORD-10485", "ORD-10486"):
            with self.subTest(order=order):
                case = self.case(order)
                self.assertEqual(case["findings"], [])
                self.assertEqual(case["totals"]["net"], case["totals"]["expected"])

    def test_mutating_source_records_changes_outcome(self):
        records = sources("ORD-10482")
        duplicate = next(row for row in records["payments"] if row["payment_id"] == "PAY-89204")
        duplicate["state"] = "processing"
        self.assertEqual(investigate(records, AS_OF)["findings"], [])

    def test_missing_payment_data_is_uncertain_and_non_executable(self):
        records = sources("ORD-10482")
        records["payments"] = []
        [finding] = investigate(records, AS_OF)["findings"]
        self.assertEqual(finding["certainty"], "uncertain")
        self.assertIsNone(finding["proposal"])

    def test_unsettled_refund_blocks_a_second_refund(self):
        records = sources("ORD-10482")
        records["payments"].append({
            "payment_id": "REF-PENDING", "order_id": "ORD-10482", "kind": "refund",
            "charge_id": "PAY-89204", "state": "processing", "value_minor": 12900,
            "currency_code": "usd", "updated_at": "2025-03-12T09:24:00Z",
        })
        [finding] = investigate(records, AS_OF)["findings"]
        self.assertEqual(finding["certainty"], "uncertain")
        self.assertIsNone(finding["proposal"])

    def test_wrong_tracking_reference_is_never_correlated(self):
        records = sources("ORD-10484")
        records["shipping"][0]["tracking_code"] = "OTHER-TRACKING-ID"
        [finding] = investigate(records, AS_OF)["findings"]
        self.assertEqual(finding["code"], "unmatched_shipment")
        self.assertEqual(finding["certainty"], "uncertain")

    def test_fresh_order_does_not_trigger_fulfillment_sla(self):
        records = sources("ORD-10483")
        as_of = datetime(2025, 3, 12, 10, 30, tzinfo=timezone.utc)
        self.assertEqual(investigate(records, as_of)["findings"], [])

    def test_underpaid_order_is_flagged_for_review(self):
        records = sources("ORD-10486")
        next(p for p in records["payments"] if p["payment_id"] == "PAY-89210")["state"] = "failed"
        next(p for p in records["payments"] if p["kind"] == "refund")["charge_id"] = "PAY-89209"
        [finding] = investigate(records, AS_OF)["findings"]
        self.assertEqual(finding["code"], "unverified_balance")
