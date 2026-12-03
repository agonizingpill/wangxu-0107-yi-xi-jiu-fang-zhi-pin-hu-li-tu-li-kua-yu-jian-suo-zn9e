import json
import subprocess
import sys

from domain.seed import ACCESSION
from tests import IntakeCase


class ConsoleTests(IntakeCase):
    def run_command(self, operation, form, role="viewer"):
        return subprocess.run([sys.executable, "-m", "app", "--database", str(self.path), "call", operation,
                               "--body", json.dumps(form), "--role", role], capture_output=True, text=True, timeout=15)

    def test_console_reopens_api_shape_for_current_scope(self):
        search = self.search()
        result = self.run_command("lookup.view", {"lookup": search["lookup"]})
        self.assertEqual(result.returncode, 0, result.stderr)
        view = json.loads(result.stdout)
        self.assertEqual(view["accession"], ACCESSION)
        self.assertEqual(view["hits"][0]["term"], "TERM-AIR")
        self.assertNotIn("source_ref", view["hits"][0])

    def test_console_fails_with_same_business_reason(self):
        blocked = self.search("漂洗")
        result = self.run_command("packet.issue", {"lookup": blocked["lookup"], "packet": "CASE-MISSING",
                                                  "requested_for": "历史留样清点"}, "admin")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stderr)["error"], "restricted")
