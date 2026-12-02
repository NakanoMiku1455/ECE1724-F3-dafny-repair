import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from repairlab.cases import make_cases
from repairlab.dafny import Verification
from repairlab.experiment import (GENERATED_ARM, GENERATE_PROMPT, RESOURCE_LIMIT_PROMPT, SOURCE_ONLY_PROMPT,
                                  TASK_REPAIR_PROMPT, Reply, evaluate, model_prompt, run_case)
from repairlab.report import write_report


class CounterexampleOnlyTests(unittest.TestCase):
    def test_archived_prompt_still_replays_without_task_description(self):
        case = make_cases("formal")[0]
        dafny = Mock()
        dafny.verify.return_value = Verification("verification_failure", "diagnostic", "witness", 0)
        client = Mock()
        client.edit.return_value = Reply("invalid edit")
        row = run_case(dafny, case, "counterexample_only", client, 1, 1, "", shared_task=False)
        prompt = row["attempts"][0]["prompt"]
        self.assertTrue(prompt.startswith("Editable lines:"))
        self.assertIn("an expert found", prompt)
        self.assertNotIn("Task:", prompt)
        self.assertEqual(client.edit.call_args.args[0][0]["content"], SOURCE_ONLY_PROMPT)

    def test_standalone_condition_resumes_and_reports_trials(self):
        case = make_cases("pilot")[0]
        dafny = Mock(version="4.11.0", timeout=25)
        dafny.verify.side_effect = [Verification("verification_failure", "diagnostic", "witness", 0),
                                    Verification("verified", "", "", 0)]
        dafny.replay.return_value = [expected for _, expected in case.oracle]
        with TemporaryDirectory() as directory:
            out = Path(directory)
            rows = evaluate(dafny, [case], out, None, 3, 1, 1724, counterexample_only=True)
            self.assertEqual([r["arm"] for r in rows], ["counterexample_only"])
            self.assertEqual(evaluate(dafny, [case], out, None, 3, 1, 1724, counterexample_only=True), rows)
            with self.assertRaisesRegex(ValueError, "different protocol"):
                evaluate(dafny, [case], out, None, 3, 1, 1724)
            protocol = json.loads((out / "protocol.json").read_text(encoding="utf-8"))
            summary = write_report(out, rows, protocol)
            self.assertEqual(summary["complete_trials"], 1)
            scores = summary["groups"]["all"]["arms"]["counterexample_only"]
            self.assertEqual(scores["first_attempt_successes"], 1)
            self.assertIn("1 of 1 trials complete", (out / "report.html").read_text(encoding="utf-8"))

    def test_retries_expose_only_the_witness_for_the_current_source(self):
        case = make_cases("pilot")[0]
        dafny = Mock()
        dafny.verify.side_effect = [
            Verification("verification_failure", "private diagnostic", witness, 0)
            for witness in ("initial state:\n assume x == 1;", "assume x == 2;", "")
        ]
        slot = next(s for s in case.slots if s.line == case.changed_line)
        edits = {str(slot.line): slot.expression}
        repair = Reply(json.dumps({"edits": edits}))
        client = Mock()
        client.edit.side_effect = [repair, repair, Reply("invalid edit")]
        record = run_case(dafny, case, "counterexample_only", client, 3, 1)
        edited = case.edited_source(case.source, edits)
        prompts = [attempt["prompt"] for attempt in record["attempts"]]
        for i, witness in enumerate(("initial state:\n assume x == 1;", "assume x == 2;")):
            expected = model_prompt(case, case.source if i == 0 else edited, None)
            self.assertEqual(prompts[i], expected + "\n\nHere's a counter example an expert found to the "
                             f"proof and this code: {witness}, fix the function with that.\n\n{RESOURCE_LIMIT_PROMPT}")
        self.assertEqual(prompts[2], model_prompt(case, edited, None) + "\n\n" + RESOURCE_LIMIT_PROMPT)
        self.assertTrue(all(call.args[1] for call in dafny.verify.call_args_list))
        messages = client.edit.call_args.args[0]
        self.assertEqual(messages[0]["content"], TASK_REPAIR_PROMPT)
        self.assertEqual([m["content"] for m in messages if m["role"] == "user"], prompts)
        self.assertNotIn("private diagnostic", str(messages))

    def test_invalid_edit_reuses_witness_without_rejection_details(self):
        case = make_cases("pilot")[0]
        dafny = Mock()
        dafny.verify.return_value = Verification("verification_failure", "private diagnostic", "assume x == 1;", 0)
        client = Mock()
        client.edit.return_value = Reply("invalid edit")
        record = run_case(dafny, case, "counterexample_only", client, 2, 1)
        first, second = record["attempts"]
        self.assertEqual(first["status"], "invalid_edit")
        self.assertEqual(first["prompt"], second["prompt"])
        dafny.verify.assert_called_once_with(case.source, True)

    def test_generated_proposal_and_repair_both_receive_resource_limit(self):
        case = make_cases("pilot")[0]
        dafny = Mock()
        dafny.verify.return_value = Verification("verification_failure", "diagnostic", "", 0)
        client = Mock()
        client.edit.side_effect = [Reply("possible witness"), Reply("invalid edit")]
        record = run_case(dafny, case, GENERATED_ARM, client, 1, 1)
        for request, logged in zip(client.edit.call_args_list, [record["generation"], record["attempts"][0]]):
            user_prompt = next(m["content"] for m in request.args[0] if m["role"] == "user")
            self.assertEqual(user_prompt, logged["prompt"])
            self.assertTrue(user_prompt.startswith(f"Task: {case.description}\n"))
            self.assertTrue(user_prompt.endswith("\n\nYou must output an answer in less than 1200 tokens"))
        self.assertEqual(client.edit.call_args_list[0].args[0][0]["content"], GENERATE_PROMPT)
        self.assertEqual(client.edit.call_args_list[1].args[0][0]["content"], TASK_REPAIR_PROMPT)
