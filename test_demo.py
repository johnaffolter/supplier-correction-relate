import tempfile
import unittest
from pathlib import Path

import relate

from demo import reopen, run


class CorrectionReplayTest(unittest.TestCase):
    def test_selective_replay_and_pins_survive_repeat_import(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.rl"
            first = run(path)
            self.assertEqual(first["before"]["report"]["supplier_sales_change_percent"], "-8.7")
            self.assertEqual(first["after"]["report"]["supplier_sales_change_percent"], "-8.9")
            self.assertEqual(first["trace"], [{"steps": ["concentration", "sensitivity", "supplier-report"]}])
            self.assertEqual(first["reran"], ["sensitivity", "supplier-report"])
            self.assertEqual(first["reused"], ["currency-note", "metadata-report"])
            self.assertTrue(first["full_parity"])
            self.assertEqual(first, run(path))
            with relate.connect(str(path), read_only=True) as db:
                self.assertEqual(db.execute("MATCH (c:Checkpoint) RETURN count(c) AS n").fetchone()["n"], 2)
                old = reopen(db, first["before"]["checkpoint"])
                new = reopen(db, first["after"]["checkpoint"])
                self.assertEqual(old["metadata-report"], new["metadata-report"])

    def test_reopen_refuses_changed_payload(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.rl"
            revision = run(path)["after"]["checkpoint"]
            with relate.connect(str(path)) as db:
                db.execute("""
                    MATCH (:Checkpoint {id:$id})-[:PINS]->(a:Artifact {step:'supplier-report'})
                    SET a.payload='{}'
                """, {"id": revision})
                db.commit()
            with relate.connect(str(path), read_only=True) as db:
                with self.assertRaisesRegex(ValueError, "Artifact digest mismatch"):
                    reopen(db, revision)


if __name__ == "__main__":
    unittest.main()
