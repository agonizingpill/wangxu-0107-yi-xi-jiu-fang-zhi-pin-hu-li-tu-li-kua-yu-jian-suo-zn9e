from domain.seed import ACCESSION, SCOPE
from tests import IntakeCase


class RetrievalTests(IntakeCase):
    def test_exact_chinese_phrase_precedes_other_corpus_words(self):
        result = self.search()
        self.assertEqual(result["selected_term"], "TERM-AIR")
        self.assertTrue(result["results"][0]["exact"])
        self.assertIn("通风", result["results"][0]["matched"])
        self.assertEqual(result["results"][0]["care_status"], "supported")

    def test_normalized_english_alias_shares_cached_candidates(self):
        first = self.search("ＳＨＡＤＥ ＡＩＲ")
        second = self.search("shade air", "LOOKUP-SECOND")
        self.assertEqual(first["results"], second["results"])
        self.assertTrue(second["cache_hit"])

    def test_empty_corpus_degrades_without_guessing(self):
        result = self.search("陰干し", target_language="ja")
        self.assertEqual(result["status"], "no_reviewed_match")
        self.assertFalse(result["results"])
        self.assertIsNone(result["selected_term"])
        self.denies("lookup.choose", {"lookup": result["lookup"], "term": "TERM-AIR"}, "selection_missing")

    def test_wrong_region_and_source_do_not_fall_back(self):
        form = {"accession": ACCESSION, "lookup": "LOOKUP-SCOPE", "query": "阴处通风", **SCOPE}
        self.denies("lookup.search", {**form, "jurisdiction": "inland"}, "jurisdiction")
        self.denies("lookup.search", {**form, "source_language": "ja"}, "source_locale")
        matched = self.call("lookup.search", form)
        self.assertEqual(matched["results"][0]["source_ref"], "GUIDE-AIR")

    def test_new_publication_discards_cached_old_quote(self):
        first = self.search()
        older = self.search("阴处通风", "LOOKUP-CACHED")
        self.assertTrue(older["cache_hit"])
        self.call("glossary.draft", self.variant())
        approval = self.publish()
        self.assertGreaterEqual(approval["invalidated_cache_rows"], 1)
        self.denies("lookup.view", {"lookup": first["lookup"]}, "lookup_stale")
        fresh = self.search("阴处通风", "LOOKUP-FRESH")
        self.assertEqual(fresh["results"][0]["wording"], "Allow air circulation in shade")
        self.assertFalse(fresh["cache_hit"])

    def test_retrieved_quote_respects_per_operation_audience(self):
        self.search()
        body = {"lookup": "LOOKUP-FIRST", "term": "TERM-AIR"}
        open_quote = self.call("lookup.quote", body, "viewer")
        self.assertEqual(open_quote["care_status"], "supported")
        self.assertNotIn("source_ref", open_quote["quote"])
        internal = self.call("lookup.quote", body, "operator")
        self.assertEqual(internal["quote"]["source_ref"], "GUIDE-AIR")
