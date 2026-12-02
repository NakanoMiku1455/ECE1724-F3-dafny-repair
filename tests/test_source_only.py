import json
import unittest
from unittest.mock import Mock

from repairlab.cases import make_cases
from repairlab.dafny import Verification
from repairlab.experiment import EDIT_INSTRUCTIONS, RESOURCE_LIMIT_PROMPT, Reply, run_case


class SourceOnlyTests(unittest.TestCase):
    def test_one_blind_attempt_even_when_repair_fails(self):
        dafny = Mock()
        dafny.verify.return_value = Verification("verification_failure", "private diagnostic",
                                                 "private counterexample", 0)
        client = Mock()
        for case in make_cases("pilot"):
            with self.subTest(case=case.id):
                client.reset_mock()
                client.edit.return_value = Reply(json.dumps({"edits": {"2": "true"}}))
                record = run_case(dafny, case, "source_only", client, 3, 1)
                client.edit.assert_called_once()
                system, user, *_ = client.edit.call_args.args[0]
                self.assertEqual(system["content"], "Repair the given Dafny method. " + EDIT_INSTRUCTIONS)
                numbered = "\n".join(f"{i}: {line}" for i, line in enumerate(case.source.splitlines(), 1))
                editable = ", ".join(str(slot.line) for slot in case.slots)
                self.assertEqual(user["content"], f"Task: {case.description}\nEditable lines: {editable}\n\n{numbered}\n\n{RESOURCE_LIMIT_PROMPT}")
                self.assertEqual(record["attempts"][0]["status"], "invalid_edit")
                self.assertEqual(record["final_source"], case.source)
                dafny.verify.assert_called_with(case.source, False)

    def test_contract_and_signature_edits_are_rejected(self):
        for case in make_cases("formal"):
            for i, line in enumerate(case.source.splitlines(), 1):
                if line.strip().startswith(("method ", "requires ", "ensures ", "decreases ")):
                    with self.subTest(case=case.id, line=i), self.assertRaisesRegex(ValueError, "outside"):
                        case.edited_source(case.source, {str(i): "true"})
