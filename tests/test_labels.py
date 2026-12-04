from domain.seed import ACCESSION
from tests import IntakeCase


class LabelTests(IntakeCase):
    def plan(self, shards=None, **extra):
        body = {"label": "LABEL-HARBOR", "accession": ACCESSION, "target_language": "en",
                "shards": shards or [1, 2], **extra}
        return self.call("label.plan", body, "operator")

    def transcript(self, shard_no, text, version=1, **extra):
        return self.call("label.transcribe", {"label": "LABEL-HARBOR", "shard_no": shard_no,
                                              "version": version, "text": text,
                                              "source_ref": f"SLIP-{shard_no}-{version}", **extra,}, "operator")

    def combined(self, result="RESULT-FIRST", revision=None):
        plan = self.call("label.view", {"label": "LABEL-HARBOR"}, "operator")
        body = {"label": "LABEL-HARBOR", "result": result,
                "expected_revision": revision if revision is not None else plan["revision"]}
        return self.call("label.lookup", body, "operator")

    def test_plan_fixes_shard_numbers_before_transcription(self):
        plan = self.plan()
        self.assertEqual(plan["planned_shards"], [1, 2])
        self.assertFalse(plan["complete"])
        self.assertEqual(plan["missing_shards"], [1, 2])
        self.denies("label.transcribe", {"label": "LABEL-HARBOR", "shard_no": 7, "version": 1,
                                         "text": "多出的片", "source_ref": "SLIP-7"}, "shard_unplanned", "operator")

    def test_partial_collection_stays_pending(self):
        self.plan([1, 2, 3])
        self.transcript(2, "shade air")
        result = self.combined()
        self.assertEqual(result["status"], "pending")
        self.assertEqual(result["reason"], "shards_incomplete")
        self.assertEqual(result["missing_shards"], [1, 3])

    def test_late_transcription_by_shard_number_keeps_newest(self):
        self.plan([1, 2])
        self.transcript(1, "阴处通风")
        delayed = self.transcript(2, "shade air")
        self.assertTrue(delayed["complete"])
        # A physically corrected slip arrives late and must not overwrite the accepted newer slip.
        self.denies("label.transcribe", {"label": "LABEL-HARBOR", "shard_no": 1, "version": 1,
                                         "text": "迟到的错抄", "source_ref": "SLIP-LATE"}, "shard_old_version",
                    "operator")
        revised = self.transcript(2, "shade air", version=2)
        self.assertEqual(revised["version"], 2)
        view = self.call("label.view", {"label": "LABEL-HARBOR"}, "operator")
        self.assertEqual([item["version"] for item in view["shards"]], [1, 2])

    def test_sole_common_term_is_recommended(self):
        self.plan([1, 2])
        self.transcript(1, "阴处通风")
        self.transcript(2, "shade air")
        result = self.combined()
        self.assertEqual(result["status"], "recommended")
        self.assertEqual(result["term"]["term"], "TERM-AIR")
        self.assertEqual(result["term"]["edition"], 1)
        self.assertEqual(result["common_candidates"], ["TERM-AIR"])

    def test_absent_or_multiple_common_terms_go_to_manual_review(self):
        self.plan([1, 2])
        self.transcript(1, "阴处通风")
        self.transcript(2, "软刷除尘")
        result = self.combined()
        self.assertEqual(result["status"], "manual_review")
        self.assertEqual(result["reason"], "no_common_candidate")
        self.assertIsNone(result["term"])

    def test_multiple_common_terms_are_not_auto_selected(self):
        self.plan([1, 2])
        self.transcript(1, "阴处通风 软刷除尘")
        self.transcript(2, "shade air 刷尘")
        result = self.combined()
        self.assertEqual(result["status"], "manual_review")
        self.assertEqual(result["reason"], "multiple_common_candidates")
        self.assertEqual(result["common_candidates"], ["TERM-AIR", "TERM-BRUSH"])

    def test_unsearchable_shard_reports_pending_not_failure(self):
        self.plan([1])
        self.transcript(1, "...")
        result = self.combined()
        self.assertEqual(result["status"], "pending")
        self.assertEqual(result["reason"], "shard_search_failed")
        self.assertEqual(result["failed_shard"], 1)
        self.denies("label.transcribe", {"label": "LABEL-HARBOR", "shard_no": 1, "version": 2,
                                         "text": "  ", "source_ref": "SLIP-EMPTY"}, "business_rule", "operator")

    def test_retry_after_incomplete_collection_reuses_result_reference(self):
        self.plan([1, 2])
        pending = self.combined("RESULT-RETRY")
        self.assertEqual(pending["status"], "pending")
        self.transcript(1, "阴处通风")
        self.transcript(2, "shade air")
        retried = self.combined("RESULT-RETRY")
        self.assertEqual(retried["status"], "recommended")
        self.assertEqual(retried["result"], "RESULT-RETRY")

    def test_candidates_ignore_the_top_five_display_cutoff(self):
        from domain import labels, retrieval

        rows = [{"code": f"TERM-{index}", "phrase": "shade air", "aliases": [], "wording": "shade air note",
                 "label_mark": "mark", "edition": 1, "action": "air", "source_ref": "GUIDE-X",
                 "review_ref": "REVIEW-X"} for index in range(6)]
        rows.append({"code": "TERM-SHADE", "phrase": "shade", "aliases": [], "wording": "shade note",
                     "label_mark": "mark", "edition": 1, "action": "air", "source_ref": "GUIDE-Y",
                     "review_ref": "REVIEW-Y"})
        shown = retrieval.score(rows, "shade air")
        self.assertLessEqual(len(shown), 5)
        self.assertNotIn("TERM-5", {hit["term"] for hit in shown})
        candidates = labels.shard_candidates(rows, "shade air")
        self.assertIn("TERM-5", candidates)

    def test_new_shard_version_withdraws_old_recommendation(self):
        self.plan([1, 2])
        self.transcript(1, "阴处通风")
        self.transcript(2, "shade air")
        first = self.combined("RESULT-OLD")
        self.assertEqual(first["status"], "recommended")
        self.transcript(2, "漂洗", version=2)
        stale = self.call("label.result", {"result": "RESULT-OLD"}, "operator")
        self.assertEqual(stale["status"], "superseded")
        fresh = self.combined("RESULT-NEW")
        self.assertEqual(fresh["status"], "manual_review")
        self.assertNotEqual(fresh["result"], "RESULT-OLD")

    def test_stale_expected_revision_and_glossary_edition_null_result(self):
        self.plan([1, 2])
        self.transcript(1, "阴处通风")
        self.transcript(2, "shade air")
        result = self.combined("RESULT-FIRST")
        self.denies("label.lookup", {"label": "LABEL-HARBOR", "result": "RESULT-RACE",
                                     "expected_revision": 2}, "label_stale", "operator")
        self.call("glossary.draft", self.variant(), "operator")
        self.publish()
        after = self.call("label.result", {"result": "RESULT-FIRST"}, "operator")
        self.assertEqual(after["status"], "stale")
        self.assertIsNone(after.get("term"))

    def test_viewer_reads_public_recommendation_only(self):
        self.plan([1, 2])
        self.transcript(1, "阴处通风")
        self.transcript(2, "shade air")
        self.combined("RESULT-FIRST")
        public = self.call("label.result", {"result": "RESULT-FIRST"}, "viewer")
        self.assertEqual(public["status"], "recommended")
        self.assertNotIn("source_ref", public["term"])
        plan = self.call("label.view", {"label": "LABEL-HARBOR"}, "viewer")
        self.assertNotIn("text", plan["shards"][0])
        self.assertNotIn("source_ref", plan["shards"][0])

    def test_label_stays_current_when_nothing_changed(self):
        self.plan([1, 2])
        self.transcript(1, "阴处通风")
        self.transcript(2, "shade air")
        first = self.combined("RESULT-FIRST")
        again = self.combined("RESULT-FIRST")
        self.assertEqual(first, again)
