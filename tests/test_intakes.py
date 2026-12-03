from domain.seed import ACCESSION
from tests import IntakeCase


class IntakeTests(IntakeCase):
    def asset(self, **extra):
        return {"accession": "TEXTILE-SECOND", "title": "码头织物护理留样", "jurisdiction": "harbor",
                "source_language": "zh", "fiber": "cotton", "intake_ref": "INTAKE-SECOND",
                "notes": "背面有装裱路线注记", **extra}

    def layer(self, code, revision, **extra):
        return {"accession": code, "expected_revision": revision, "layer_ref": "LAYER-SECOND",
                "affected_zone": "face", "material": "cotton", "dye_sensitive": False, **extra}

    def state(self, code, revision, target):
        return {"accession": code, "expected_revision": revision, "care_state": target,
                "review_ref": "STATE-REVIEW", "reason": "实物整理后集中复核"}

    def test_registry_preserves_reference_and_revision(self):
        result = self.call("intake.open", self.asset(), "operator")
        self.assertEqual(result["revision"], 1)
        self.assertEqual(result["care_state"], "review")
        trace = self.call("intake.view", {"accession": result["code"]})
        self.assertEqual(trace["history"][0]["evidence_ref"], "INTAKE-SECOND")

    def test_unverified_face_blocks_activation(self):
        opened = self.call("intake.open", self.asset())
        activate = self.state(opened["code"], 1, "active")
        self.denies("intake.care_state", activate, "face_missing")
        actual = self.call("intake.view", {"accession": opened["code"]})
        self.assertEqual(actual["care_state"], "review")
        self.assertEqual(len(actual["history"]), 1)

    def test_mixed_requires_two_materials(self):
        opened = self.call("intake.open", self.asset(fiber="mixed"))
        first = self.call("intake.layer", self.layer(opened["code"], 1))
        self.denies("intake.care_state", self.state(opened["code"], first["revision"], "active"),
                    "layers_incomplete")
        second = self.call("intake.layer", self.layer(opened["code"], 2, layer_ref="LAYER-TRIM",
                                                      material="silk", affected_zone="trim"))
        self.assertEqual(second["revision"], 3)
        signed = self.call("intake.care_state", self.state(opened["code"], 3, "active"))
        self.assertEqual(signed["care_state"], "active")

    def test_new_layer_reopens_physical_review_and_old_mutation_fails(self):
        proposed = self.layer(ACCESSION, 2, layer_ref="LAYER-CUFF", affected_zone="trim")
        record = self.call("intake.layer", proposed)
        self.assertEqual(record["care_state"], "review")
        self.denies("intake.layer", {**proposed, "layer_ref": "LAYER-EDGE"}, "intake_stale")
        history = self.call("intake.view", {"accession": ACCESSION})["history"]
        self.assertEqual(history[-1]["event"], "layer_observed")

    def test_quarantine_needs_reassessment_first(self):
        self.call("intake.care_state", self.state(ACCESSION, 2, "quarantine"))
        self.denies("intake.layer", self.layer(ACCESSION, 3), "intake_quarantine")
        self.denies("intake.care_state", self.state(ACCESSION, 3, "active"), "intake_transition")
        result = self.call("intake.care_state", self.state(ACCESSION, 3, "review"))
        self.assertEqual(result["revision"], 4)

    def test_locale_correction_preserves_review_and_hides_private_notes(self):
        self.search()
        form = {"accession": ACCESSION, "expected_revision": 2, "jurisdiction": "inland",
                "source_language": "ja", "correction_ref": "PHOTO-CORRECT", "reason": "背签重读地区和语言"}
        changed = self.call("intake.correct_context", form)
        self.assertEqual(changed["care_state"], "review")
        self.denies("lookup.view", {"lookup": "LOOKUP-FIRST"}, "lookup_stale")
        self.assertNotIn("notes", self.call("intake.view", {"accession": ACCESSION}, "viewer"))
