from domain.seed import SCOPE
from tests import IntakeCase


class GlossaryTests(IntakeCase):
    def test_draft_excluded_until_independent_review(self):
        created = self.call("glossary.draft", self.variant(), "operator")
        self.assertEqual(created["edition"], 2)
        before = self.search("遮阴风晾")
        self.assertTrue(all(row["edition"] == 1 for row in before["results"]))
        self.publish()
        second = self.search("遮阴风晾", "LOOKUP-SECOND")
        self.assertEqual(second["results"][0]["edition"], 2)
        self.assertFalse(second["cache_hit"])

    def test_canonical_duplicate_alias_rejected(self):
        form = self.variant(aliases=["Soft Shade", "soft shade"])
        error = self.denies("glossary.draft", form, "business_rule")
        self.assertIn("Duplicate", str(error))
        followup = self.call("glossary.draft", self.variant())
        self.assertEqual(followup["edition"], 2)

    def test_pending_second_draft_cannot_skip_review_order(self):
        self.call("glossary.draft", self.variant())
        self.call("glossary.draft", self.variant(expected_edition=2, source_ref="GUIDE-THIRD"))
        form = {"term": "TERM-AIR", **SCOPE, "edition": 3, "review_ref": "REVIEW-THIRD"}
        self.denies("glossary.publish", form, "review_order")
        self.publish()
        final = self.call("glossary.publish", form)
        self.assertEqual(final["edition"], 3)

    def test_compare_staged_and_reviewed_wording(self):
        self.call("glossary.draft", self.variant())
        form = {"term": "TERM-AIR", **SCOPE, "edition": 2}
        difference = self.call("glossary.compare", form, "operator")
        self.assertEqual(difference["reviewed_edition"], 1)
        self.assertNotIn("phrase", difference["differences"])
        self.assertEqual(difference["differences"]["source_ref"]["previous"], "GUIDE-AIR")
        self.assertEqual(difference["differences"]["source_ref"]["proposed"], "GUIDE-REVISED")

    def test_cross_reference_keeps_other_jurisdiction_distinct(self):
        by_scope = self.call("glossary.cross_reference", {"term": "TERM-AIR"})
        self.assertEqual([item["jurisdiction"] for item in by_scope["scope_editions"]], ["harbor", "inland"])
        separate = self.call("glossary.reviewed", {**SCOPE, "jurisdiction": "inland"})
        self.assertEqual(len(separate["variants"]), 1)
        self.assertEqual(separate["variants"][0]["source_ref"], "GUIDE-INLAND")

    def test_operator_cannot_review_own_submission(self):
        self.call("glossary.draft", self.variant(), "operator")
        proposed = {"term": "TERM-AIR", **SCOPE, "edition": 2, "review_ref": "REVIEW-FOREIGN"}
        self.denies("glossary.publish", proposed, "forbidden", "operator")
        approved = self.publish()
        self.assertEqual(approved["review_ref"], "REVIEW-REVISED")
