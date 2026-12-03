from domain.seed import ACCESSION
from tests import IntakeCase


class PacketTests(IntakeCase):
    def test_packet_binds_quote_intake_and_review_receipt(self):
        self.search()
        issued = self.issue()
        self.assertEqual(issued["content"]["asset"]["revision"], 2)
        self.assertEqual(issued["content"]["evidence"]["review_receipt"], "REVIEW-AIR")
        self.assertEqual(issued["content"]["term"]["quoted_wording"], "Air the fabric in shade")
        report = self.call("packet.verify", {"packet": issued["packet"], "digest": issued["digest"]})
        self.assertTrue(report["match"])

    def test_forbidden_rinse_never_gains_a_packet(self):
        found = self.search("漂洗")
        self.assertEqual(found["selected_term"], "TERM-RINSE")
        self.denies("packet.issue", {"lookup": found["lookup"], "packet": "PACKET-BAD",
                                    "requested_for": "纺织品收纳交接"}, "restricted")
        packet_list = self.call("packet.for_accession", {"accession": ACCESSION})
        self.assertEqual(packet_list["packets"], [])

    def test_unwitnessed_condition_invalidates_previously_issued_packet(self):
        self.search()
        original = self.issue()
        body = {"packet": original["packet"]}
        before = self.call("packet.view", body, "viewer", "stable-key")
        self.assertEqual(before["status"], "current")
        self.call("care.restrict", self.condition())
        after = self.call("packet.view", body, "viewer", "stable-key")
        self.assertEqual(after["status"], "stale")
        self.assertNotIn("content", after)
        self.denies("lookup.view", {"lookup": "LOOKUP-FIRST"}, "lookup_stale")

    def test_glossary_change_invalidates_stored_fingerprint_result(self):
        self.search()
        packet = self.issue()
        self.call("glossary.draft", self.variant())
        self.publish()
        validation = self.call("packet.verify", {"packet": packet["packet"], "digest": packet["digest"]})
        self.assertTrue(validation["match"])
        self.assertEqual(validation["status"], "stale")

    def test_summary_and_batch_distinguish_absent_current_and_mismatch(self):
        self.search()
        packet = self.issue()
        mixed = self.call("packet.batch", {"packets": [packet["packet"], "MISSING-PACKET", packet["packet"]]})
        self.assertEqual(mixed["current"], 1)
        self.assertEqual([item["status"] for item in mixed["results"]], ["current", "missing"])
        mismatch = self.call("packet.verify", {"packet": packet["packet"], "digest": "0" * 64})
        self.assertEqual(mismatch["status"], "mismatch")

    def test_packet_freezes_selection_and_does_not_expose_private_receipts(self):
        self.search()
        issued = self.issue()
        chooser = {"lookup": "LOOKUP-FIRST", "term": "TERM-AIR"}
        self.denies("lookup.choose", chooser, "selection_frozen")
        browse = self.call("packet.view", {"packet": issued["packet"]}, "viewer")
        self.assertNotIn("evidence", browse["content"])
        self.assertEqual(browse["content"]["term"]["code"], "TERM-AIR")
