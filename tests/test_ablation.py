import json
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

from ablations.study import ARMS, diagnostic_cues, run, select_cases, study_prompt, summarize
from repairlab.cases import ROOT, make_cases
from repairlab.dafny import Verification
from repairlab.experiment import RESOURCE_LIMIT_PROMPT, SOURCE_ONLY_PROMPT, Reply, read_runs


class AblationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.formal = make_cases("formal")
        cls.audit = json.loads((ROOT / "results/formal-audit.json").read_text(encoding="utf-8"))
        cls.diagnostics = {r["id"]: r["verification"]["diagnostic"] for r in cls.audit["cases"]}

    def test_frozen_sample_and_isolated_cues(self):
        cases = select_cases(self.formal)
        self.assertEqual(cases, select_cases(list(reversed(self.formal))))
        self.assertEqual(len({c.base_id for c in cases}), 20)
        self.assertEqual(Counter(c.kind for c in cases), {"code": 10, "proof": 10})
        for case in self.formal:
            cues = diagnostic_cues(case, self.diagnostics[case.id])
            self.assertEqual(cues["C"], case.source.splitlines()[int(cues["L"]) - 1].strip())
            base = study_prompt(case, "source_only", cues)
            self.assertNotIn("Verifier feedback:", base)
            for arm in ARMS[1:]:
                self.assertEqual(study_prompt(case, arm, cues), base + "\n\nVerifier feedback:\n" + cues[arm])
            if "Related location:" in self.diagnostics[case.id]:
                self.assertEqual(cues["C"], "{")
                self.assertEqual(cues["T"], "a postcondition could not be proved on this return path")

    def test_interrupted_run_resumes_one_call_per_condition(self):
        client = Mock(model="gemma", max_tokens=1200)
        reply = Reply("invalid edit", 100, 1200)
        client.edit.side_effect = [reply, RuntimeError("interrupted")]
        with tempfile.TemporaryDirectory() as folder, patch("ablations.study.Dafny") as verifier, redirect_stdout(StringIO()):
            verifier.return_value.version = self.audit["dafny"]
            verifier.return_value.verify.return_value = Verification("verification_failure", "hidden", "", 0)
            path = Path(folder)
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                run(path, client, {})
            self.assertEqual(len(read_runs(path / "runs.jsonl")), 1)
            client.edit.side_effect = None
            client.edit.return_value = reply
            client.edit.reset_mock()
            run(path, client, {})
            self.assertEqual(client.edit.call_count, 79)
            for call in client.edit.call_args_list:
                messages = call.args[0]
                self.assertEqual(messages[0]["content"], SOURCE_ONLY_PROMPT)
                self.assertTrue(messages[1]["content"].endswith(RESOURCE_LIMIT_PROMPT))
                self.assertNotIn("hidden", messages[1]["content"])
            rows = read_runs(path / "runs.jsonl")
            self.assertEqual(len({(r["id"], r["arm"]) for r in rows}), 80)
            self.assertTrue(all(len(r["attempts"]) == 1 for r in rows))
            report = json.loads((path / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(report["complete_four_arm_cases"], 20)
            self.assertEqual(report["arms"]["L"]["cap_hits"], 20)
            with self.assertRaisesRegex(ValueError, "different protocol"):
                run(path, client, {"different": True})

    def test_paired_counts_and_missing_usage(self):
        rows = [{"id": case, "arm": arm, "success": arm == winner,
                 "attempts": [{"output_tokens": None if arm == "C" else tokens}]}
                for case, winner, tokens in [("a", "source_only", 100), ("b", "L", 1200)]
                for arm in ARMS]
        summary = summarize(rows + [dict(rows[0], id="unfinished")])
        self.assertEqual(summary["complete_four_arm_cases"], 2)
        self.assertEqual(summary["paired_vs_source_only"]["L"], {"cue_alone_repaired": 1, "source_alone_repaired": 1})
        self.assertEqual(summary["arms"]["L"]["median_completion_tokens"], 650)
        self.assertIsNone(summary["arms"]["C"]["cap_hits"])
