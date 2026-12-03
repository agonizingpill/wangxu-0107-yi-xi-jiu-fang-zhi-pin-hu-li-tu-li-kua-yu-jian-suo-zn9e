"""Isolated physical-intake test fixtures."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from domain.seed import ACCESSION, SCOPE, seed
from runtime import dispatch, storage
from runtime.errors import BusinessError


class IntakeCase(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "intake.sqlite3"
        with storage.transaction(self.path) as conn:
            seed(conn)

    def call(self, command, body, role="admin", key=None):
        return dispatch.invoke(command, body, role, self.path, key)

    def denies(self, command, body, expected, role="admin", key=None):
        with self.assertRaises(BusinessError) as raised:
            self.call(command, body, role, key)
        self.assertEqual(raised.exception.code, expected)
        return raised.exception

    def search(self, query="阴处通风", code="LOOKUP-FIRST", role="admin", **extra):
        form = {"accession": ACCESSION, "lookup": code, "query": query, **SCOPE, **extra}
        return self.call("lookup.search", form, role)

    def variant(self, **extra):
        return {"term": "TERM-AIR", **SCOPE, "expected_edition": 1,
                "phrase": "阴处通风", "wording": "Allow air circulation in shade",
                "aliases": ["遮阴风晾"], "source_ref": "GUIDE-REVISED",
                "notes": "装订实物上的新注解", **extra}

    def publish(self, **extra):
        form = {"term": "TERM-AIR", **SCOPE, "edition": 2, "review_ref": "REVIEW-REVISED", **extra}
        return self.call("glossary.publish", form)

    def condition(self, **extra):
        return {"accession": ACCESSION, "expected_revision": 2, "constraint": "CARE-AIR", "action": "air",
                "kind": "witness", "reason": "需要证明展品侧面状态", "evidence_ref": "CHECK-SIDE", **extra}

    def issue(self, lookup="LOOKUP-FIRST", packet="PACKET-ISSUE", role="admin"):
        return self.call("packet.issue", {"lookup": lookup, "packet": packet, "requested_for": "馆藏修护交接"}, role)
