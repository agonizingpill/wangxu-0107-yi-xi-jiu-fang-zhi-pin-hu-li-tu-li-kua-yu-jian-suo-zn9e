from domain.seed import ACCESSION
from tests import IntakeCase


class CareTests(IntakeCase):
    def inspect(self, action, role="admin"):
        return self.call("care.inspect", {"accession": ACCESSION, "action": action}, role)

    def receipt(self, **extra):
        return {"accession": ACCESSION, "expected_revision": 3, "constraint": "CARE-AIR",
                "receipt": "WITNESS-SIDE", "decision": "supported", "note": "侧面签样已记录", **extra}

    def test_existing_intake_blocks_precise_action(self):
        self.assertEqual(self.inspect("rinse")["status"], "restricted")
        self.assertEqual(self.inspect("air")["status"], "supported")
        public = self.inspect("rinse", "viewer")
        self.assertNotIn("blocking", public)

    def test_condition_requires_fresh_asset_context(self):
        self.call("intake.layer", {"accession": ACCESSION, "expected_revision": 2, "layer_ref": "LAYER-NEW",
                    "material": "silk", "affected_zone": "trim", "dye_sensitive": True})
        self.denies("care.restrict", self.condition(), "intake_stale")
        self.assertEqual(self.inspect("air")["status"], "intake_not_active")

    def test_witness_satisfies_only_current_revision(self):
        self.call("care.restrict", self.condition())
        self.assertEqual(self.inspect("air")["status"], "needs_witness")
        self.call("care.witness", self.receipt(), "operator")
        gives = self.inspect("air")
        self.assertEqual(gives["status"], "supported")
        self.assertEqual(gives["witness_receipts"], ["WITNESS-SIDE"])
        self.call("care.restrict", self.condition(constraint="PRESS-CHECK", action="press",
                                                 expected_revision=3, evidence_ref="PROOF-PRESS"))
        self.assertEqual(self.inspect("air")["status"], "needs_witness")

    def test_denied_condition_cannot_be_relaxed_by_witness(self):
        self.denies("care.witness", self.receipt(constraint="CARE-RINSE", expected_revision=2),
                    "witness_unusable", "operator")
        self.assertEqual(self.inspect("rinse")["status"], "restricted")

    def test_negative_instrument_evidence_remains_a_block(self):
        self.call("care.restrict", self.condition())
        self.call("care.witness", self.receipt(decision="rejected"), "operator")
        policy = self.inspect("air")
        self.assertEqual(policy["status"], "restricted")
        self.assertEqual(policy["blocking"][0]["rejection"], "WITNESS-SIDE")
        self.assertEqual(policy["pending"], [])

    def test_removal_appears_in_revision_history(self):
        body = {"accession": ACCESSION, "expected_revision": 2, "constraint": "CARE-RINSE",
                "evidence_ref": "APPROVAL-FIBER", "note": "复核后撤回旧限制"}
        closed = self.call("care.remove", body)
        self.assertEqual(closed["revision"], 3)
        self.assertEqual(self.inspect("rinse")["status"], "supported")
        self.denies("care.remove", {**body, "expected_revision": 3}, "constraint_retired")
        coverage = self.call("care.coverage", {"accession": ACCESSION}, "viewer")
        self.assertIn("rinse", coverage["eligible"])
