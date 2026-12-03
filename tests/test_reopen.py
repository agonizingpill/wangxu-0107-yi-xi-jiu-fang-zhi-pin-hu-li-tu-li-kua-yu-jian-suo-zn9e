import sqlite3

from domain.seed import ACCESSION, seed
from runtime import storage
from tests import IntakeCase


class PersistenceTests(IntakeCase):
    def test_sqlite_reopen_preserves_counted_layers_and_cache(self):
        found = self.search()
        with storage.transaction(self.path, write=False) as conn:
            self.assertEqual(conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(conn.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            original = conn.execute("SELECT version_digest FROM lookup_sessions WHERE code=?", (found["lookup"],))
            self.assertEqual(original.fetchone()[0], found["version_digest"])
        next_ = self.search(code="LOOKUP-SECOND")
        self.assertTrue(next_["cache_hit"])

    def test_seed_reloads_without_reopening_real_intake_edits(self):
        self.call("care.remove", {"accession": ACCESSION, "expected_revision": 2, "constraint": "CARE-RINSE",
                                  "evidence_ref": "REVIEW-FIBER", "note": "重新查原纤维和水洗标"})
        with storage.transaction(self.path) as conn:
            seed(conn)
        state = self.call("care.inspect", {"accession": ACCESSION, "action": "rinse"})
        self.assertEqual(state["status"], "supported")
        with storage.transaction(self.path, write=False) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM textile_accessions").fetchone()[0], 1)

    def test_undeclared_asset_fails_fk_without_partial_row(self):
        with self.assertRaises(sqlite3.IntegrityError):
            with storage.connect(self.path) as raw:
                raw.execute("INSERT INTO textile_layers VALUES ('TEXTILE-ABSENT','LAYER-X','linen','face',0)")
        with storage.transaction(self.path, write=False) as conn:
            invalid = conn.execute("SELECT count(*) FROM textile_layers WHERE accession='TEXTILE-ABSENT'")
            self.assertEqual(invalid.fetchone()[0], 0)
